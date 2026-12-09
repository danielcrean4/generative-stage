"""The Inbox: what finished since you last looked, newest first, from the Studio's own runs and from a results feed.

The feed is a JSONL file, one line per finished job `{id, kind, status, outputs, record, sheet, seconds, error, ts}`
(`status` is `accepted`, `rejected` or `error`), named by `results_feed` in the machine config (the file, or a folder
holding `results.jsonl`). The Studio only reads it and names no tool behind it. A picture is served only when a line of
the feed names it, so the feed cannot be used to read other files.
"""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

from authoring import approval, run_view
from authoring.machine_config import MachineConfig
from authoring.replies import FileBody
from core.errors import Invalid, NotFound

FEED_FILE = "results.jsonl"
MAX_LINES = 500
MAX_PICTURE = 20_000_000
STUDIO_VERDICT = {
    "generated": "pass",
    "succeeded": "pass",
    "review": "review",
    "failed": "fail",
    "interrupted": "fail",
}
FEED_VERDICT = {"accepted": "pass", "rejected": "fail", "error": "fail"}


def feed_file(config: MachineConfig) -> Path | None:
    feed = config.results_feed
    if feed is None:
        return None
    return feed / FEED_FILE if feed.is_dir() else feed


def _utc(text: object) -> str | None:
    try:
        moment = datetime.fromisoformat(str(text))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC).isoformat(timespec="seconds")


def _lines(file: Path) -> list[tuple[int, dict[str, Any]]]:
    """(line number, the line) of the last MAX_LINES readable lines."""
    try:
        text = file.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    found = []
    for number, line in enumerate(text):
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            found.append((number, row))
    return found[-MAX_LINES:]


def _picture(row: dict[str, Any]) -> Path | None:
    """The picture a line shows: its contact sheet, else its first image output, if the file is there."""
    named = [row.get("sheet"), *(row.get("outputs") or [])]
    for name in named:
        if not isinstance(name, str):
            continue
        media = run_view.media_type(name)
        path = Path(name)
        if media and media.startswith("image/") and path.is_file():
            return path
    return None


def _record(row: dict[str, Any]) -> Path | None:
    """The job record a feed line names, when it is a provenance.json that is there."""
    named = row.get("record")
    if not isinstance(named, str) or Path(named).name != approval.RECORD:
        return None
    path = Path(named)
    return path if path.is_file() else None


def _approval(row: dict[str, Any]) -> dict[str, Any]:
    try:
        return approval.status(_record(row))
    except Invalid:
        return {"state": "no_record"}


def _feed_item(number: int, row: dict[str, Any]) -> dict[str, Any]:
    status = str(row.get("status"))
    seconds = row.get("seconds")
    return {
        "id": f"feed:{number}",
        "source": "feed",
        "kind": str(row.get("kind") or ""),
        "title": str(row.get("id") or ""),
        "verdict": FEED_VERDICT.get(status, "fail"),
        "status": status,
        "seconds": float(seconds) if isinstance(seconds, int | float) else None,
        "when": _utc(row.get("ts")),
        "thumb": f"/api/v1/inbox/files/{number}" if _picture(row) else None,
        "record": row.get("record") if isinstance(row.get("record"), str) else None,
        "message": row.get("error") if isinstance(row.get("error"), str) else None,
        "run": None,
        "approval": _approval(row),
    }


def _studio_item(row: dict[str, Any]) -> dict[str, Any]:
    started, finished = _utc(row.get("started")), _utc(row.get("finished"))
    seconds = None
    if started and finished:
        seconds = (
            datetime.fromisoformat(finished) - datetime.fromisoformat(started)
        ).total_seconds()
    status = row.get("status")
    return {
        "id": f"studio:{row['run_id']}",
        "source": "studio",
        "kind": "run",
        "title": row["run_id"],
        "verdict": STUDIO_VERDICT.get(str(status), "running" if status else "fail"),
        "status": status,
        "seconds": seconds,
        "when": finished or _utc(row.get("modified")),
        "thumb": f"/api/v1/inbox/runs/{quote(str(row['run_id']), safe='')}/picture",
        "record": None,
        "message": row.get("error") if isinstance(row.get("error"), str) else None,
        "run": row["run_id"],
        "approval": {"state": "no_record"},
    }


def inbox(config: MachineConfig, limit: int = 100) -> dict[str, Any]:
    """Finished work from both places, newest first, `limit` rows."""
    items: list[dict[str, Any]] = []
    file = feed_file(config)
    if file is not None:
        items += [_feed_item(n, row) for n, row in _lines(file)]
    if config.runs_root.is_dir():
        items += [_studio_item(r) for r in run_view.list_runs(config.runs_root, limit)["runs"]]
    items.sort(key=lambda item: item["when"] or "", reverse=True)
    return {
        "feed": {"configured": file is not None, "readable": bool(file and file.is_file())},
        "items": items[:limit],
    }


def picture(config: MachineConfig, number: str) -> FileBody:
    file = feed_file(config)
    if file is None or not number.isdigit():
        raise NotFound("no such picture", "picture_not_found")
    for n, row in _lines(file):
        if n == int(number):
            path = _picture(row)
            if path is None or path.stat().st_size > MAX_PICTURE:
                break
            media = run_view.media_type(path.name) or "application/octet-stream"
            return FileBody(path.read_bytes(), media, path.name, inline=True)
    raise NotFound("no such picture", "picture_not_found")


def run_picture(config: MachineConfig, run_id: str) -> FileBody:
    """The picture standing for one of the Studio's own runs (the row's thumbnail)."""
    try:
        served = run_view.run_picture(config.runs_root, run_id)
    except run_view.NotFound as error:
        raise NotFound("no such picture", "picture_not_found") from error
    if served.size > MAX_PICTURE:
        raise NotFound("no such picture", "picture_not_found")
    return FileBody(served.path.read_bytes(), served.media_type, served.path.name, inline=True)


def decide(config: MachineConfig, number: str, body: dict[str, Any]) -> dict[str, Any]:
    """A person's Approve or Reject on a feed line: writes the mark into the job record the line names (see
    authoring/approval.py for the format). A line with no job record gets nothing written."""
    file = feed_file(config)
    decision, note = body.get("decision"), body.get("note", "")
    if decision not in ("approve", "reject") or not isinstance(note, str):
        raise Invalid(
            "/decision: expected approve or reject, and a note that is text", field="/decision"
        )
    for n, row in _lines(file) if file and number.isdigit() else []:
        if n == int(number):
            record = _record(row)
            if record is None:
                raise NotFound("this job has no provenance.json to mark", "no_job_record")
            act = approval.approve if decision == "approve" else approval.reject
            return act(record, config.person, note)
    raise NotFound("no such job in the feed", "job_not_found")
