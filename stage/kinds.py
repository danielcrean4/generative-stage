"""What each kind runs and how its result is read. A kind is a command on a job file plus a collector; the exit code
of the command is the verdict (0 accepted, 2 rejected, anything else an error).

Built-in kinds (generic, no model):

    studio-run the Studio's own pipeline run for {project, job, run, url}: the Studio runs it when this spool's turn
               comes (studio_run.py; GPU slot: night by default, behind Godot and the gate; Tonight in the Studio)
    echo       a stand-in that does no work: for tests and dry runs. Job field "outcome": accepted | rejected | error
    echo-gpu   the same, but queued and scheduled like a GPU kind (night window, Godot slots)

Every other kind comes from a plugin (see load_plugins and docs/stage.md). A kind is a dict:

    {'gpu': bool,                       required: take the Godot slots and queue for the night window
     'command': f(job_file) -> argv,    required: the process to run on the job file
     'collect': f(job) -> (outputs, record, sheet, error),   optional: read what the command left in output_dir
     'prepare': f(job) -> job}          optional: fill in defaults (output_dir is always defaulted before it runs)
"""
import importlib
import importlib.util
import json
import logging
import os
import sys
from pathlib import Path
from typing import Any

log = logging.getLogger('stage.kinds')
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STUDIO_RUN = HERE / 'studio_run.py'
ENV_PLUGINS = 'GENSTAGE_STAGE_PLUGINS'
ENV_MACHINE = 'GENSTAGE_MACHINE_CONFIG'
RESERVED = ('enqueue', 'run', 'cancel', 'status', 'results')  # the CLI's own commands

ECHO = r'''
import json, os, sys, time, zlib, struct
from pathlib import Path
spec = json.loads(Path(sys.argv[1]).read_text()); out = Path(spec['output_dir']); out.mkdir(parents=True, exist_ok=True)
time.sleep(float(spec.get('sleep', 0)))
outcome = spec.get('outcome', 'accepted')
(out / 'echo.json').write_text(json.dumps({'id': spec['id'], 'outcome': outcome}))
raw = b''.join(b'\x00' + bytes(spec.get('rgb', [90, 140, 200])) * 8 for _ in range(8))
def chunk(t, d): return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d))
(out / 'tile.png').write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 8, 8, 8, 2, 0, 0, 0))
    + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))
sys.exit({'accepted': 0, 'rejected': 2}.get(outcome, 1))
'''


def _echo_command(job_file):
    return [sys.executable, '-c', ECHO, str(job_file)]


def _echo_collect(job):
    out = Path(job['output_dir'])
    record = out / 'echo.json'
    return ([str(record)] if record.exists() else [], str(record) if record.exists() else None,
            str(out / 'tile.png') if (out / 'tile.png').exists() else None, None)


def _studio_run_command(job_file):
    return [sys.executable, str(STUDIO_RUN), str(job_file)]


def _studio_run_collect(job):
    rec = Path(job['output_dir']) / 'studio-run.json'
    try:
        why = json.loads(rec.read_text()).get('reason')
    except (OSError, ValueError):
        why = None
    return [], str(rec) if rec.exists() else None, None, why


BUILTIN: dict[str, dict[str, Any]] = {
    'studio-run': {'gpu': True, 'command': _studio_run_command, 'collect': _studio_run_collect},
    'echo': {'gpu': False, 'command': _echo_command, 'collect': _echo_collect},
    'echo-gpu': {'gpu': True, 'command': _echo_command, 'collect': _echo_collect},
}
KINDS: dict[str, dict[str, Any]] = dict(BUILTIN)  # the built-ins, then whatever load_plugins() adds


def _machine_plugins():
    """The `stage_plugins` list of the machine config (the file pipeline/machine.py reads), or []."""
    named = os.environ.get(ENV_MACHINE)
    file = Path(named).expanduser() if named else Path.home() / '.config' / 'generative-stage' / 'machine.json'
    if not file.is_file():
        if named:
            raise ValueError(f'env {ENV_MACHINE} names {named}, which is not a file')
        return []
    try:
        raw = json.loads(file.read_text(encoding='utf-8'))
    except (OSError, ValueError) as err:
        raise ValueError(f'{file}: cannot read as JSON ({err})') from err
    entries = raw.get('stage_plugins', []) if isinstance(raw, dict) else []
    if not isinstance(entries, list) or not all(isinstance(e, str) and e for e in entries):
        raise ValueError(f"{file}: key 'stage_plugins': expected a list of directories or module paths")
    base = file.parent
    return [str(base / e) if e.startswith('./') or e.startswith('../') else e for e in entries]


def plugin_entries():
    """The plugin entries in order: env GENSTAGE_STAGE_PLUGINS (colon-separated), then the machine config's list."""
    env = [e for e in os.environ.get(ENV_PLUGINS, '').split(':') if e.strip()]
    return [os.path.expanduser(e.strip()) for e in [*env, *_machine_plugins()]]


def _modules_of(entry):
    """The plugin modules one entry names: a directory (each *.py file in it that defines KINDS) or an importable module."""
    path = Path(entry)
    if path.is_dir():
        if str(path) not in sys.path:
            sys.path.append(str(path))  # a plugin may import its sibling files
        for file in sorted(path.glob('*.py')):
            if file.name.startswith('_'):
                continue
            spec = importlib.util.spec_from_file_location(f'stage_plugin_{path.name}_{file.stem}', file)
            if spec is None or spec.loader is None:
                continue
            module = importlib.util.module_from_spec(spec)
            try:
                spec.loader.exec_module(module)
            except Exception as err:  # noqa: BLE001 - a broken plugin is named, never skipped
                raise ValueError(f'stage plugin {file} cannot be loaded: {err}') from err
            if hasattr(module, 'KINDS'):
                yield file, module
        return
    try:
        yield entry, importlib.import_module(entry)
    except ImportError as err:
        raise ValueError(f'stage plugin {entry!r} is neither a directory nor an importable module: {err}') from err


def _valid(name, kind, where):
    if not isinstance(name, str) or not name:
        raise ValueError(f'stage plugin {where}: kind names are non-empty strings, got {name!r}')
    if name in RESERVED:
        raise ValueError(f'stage plugin {where}: {name!r} is a stage command, not a usable kind name')
    if not isinstance(kind, dict) or not callable(kind.get('command')) or not isinstance(kind.get('gpu'), bool):
        raise ValueError(f"stage plugin {where}: kind {name!r} needs {{'gpu': bool, 'command': callable}}")
    for key in ('collect', 'prepare'):
        if key in kind and not callable(kind[key]):
            raise ValueError(f'stage plugin {where}: kind {name!r}: {key} must be callable')


def load_plugins():
    """Add the plugins' kinds to KINDS (idempotent). A plugin may not replace a built-in or an earlier plugin's kind; a
    plugin that cannot be loaded is an error naming it, so a typo in the path never looks like a missing kind."""
    KINDS.clear()
    KINDS.update(BUILTIN)
    for entry in plugin_entries():
        for where, module in _modules_of(entry):
            extra = getattr(module, 'KINDS', None)
            if not isinstance(extra, dict):
                raise ValueError(f'stage plugin {where}: KINDS must be a dict of kind name to kind')
            for name, kind in extra.items():
                _valid(name, kind, where)
                if name in KINDS:
                    raise ValueError(f'stage plugin {where}: kind {name!r} is already defined')
                KINDS[name] = kind
                log.info('plugin kind %s from %s', name, where)
    return KINDS


def default_out(kind, job):
    from .spool import state_dir
    return state_dir() / 'out' / kind / job['id']


def prepare(kind, job):
    """The job with an output_dir (default under STAGE_STATE/out), then the kind's own defaults."""
    job = dict(job)
    job.setdefault('output_dir', str(default_out(kind, job)))
    hook = KINDS[kind].get('prepare')
    return hook(job) if hook else job


def command(kind, job_file):
    return KINDS[kind]['command'](job_file)


def collect(kind, job):
    """(outputs, record, sheet, error) from what the command left in output_dir."""
    hook = KINDS[kind].get('collect')
    return hook(job) if hook else ([], None, None, None)


def check(kind):
    if kind not in KINDS:
        raise ValueError(f'kind {kind!r} is not ready; ready kinds: {", ".join(sorted(KINDS))}')


def result(kind, job, code, seconds, error=None):
    """The one result line of a job."""
    outputs, record, sheet, why = collect(kind, job)
    status = {0: 'accepted', 2: 'rejected'}.get(code, 'error')
    return {'id': job['id'], 'kind': kind, 'status': status, 'outputs': outputs, 'record': record, 'sheet': sheet,
            'seconds': round(seconds, 1), 'error': (error or why or (f'exit {code}' if status == 'error' else None)) if status != 'accepted' else None}
