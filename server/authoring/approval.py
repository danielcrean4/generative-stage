"""The person's approval mark on a generated asset, written where the game's install step reads it.

The format is a contract with the host game, whose own `approval.py` is the spec. A job's
`provenance.json` holds `"approval": {"by": NAME, "on": "YYYY-MM-DD", "note": TEXT}`, and the game refuses to install
a job without one naming a person. This module writes and reads exactly that key (the same JSON layout: indent 2,
a trailing newline), so `python3 -I approval.py OUT JOB --check` agrees with it. Keep the two in step; each names the other.

Two keys beyond that spec, which the game's check ignores:
- `rejection` ({by, on, note}): a person said no. Rejecting also removes any `approval`, so the game then refuses the
  job; approving removes a `rejection`.
- `installed` ({on, commit}): written by the game's install step, when it does; the Studio only reads it.

`by` is the person's name from the machine config (`person`), never from a request, so an agent calling the API cannot
sign as someone. A candidate with no provenance.json beside it has no job record: nothing is written.
"""

import json
import os
import time
from pathlib import Path
from typing import Any

from core.errors import Conflict, Invalid

RECORD = "provenance.json"


def record_near(file: Path, stop: Path) -> Path | None:
    """The job record of a candidate file: the nearest provenance.json in its folder or a parent up to `stop`."""
    stop = stop.resolve()
    folder = file.resolve().parent
    while folder == stop or stop in folder.parents:
        record = folder / RECORD
        if record.is_file():
            return record
        if folder == stop:
            break
        folder = folder.parent
    return None


def _read(record: Path) -> dict[str, Any]:
    try:
        doc = json.loads(record.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise Invalid(
            f"{record.name} cannot be read as JSON ({error})", "bad_job_record"
        ) from error
    if not isinstance(doc, dict):
        raise Invalid(f"{record.name} does not hold a JSON object", "bad_job_record")
    return doc


def status(record: Path | None) -> dict[str, Any]:
    """`state` is approved, rejected, not_approved or no_record; plus the mark, and the game's `installed` if it wrote one."""
    if record is None:
        return {"state": "no_record"}
    doc = _read(record)
    mark, no = doc.get("approval"), doc.get("rejection")
    found: dict[str, Any] = {"state": "not_approved", "record": record.name}
    if isinstance(mark, dict) and str(mark.get("by", "")).strip():
        found.update(state="approved", approval=mark)
    elif isinstance(no, dict):
        found.update(state="rejected", rejection=no)
    if isinstance(doc.get("installed"), dict):
        found["installed"] = doc["installed"]
    return found


def _write(record: Path, doc: dict[str, Any]) -> None:
    temp = record.with_name(f".{record.name}.studio-write")
    temp.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, record)


def _person(person: str | None) -> str:
    if not person or not person.strip():
        raise Conflict(
            "no person is set: put your name as `person` in the machine config, so the mark says who approved",
            "person_not_set",
        )
    return person.strip()


def approve(record: Path, person: str | None, note: str = "") -> dict[str, Any]:
    by = _person(person)
    doc = _read(record)
    doc["approval"] = {"by": by, "on": time.strftime("%Y-%m-%d"), "note": note}
    doc.pop("rejection", None)
    _write(record, doc)
    return status(record)


def reject(record: Path, person: str | None, note: str = "") -> dict[str, Any]:
    by = _person(person)
    doc = _read(record)
    doc["rejection"] = {"by": by, "on": time.strftime("%Y-%m-%d"), "note": note}
    doc.pop("approval", None)
    _write(record, doc)
    return status(record)
