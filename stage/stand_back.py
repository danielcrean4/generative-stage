"""The one stand-back check: is Godot (or the host project's gate queue) wanting this machine? Standard library only, so any
caller can import it or run it as a script.

    python3 -m stage.stand_back [--json]     exit 0 and "free" when nothing wants the machine; exit 1 and
                                             the reason when something does

Used by the stage runner (its stand-back and wait); any other tool that must not run beside Godot may call `wanted()`.

What a Godot run leaves behind (the host project's quiet.sh):
  - the checkout lock QUIET_LOCK.root.<checkout> (a folder with a pid), from before its wait for a slot to its end;
  - the slot locks QUIET_LOCK, QUIET_LOCK.2 and the fast-run locks QUIET_LOCK.fast, QUIET_LOCK.fast.2 (each with a pid);
  - a busy marker named by its pid in the busy folder (QUIET_GAMES_DIR) while a game runs;
  - natively, a Godot process (and native.sh) running on the copy under .../rpgquiet/rpgquiet-<checkout>;
  - in Docker, a container named rpgquiet-<checkout>-<pid>.
Locks and markers of a dead pid are ignored. The caller's own pid is never counted (the runner holds the slots
itself while a job runs).
"""
import json
import os
import subprocess
import sys
from pathlib import Path

LOCK = Path(os.environ.get('QUIET_LOCK', '/tmp/rpgquiet.lock'))
BUSY = Path(os.environ.get('QUIET_GAMES_DIR', str(Path.home() / '.local/state/generative-stage/busy')))
GATES = Path(os.environ.get('RPG_GATE_STATE', str(Path.home() / '.local/state/rpg-gate'))) / 'queue'


def alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except (ValueError, ProcessLookupError):
        return False
    except PermissionError:
        return True


def pid_in(path):
    try:
        return path.read_text().split()[0].strip()
    except (OSError, IndexError):
        return ''


def gates_waiting(gates=None):
    """True while the gate queue holds a queued or running entry (tools/gate_queue.sh keeps one file each)."""
    try:
        return any(e.suffix in ('.queued', '.running') for e in (GATES if gates is None else Path(gates)).iterdir())
    except OSError:
        return False


def lock_holder(lock=None, me=None):
    """(pid, what) of a live foreign holder of a quiet.sh checkout lock or slot lock, or None."""
    lock = LOCK if lock is None else Path(lock)
    me = str(os.getpid() if me is None else me)
    for path in sorted(lock.parent.glob(lock.name + '.root.*')):
        pid = pid_in(path / 'pid')
        if pid and pid != me and alive(pid):
            return pid, f'quiet.sh pid {pid} ({path.name.split(".root.")[-1]}) is waiting or running'
    for suffix in ('', '.2', '.fast', '.fast.2'):
        path = Path(str(lock) + suffix)
        pid = pid_in(path / 'pid')
        if pid and pid != me and alive(pid):
            return pid, f'quiet.sh pid {pid} holds {path.name}'
    return None


def busy_game(busy=None, me=None):
    """(pid, what) of a live game marker in the busy folder, or None."""
    me = str(os.getpid() if me is None else me)
    try:
        for marker in (BUSY if busy is None else Path(busy)).iterdir():
            if marker.name.isdigit() and marker.name != me and alive(marker.name):
                return marker.name, 'a game is running'
    except OSError:
        pass
    return None


def process_rows():
    """[(pid, command line)] of every process."""
    try:
        rows = subprocess.run(['ps', '-A', '-o', 'pid=,command='], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    found = []
    for line in rows.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) == 2 and parts[0].isdigit():
            found.append((parts[0], parts[1]))
    return found


def native_godot(rows=None, me=None):
    """(pid, what) of a native quiet.sh game that left no marker: a Godot or native.sh process whose command line is in
    quiet.sh's copy (.../rpgquiet/rpgquiet-<checkout>) or is quiet.sh itself."""
    me = str(os.getpid() if me is None else me)
    if rows is None and os.environ.get('STAND_BACK_PROCESSES') == 'off':  # tests with private locks set this
        return None
    for pid, command in (process_rows() if rows is None else rows):
        tokens = command.split()
        if pid == me or not tokens:
            continue
        exe = os.path.basename(tokens[0])
        script = exe in ('bash', 'sh', 'zsh') and any(t.endswith(('quiet/native.sh', 'hosts/godot/quiet.sh')) for t in tokens[1:3])
        game = exe.startswith('Godot') and '/rpgquiet/rpgquiet-' in command
        if script or game:
            return pid, 'a native Godot run is going'
    return None


def docker_containers(run=None):
    """Names of running rpgquiet-* containers (none when docker is missing or silent)."""
    try:
        out = (run or (lambda: subprocess.run(['docker', 'ps', '--format', '{{.Names}}'], capture_output=True,
                                              text=True, timeout=30).stdout))()
    except (OSError, subprocess.SubprocessError):
        return []
    return [n for n in out.split() if n.startswith('rpgquiet-')]


def wanted(gates=True, containers=True, rows=None, run_docker=None):
    """Why the machine is wanted for Godot or the gates, or None when it is free. Every argument can be faked in
    tests: rows (process rows), run_docker (a function returning `docker ps` names)."""
    if gates and gates_waiting():
        return "the gate queue holds an entry"
    held = lock_holder()
    if held:
        return held[1]
    game = busy_game()
    if game:
        return f'{game[1]} (busy pid {game[0]})'
    native = native_godot(rows)
    if native:
        return f'{native[1]} (pid {native[0]})'
    if containers:
        names = docker_containers(run_docker)
        if names:
            return 'Godot container ' + ' '.join(names)
    return None


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    why = wanted()
    if '--json' in argv:
        print(json.dumps({'wanted': bool(why), 'why': why}))
    else:
        print(why or 'free')
    return 1 if why else 0


if __name__ == '__main__':
    sys.exit(main())
