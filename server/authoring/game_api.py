"""The game folder: where the project's game data is, how far the Studio's copies have drifted from it, and
a re-import that brings them back. The game is the source of truth (#50); dialogue is read live, so only the
copies (records of the `conversation` kind) can be behind.

    GET  .../game            sources with their folder's git commit and newest change, and how many copies differ
    PUT  .../game            {"dialogue_sources": [...]}  replace the sources, checked as the project file is
    POST .../game/reimport   {"source": id, "records": [...]}  without records, a preview of what would change;
                             with them, a new revision of each named copy, taken from the game's file now
"""

import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from authoring.dialogue_api import DIALOGUE_KIND, fresh_data
from authoring.replies import BadRequest
from core.dialogue.source import DialogueSource
from core.errors import Invalid, NotFound
from core.project_file import load_project_file, write_dialogue_sources
from core.world import World


def route(world: World, method: str, rest: list[str], body: dict[str, Any]) -> tuple[int, Any]:
    if not rest:
        if method == "GET":
            return 200, status(world)
        if method == "PUT":
            write_dialogue_sources(world.project.file, body.get("dialogue_sources"))
            return 200, status(_reopened(world))
    if rest == ["reimport"] and method == "POST":
        return 200, _reimport(world, body)
    if not rest or rest == ["reimport"]:
        raise BadRequest(405, "method_not_allowed", f"{method} is not allowed here")
    raise BadRequest(404, "route_not_found", "no such route")


def _reopened(world: World) -> World:
    from core.workspace import open_world

    return open_world(load_project_file(world.project.file))


def status(world: World) -> dict[str, Any]:
    return {
        "read_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "sources": [_source_status(world, s) for s in world.project.dialogue_sources],
    }


def _source_status(world: World, source: DialogueSource) -> dict[str, Any]:
    found: dict[str, Any] = {
        "id": source.id,
        "name": source.name,
        "adapter": source.adapter,
        "root": str(source.root),
        "writable": source.writable,
        "speakers": str(source.speakers.relative_to(source.root)),
        "dialogue": str(source.dialogue.relative_to(source.root)),
        "portraits": str(source.portraits.relative_to(source.root)) if source.portraits else None,
        **_git(source.root),
        "newest_change": _newest(source.dialogue),
    }
    changes = _plan(world, source)
    found["copies"] = {
        "total": len(changes),
        "behind": sum(1 for c in changes if c["state"] != "same"),
    }
    return found


def _git(root: Path) -> dict[str, Any]:
    def run(*args: str) -> str | None:
        try:
            done = subprocess.run(  # noqa: S603
                ["git", "-C", str(root), *args],  # noqa: S607
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        return done.stdout.strip() if done.returncode == 0 else None

    commit = run("rev-parse", "--short", "HEAD")
    dirty = run("status", "--porcelain", "--", ".")
    return {"commit": commit, "dirty": bool(dirty) if commit else None}


def _newest(folder: Path) -> str | None:
    times = [f.stat().st_mtime for f in folder.rglob("*") if f.is_file()] if folder.is_dir() else []
    if not times:
        return None
    return datetime.fromtimestamp(max(times), UTC).isoformat(timespec="seconds")


def _plan(world: World, source: DialogueSource) -> list[dict[str, Any]]:
    """Every copy of this source's conversations against the game's file now: same, changed or removed."""
    out: list[dict[str, Any]] = []
    for entity in world.list_entities(DIALOGUE_KIND):
        data = entity["data"]
        if data.get("source") != source.id:
            continue
        item: dict[str, Any] = {
            "record": entity["id"],
            "conversation": data["conversation"],
            "title": data["name"],
            "revision": entity["revision"],
            "edited": entity["revision"] > 1,
            "updated_at": entity["updated_at"],
        }
        try:
            fresh = fresh_data(source, str(data["conversation"]))
        except NotFound:
            out.append({**item, "state": "removed", "blocks": {}})
            continue
        except Invalid as error:
            out.append({**item, "state": "unreadable", "blocks": {}, "problem": str(error)})
            continue
        blocks = _block_changes(data["blocks"], fresh["blocks"])
        same = _canon(fresh) == _canon({k: data.get(k) for k in fresh})
        out.append({**item, "state": "same" if same else "changed", "blocks": blocks})
    return out


def _canon(value: Any) -> str:
    return json.dumps(value, sort_keys=True)


def _block_changes(have: list[dict[str, Any]], fresh: list[dict[str, Any]]) -> dict[str, list[str]]:
    mine = {b["id"]: b for b in have}
    theirs = {b["id"]: b for b in fresh}
    return {
        "added": [i for i in theirs if i not in mine],
        "removed": [i for i in mine if i not in theirs],
        "changed": [i for i in theirs if i in mine and _canon(mine[i]) != _canon(theirs[i])],
    }


def _reimport(world: World, body: dict[str, Any]) -> dict[str, Any]:
    wanted = body.get("source")
    source = next((s for s in world.project.dialogue_sources if s.id == wanted), None)
    if source is None:
        raise NotFound(f"no dialogue source {wanted!r}", "dialogue_source_not_found")
    changes = _plan(world, source)
    chosen = body.get("records")
    if chosen is None:
        return {"source": source.id, "applied": False, "changes": changes}
    if not isinstance(chosen, list) or not all(isinstance(r, str) for r in chosen):
        raise Invalid("/records: expected a list of record ids", field="/records")
    by_record = {c["record"]: c for c in changes}
    for record in chosen:
        if record not in by_record or by_record[record]["state"] != "changed":
            raise Invalid(f"/records: {record!r} is not a copy with changes", field="/records")
    for record in chosen:
        entity = world.get_entity(record)
        world.update_entity(
            record,
            entity["revision"],
            fresh_data(source, str(entity["data"]["conversation"])),
            f"Re-imported from {source.name}",
        )
    return {"source": source.id, "applied": True, "changes": _plan(world, source)}
