"""The Studio server's log file, on the standard `logging` package.

    logs.setup("studio")      # once, from the program's main

Writes plain lines, `time level category message`, to
`~/Library/Logs/generative-stage/<tool>/<tool>-<date-time>.log` and keeps the last 20 runs. The level is set by
the `RPG_LOG` environment variable, per category: `RPG_LOG=Debug,authoring.api=Trace`
(a bare level is the default for everything; the default default is Info). `GENSTAGE_LOG_DIR` (or the older `RPG_LOG_DIR`) moves
the root folder (tests use it). The console gets Warn and above. Unhandled exceptions, in any thread, are written with their stack.
"""

import logging
import os
import sys
import threading
from datetime import datetime
from pathlib import Path
from types import TracebackType

KEEP = 20
TRACE = 5
LEVELS = {"trace": TRACE, "debug": 10, "info": 20, "warn": 30, "warning": 30, "error": 40}
DEFAULT_ROOT = Path("~/Library/Logs/generative-stage")
ENV_LEVELS = "RPG_LOG"
ENV_ROOT = "GENSTAGE_LOG_DIR"
ENV_ROOT_LEGACY = "RPG_LOG_DIR"
HANDLER_NAME = "rpg-log"

logging.addLevelName(TRACE, "TRACE")
logging.addLevelName(30, "WARN")


def parse_levels(spec: str) -> tuple[int, dict[str, int]]:
    """`Debug,authoring.api=Trace` as (default level, level per category). Unknown words are ignored."""
    default = LEVELS["info"]
    per: dict[str, int] = {}
    for part in spec.split(","):
        name, _, level = part.strip().rpartition("=")
        found = LEVELS.get(level.strip().lower())
        if found is None:
            continue
        if name.strip():
            per[name.strip()] = found
        else:
            default = found
    return default, per


def log_folder(tool: str) -> Path:
    return (Path(os.environ.get(ENV_ROOT) or os.environ.get(ENV_ROOT_LEGACY) or DEFAULT_ROOT).expanduser()) / tool


class _Format(logging.Formatter):
    """`2026-12-08 19:40:12.123 INFO  authoring.api POST /api/v1/... 201 4ms`, then any stack."""

    def formatTime(self, record: logging.LogRecord, datefmt: str | None = None) -> str:
        return (
            datetime.fromtimestamp(record.created).strftime("%Y-%m-%d %H:%M:%S.")
            + f"{int(record.msecs):03d}"
        )


def _prune(folder: Path, tool: str) -> None:
    """Leaves room for this run's file: the newest KEEP - 1 old ones stay."""
    for old in sorted(folder.glob(f"{tool}-*.log"))[: -(KEEP - 1)]:
        old.unlink(missing_ok=True)


def setup(tool: str) -> Path:
    """Starts this run's log file and routes unhandled exceptions to it. Returns the file's path."""
    folder = log_folder(tool)
    folder.mkdir(parents=True, exist_ok=True)
    _prune(folder, tool)
    path = folder / f"{tool}-{datetime.now():%Y%m%d-%H%M%S}-{os.getpid()}.log"
    root = logging.getLogger()
    for handler in [h for h in root.handlers if h.get_name() == HANDLER_NAME]:
        root.removeHandler(handler)
        handler.close()
    spec = os.environ.get(ENV_LEVELS, "")
    default, per = parse_levels(spec)
    to_file = logging.FileHandler(path, encoding="utf-8")
    to_file.setFormatter(_Format("%(asctime)s %(levelname)-5s %(name)s %(message)s"))
    console = logging.StreamHandler(sys.stderr)
    console.setLevel(logging.WARNING)
    console.setFormatter(_Format("%(levelname)s %(name)s %(message)s"))
    for handler in (to_file, console):
        handler.set_name(HANDLER_NAME)
        root.addHandler(handler)
    root.setLevel(default)
    for (
        category,
        level,
    ) in per.items():  # a logger's own level decides; the handlers take everything it passes on
        logging.getLogger(category).setLevel(level)
    _hook_exceptions()
    logging.getLogger("logs").info("log started: %s (levels: %s)", path, spec or "Info")
    return path


def _hook_exceptions() -> None:
    def main_thread(
        kind: type[BaseException], error: BaseException, tb: TracebackType | None
    ) -> None:
        if issubclass(kind, KeyboardInterrupt):
            sys.__excepthook__(kind, error, tb)
            return
        logging.getLogger("unhandled").error("unhandled exception", exc_info=(kind, error, tb))
        sys.__excepthook__(kind, error, tb)

    def other_thread(args: threading.ExceptHookArgs) -> None:
        if args.exc_type is SystemExit or args.exc_value is None:
            return
        name = args.thread.name if args.thread else "thread"
        logging.getLogger("unhandled").error(
            "unhandled exception in %s",
            name,
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )

    sys.excepthook = main_thread
    threading.excepthook = other_thread
