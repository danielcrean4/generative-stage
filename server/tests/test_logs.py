"""The log file: its lines, levels, pruning and the stack of an unhandled exception."""

import logging
import re
import sys
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

from authoring import api_v1, logs

LINE = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3} (TRACE|DEBUG|INFO |WARN |ERROR) \S+ .+")


@pytest.fixture(autouse=True)
def clean_logging() -> Iterator[None]:
    """Each test starts a log and leaves the process as it found it."""
    hooks = (sys.excepthook, threading.excepthook)
    names = [n for n in logging.root.manager.loggerDict]
    yield
    root = logging.getLogger()
    for handler in [h for h in root.handlers if h.get_name() == logs.HANDLER_NAME]:
        root.removeHandler(handler)
        handler.close()
    for name in logging.root.manager.loggerDict:
        if name not in names:
            continue
        logging.getLogger(name).setLevel(logging.NOTSET)
    root.setLevel(logging.WARNING)
    sys.excepthook, threading.excepthook = hooks


def lines(path: Path) -> list[str]:
    for handler in logging.getLogger().handlers:
        handler.flush()
    return path.read_text().splitlines()


def test_a_line_is_time_level_category_message(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("RPG_LOG_DIR", str(tmp_path))
    path = logs.setup("studio")
    assert path.parent == tmp_path / "studio" and path.name.startswith("studio-")
    logging.getLogger("authoring.api").info("POST /x 201")
    logging.getLogger("authoring.api").warning("slow")
    written = lines(path)
    assert all(LINE.match(line) for line in written)
    assert any(" INFO  authoring.api POST /x 201" in line for line in written)
    assert any(" WARN  authoring.api slow" in line for line in written)


def test_levels_default_to_info_and_a_category_can_go_lower(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("RPG_LOG_DIR", str(tmp_path))
    monkeypatch.setenv("RPG_LOG", "Warn,authoring.api=Trace")
    path = logs.setup("studio")
    logging.getLogger("authoring.api").log(logs.TRACE, "fine detail")
    logging.getLogger("authoring.jobs").info("below the default")
    logging.getLogger("authoring.jobs").error("kept")
    written = "\n".join(lines(path))
    assert "TRACE authoring.api fine detail" in written
    assert "below the default" not in written
    assert "ERROR authoring.jobs kept" in written


def test_parse_levels_ignores_what_it_does_not_know() -> None:
    assert logs.parse_levels("") == (20, {})
    assert logs.parse_levels("debug") == (10, {})
    assert logs.parse_levels("Debug, a.b = Trace, c=loud, nonsense") == (10, {"a.b": 5})


def test_only_the_last_twenty_runs_are_kept(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("RPG_LOG_DIR", str(tmp_path))
    folder = tmp_path / "studio"
    folder.mkdir()
    for n in range(25):
        (folder / f"studio-20260101-0000{n:02d}-1.log").write_text("old\n")
    path = logs.setup("studio")
    kept = sorted(p.name for p in folder.glob("studio-*.log"))
    assert len(kept) == logs.KEEP and path.name in kept
    assert "studio-20260101-000000-1.log" not in kept and "studio-20260101-000024-1.log" in kept


def test_an_unhandled_exception_is_written_with_its_stack(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("RPG_LOG_DIR", str(tmp_path))
    path = logs.setup("studio")

    def boom() -> None:
        raise ValueError("the thread broke")

    thread = threading.Thread(target=boom, name="worker-1")
    thread.start()
    thread.join()
    try:
        raise RuntimeError("main broke")
    except RuntimeError:
        kind, error, tb = sys.exc_info()
        assert kind and error
        sys.excepthook(kind, error, tb)
    text = "\n".join(lines(path))
    assert (
        "ERROR unhandled unhandled exception in worker-1" in text
        and "ValueError: the thread broke" in text
    )
    assert "ERROR unhandled unhandled exception" in text and "RuntimeError: main broke" in text
    assert "Traceback (most recent call last)" in text and "in boom" in text


def test_a_bug_in_a_request_leaves_its_stack_and_a_quiet_reply(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("RPG_LOG_DIR", str(tmp_path))
    path = logs.setup("studio")

    def broken(*args: object, **kwargs: object) -> None:
        raise KeyError("secret detail")

    monkeypatch.setattr(api_v1, "_route", broken)
    from email.message import Message

    headers = Message()
    headers["Host"] = "127.0.0.1:1"
    headers["X-Studio-Request"] = "1"
    status, body = api_v1.handle(object(), "GET", "/api/v1/projects", headers, lambda n: b"", 1)  # type: ignore[arg-type]
    assert status == 500 and "secret detail" not in str(body)
    text = "\n".join(lines(path))
    assert (
        "ERROR authoring.api_v1 GET /api/v1/projects failed" in text
        and "KeyError" in text
        and "Traceback" in text
    )
