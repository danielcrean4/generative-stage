"""The stage tool's log file, on the standard `logging` package. The same module as the Studio's (server/authoring/logs.py).

    logs.setup('stage')      # once, from the program's main

Writes plain lines, `time level category message`, to ~/Library/Logs/generative-stage/<tool>/<tool>-<date-time>-<pid>.log and
keeps the last 20 runs. The level is set by RPG_LOG, per category, per category:
`RPG_LOG=Debug,stage.spool=Trace` (a bare level is the default for everything; the default default is Info).
GENSTAGE_LOG_DIR (or the older RPG_LOG_DIR) moves the root folder (tests use it). The console gets Warn and above. Unhandled exceptions, in any thread,
are written with their stack.
"""
import logging
import os
import sys
import threading
from datetime import datetime
from pathlib import Path

KEEP = 20
TRACE = 5
LEVELS = {'trace': TRACE, 'debug': 10, 'info': 20, 'warn': 30, 'warning': 30, 'error': 40}
DEFAULT_ROOT = '~/Library/Logs/generative-stage'
ENV_LEVELS = 'RPG_LOG'
ENV_ROOT = 'GENSTAGE_LOG_DIR'
ENV_ROOT_LEGACY = 'RPG_LOG_DIR'
HANDLER_NAME = 'rpg-log'

logging.addLevelName(TRACE, 'TRACE')
logging.addLevelName(30, 'WARN')


def parse_levels(spec):
    """`Debug,stage.spool=Trace` as (default level, {category: level}). Unknown words are ignored."""
    default, per = LEVELS['info'], {}
    for part in spec.split(','):
        name, _, level = part.strip().rpartition('=')
        found = LEVELS.get(level.strip().lower())
        if found is None:
            continue
        if name.strip():
            per[name.strip()] = found
        else:
            default = found
    return default, per


def log_folder(tool):
    return Path(os.environ.get(ENV_ROOT) or os.environ.get(ENV_ROOT_LEGACY) or DEFAULT_ROOT).expanduser() / tool


class _Format(logging.Formatter):
    """`2026-12-08 19:40:12.123 INFO  stage.runner mesh key-1 accepted 41s`, then any stack."""

    def formatTime(self, record, datefmt=None):
        return datetime.fromtimestamp(record.created).strftime('%Y-%m-%d %H:%M:%S.') + f'{int(record.msecs):03d}'


def _prune(folder, tool):
    """Leaves room for this run's file: the newest KEEP - 1 old ones stay."""
    for old in sorted(folder.glob(f'{tool}-*.log'))[:-(KEEP - 1)]:
        old.unlink(missing_ok=True)


def setup(tool):
    """Starts this run's log file and routes unhandled exceptions to it. Returns the file's path."""
    folder = log_folder(tool)
    folder.mkdir(parents=True, exist_ok=True)
    _prune(folder, tool)
    path = folder / f'{tool}-{datetime.now():%Y%m%d-%H%M%S}-{os.getpid()}.log'
    root = logging.getLogger()
    for handler in [h for h in root.handlers if h.get_name() == HANDLER_NAME]:
        root.removeHandler(handler)
        handler.close()
    spec = os.environ.get(ENV_LEVELS, '')
    default, per = parse_levels(spec)
    to_file = logging.FileHandler(path, encoding='utf-8')
    to_file.setFormatter(_Format('%(asctime)s %(levelname)-5s %(name)s %(message)s'))
    console = logging.StreamHandler(sys.stderr)
    console.setLevel(logging.WARNING)
    console.setFormatter(_Format('%(levelname)s %(name)s %(message)s'))
    for handler in (to_file, console):
        handler.set_name(HANDLER_NAME)
        root.addHandler(handler)
    root.setLevel(default)
    for category, level in per.items():  # a logger's own level decides; the handlers take everything it passes on
        logging.getLogger(category).setLevel(level)
    _hook_exceptions()
    logging.getLogger('logs').info('log started: %s (levels: %s)', path, spec or 'Info')
    return path


def _hook_exceptions():
    def main_thread(kind, error, tb):
        if not issubclass(kind, KeyboardInterrupt):
            logging.getLogger('unhandled').error('unhandled exception', exc_info=(kind, error, tb))
        sys.__excepthook__(kind, error, tb)

    def other_thread(args):
        if args.exc_type is SystemExit or args.exc_value is None:
            return
        name = args.thread.name if args.thread else 'thread'
        logging.getLogger('unhandled').error('unhandled exception in %s', name,
                                             exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    sys.excepthook = main_thread
    threading.excepthook = other_thread
