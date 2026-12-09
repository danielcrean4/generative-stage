"""When a job may run: the scheduling the stage runner (runner.py) shares across every kind. Stand back for Godot and the
host's gate queue, the night window (23:00-06:30, STAGE_NIGHT), the two Godot slots, STOP and skip.json.

Godot and generation do not fit in memory together, so before each GPU job this takes both quiet.sh slots
(/tmp/rpgquiet.lock and .2, the same folders quiet.sh makes) and waits for any rpgquiet- container to end, then
gives the slots back after the job. The machine is wanted while the gate queue (RPG_GATE_STATE/queue) holds an entry,
or any quiet.sh run is waiting or running; while it is wanted no job starts, and once it has been free for
STAGE_IDLE_S (60) seconds the queue goes on. A job running when the machine becomes wanted is stood back: its whole
process group gets SIGINT, then TERM and KILL if it lingers, so a model and the GPU lock go with it; the slots are
given back and the same job runs again later.

Night window: STAGE_NIGHT, "HH:MM-HH:MM" local time, default 23:00-06:30 (it may wrap midnight; "off" or empty turns
it off). Inside it a running job is never stood back. A new job still starts only once the machine has been free for
STAGE_IDLE_S, so gates and Godot runs queue at job boundaries. Outside the window nothing changes.
"""
import fnmatch
import json
import logging
import os
import shutil
import signal
import subprocess
import time
from pathlib import Path

from . import stand_back

SLOTS = [Path(os.environ.get('QUIET_LOCK', '/tmp/rpgquiet.lock'))]
SLOTS.append(Path(str(SLOTS[0]) + '.2'))
GATES = Path(os.environ.get('RPG_GATE_STATE', str(Path.home() / '.local/state/rpg-gate'))) / 'queue'
BUSY = Path(os.environ.get('QUIET_GAMES_DIR', str(Path.home() / '.local/state/generative-stage/busy')))
IDLE_S = float(os.environ.get('STAGE_IDLE_S', '60'))  # the machine free this long before a job starts
GIVE_S = float(os.environ.get('STAGE_GIVE_S', '20'))  # stand back this long after giving the slots back
POLL_S = float(os.environ.get('STAGE_POLL_S', '5'))
NIGHT = os.environ.get('STAGE_NIGHT', '23:00-06:30')  # no stand-back inside this local-time window; "off" disables


def night_window(spec):
    """(start, end) as minutes after midnight from "HH:MM-HH:MM", or None when off or malformed."""
    try:
        start, end = (a.split(':') for a in spec.strip().split('-'))
        window = (int(start[0]) * 60 + int(start[1]), int(end[0]) * 60 + int(end[1]))
    except (ValueError, IndexError):
        return None
    return window if all(0 <= m < 1440 for m in window) and window[0] != window[1] else None


def in_night(now=None, spec=None):
    """True when the local time now (a time.time() value, injectable) is inside the night window."""
    window = night_window(NIGHT if spec is None else spec)
    if not window:
        return False
    local = time.localtime(time.time() if now is None else now)
    minute = local.tm_hour * 60 + local.tm_min
    start, end = window
    return start <= minute < end if start < end else minute >= start or minute < end


def say(out, *parts):
    line = time.strftime('%Y-%m-%d %H:%M:%S ') + ' '.join(str(p) for p in parts)
    print(line, flush=True)
    logging.getLogger('stage.queue').info(' '.join(str(p) for p in parts))
    with (out / 'progress.log').open('a') as log:
        log.write(line + '\n')


def alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except (ValueError, ProcessLookupError):
        return False
    except PermissionError:
        return True


def gates_waiting():
    """True while the gate queue holds a queued or running entry (one file each)."""
    return stand_back.gates_waiting(GATES)


def godot_wanted():
    """Why the machine is wanted for Godot, or None: the one shared check (stand_back.py) for quiet.sh's checkout and
    slot locks, a game's busy marker and a native Godot process. Docker containers are waited for in take_slots."""
    return stand_back.wanted(gates=False, containers=False)


def machine_wanted():
    """Why a job must not run now, or None. Gates and Godot runs go first: a job holds the slots for up to half an
    hour, and a gate that waited behind three jobs outlived the shell watching it (2 Dec)."""
    if gates_waiting():
        return "the gate queue holds an entry"
    return godot_wanted()


def stopped(out):
    return (out / 'STOP').exists()


def wait_until_free(out):
    """Block until the machine has not been wanted for IDLE_S seconds, saying once why it waits; False when STOP
    appears first."""
    said = False
    free_since = None
    while True:
        if stopped(out):
            return False
        why = machine_wanted()
        if why:
            free_since = None
            if not said:
                say(out, 'waiting: ' + why)
                said = True
        elif free_since is None:
            free_since = time.time()
        elif time.time() - free_since >= IDLE_S:
            return True
        time.sleep(min(POLL_S, max(IDLE_S, 0.5)))


def take_slots(out):
    """Hold both Godot slots (a slot whose owner is dead is broken, as quiet.sh does), then wait for game containers.
    Only once the machine is free (wait_until_free). True when the slots are held; False, with none held, when STOP
    appears during any of the waits (#296: a STOP set while waiting used to run one more job)."""
    if not wait_until_free(out):
        return False
    for slot in SLOTS:
        while True:
            if stopped(out):
                give_slots()
                return False
            try:
                slot.mkdir()
                (slot / 'pid').write_text(str(os.getpid()))
                break
            except FileExistsError:
                try:
                    owner = (slot / 'pid').read_text().strip()
                except OSError:
                    owner = ''
                if owner and not alive(owner):
                    shutil.rmtree(slot, ignore_errors=True)
                    continue
                sleep_unless_stopped(out, 5)
    while True:
        if stopped(out):
            give_slots()
            return False
        try:
            names = subprocess.run(['docker', 'ps', '--format', '{{.Names}}'], capture_output=True, text=True,
                                   timeout=30).stdout.split()
        except (OSError, subprocess.SubprocessError):
            names = []
        if not any(name.startswith('rpgquiet-') for name in names):
            return True
        sleep_unless_stopped(out, 5)


def sleep_unless_stopped(out, seconds):
    """Sleep up to seconds, in short steps, ending early when STOP appears."""
    end = time.time() + seconds
    while time.time() < end and not stopped(out):
        time.sleep(min(0.5, POLL_S))


def give_slots():
    for slot in SLOTS:
        try:
            if (slot / 'pid').read_text().strip() == str(os.getpid()):
                shutil.rmtree(slot, ignore_errors=True)
        except OSError:
            pass


def descendants(pid):
    """Every process under pid, whatever its group or session (a model server may have its own session)."""
    try:
        rows = subprocess.run(['ps', '-A', '-o', 'pid=,ppid='], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    kids: dict[int, list[int]] = {}
    pairs = [line.split() for line in rows.splitlines() if len(line.split()) == 2]
    for pair in pairs:
        kids.setdefault(int(pair[1]), []).append(int(pair[0]))
    found: list[int] = []
    todo = [pid]
    while todo:
        for child in kids.get(todo.pop(), []):
            found.append(child)
            todo.append(child)
    return found


def stop_group(proc, out, why):
    """Stand a running job back: SIGINT to its process group (the job can record that it was interrupted and its models'
    servers go with it), then TERM after 60 s and KILL after 30 more. Processes under the job in another session (a model
    server) are listed first and killed after, so no model stays loaded beside Godot."""
    say(out, 'standing back:', why)
    under = descendants(proc.pid)
    for sig, grace in ((signal.SIGINT, 60), (signal.SIGTERM, 30), (signal.SIGKILL, 10)):
        try:
            os.killpg(proc.pid, sig)
        except ProcessLookupError:
            break
        try:
            proc.wait(timeout=grace)
            break
        except subprocess.TimeoutExpired:
            continue
    try:  # anything left in the group goes too
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    for pid in under:  # and anything under the job that left the group (its own session)
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.kill(pid, sig)
                time.sleep(1)
            except (ProcessLookupError, PermissionError):
                break


def run_job(log_path, out, argv):
    """Run one job's command in its own process group; (exit code, stood back)."""
    with log_path.open('w') as log:
        # SIGINT back to its default in the job: a queue started in the background (restart.sh's nohup &) has it
        # ignored, and a Python started so never raises KeyboardInterrupt, so the stand-back would wait out its grace
        proc = subprocess.Popen(argv, stdout=log, stderr=subprocess.STDOUT,
                                start_new_session=True,
                                preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))
        while True:
            try:
                return proc.wait(timeout=POLL_S), False
            except subprocess.TimeoutExpired:
                if in_night():  # the night window: the job in hand finishes, gates queue behind it
                    continue
                why = godot_wanted() or (gates_waiting() and "the gate queue holds an entry")
                if why:
                    stop_group(proc, out, why)
                    return proc.returncode, True


def load_skip(path):
    """(exact ids, patterns, reason) from a skip file; empty when there is none. A malformed file is an error: a
    queue that silently ignored it would run what the lead had ruled out."""
    if not path or not path.is_file():
        return set(), [], ''
    data = json.loads(path.read_text())
    ids, patterns = data.get('ids', []), data.get('patterns', [])
    if not isinstance(data, dict) or not all(isinstance(x, str) for x in ids + patterns):
        raise ValueError(f'{path}: needs "ids" and "patterns" as lists of strings')
    return set(ids), patterns, str(data.get('reason', ''))


def skipped(job_id, skip):
    ids, patterns, _ = skip
    return job_id in ids or any(fnmatch.fnmatchcase(job_id, p) for p in patterns)
