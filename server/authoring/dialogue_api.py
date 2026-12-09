"""The dialogue routes under /api/v1/projects/<slug>/dialogue (docs/dialogue.md).

Reading, from the game's files through the adapter a source names (core/dialogue):

    GET  .../dialogue                                      the sources, each with its conversations
    GET  .../dialogue/<source>/conversations/<id>          one conversation, conditions and effects in words
    GET  .../dialogue/<source>/portraits/<speaker>         the speaker's headshot (an image)

Editing, on a record of the `dialogue` kind (a copy of a conversation, with revisions):

    POST .../dialogue/<source>/conversations/<id>/record   make the record (or answer the one that exists)
    GET  .../dialogue/records/<entity>                     the record as the page shows it
    GET  .../dialogue/records/<entity>/game-diff           what writing it to the game would change, as a diff
    POST .../dialogue/records/<entity>/write-to-game       write it: {revision, sha256} of what the diff showed

Records are edited with the ordinary entity routes. The game's files are only ever written by `write-to-game`,
and only when the source is `writable`, the record is at the revision the person saw and the file is as the diff
showed it. Nothing else here writes a game file.
"""

import difflib
import hashlib
import os
from pathlib import Path
from typing import Any

from authoring.replies import BadRequest, FileBody
from core import conditions
from core.dialogue.readers import READERS
from core.dialogue.source import DialogueSource
from core.errors import Conflict, NotFound
from core.vocabulary import Vocabulary, load_vocabulary
from core.world import World

DIALOGUE_KIND = (
    "conversation"  # a built-in kind (core/builtin_kinds), apart from any game kind named dialogue
)
EFFECT_KEY = "do"  # the effect key of a project with no vocabulary; the reader's own effects use it
OPERATORS = {  # the plain words of a project with no vocabulary
    "eq": {"text": "is"},
    "ne": {"text": "is not"},
    "gt": {"text": "is above"},
    "gte": {"text": "is at least"},
    "lt": {"text": "is below"},
    "lte": {"text": "is at most"},
    "has": {"text": "has"},
}


def route(
    world: World, method: str, rest: list[str], body: dict[str, Any] | None = None
) -> tuple[int, Any]:
    """`rest` is the path after .../dialogue."""
    sources = world.project.dialogue_sources
    if not rest:
        return 200, _only_get(method, lambda: {"sources": [_listing(world, s) for s in sources]})
    if rest[0] == "records" and len(rest) >= 2:
        return _record_route(world, method, rest[1], rest[2:], body or {})
    source = _source(sources, rest[0])
    if len(rest) == 3 and rest[1] == "conversations":
        return 200, _only_get(method, lambda: _conversation(world, source, rest[2]))
    if len(rest) == 3 and rest[1] == "portraits":
        return 200, _only_get(method, lambda: _portrait(source, rest[2]))
    if len(rest) == 4 and rest[1] == "conversations" and rest[3] == "record":
        if method != "POST":
            raise BadRequest(405, "method_not_allowed", f"{method} is not allowed here")
        return _import(world, source, rest[2])
    raise BadRequest(404, "route_not_found", "no such route")


def _only_get(method: str, answer: Any) -> Any:
    if method != "GET":
        raise BadRequest(405, "method_not_allowed", f"{method} is not allowed here")
    return answer()


def _record_route(
    world: World, method: str, entity_id: str, rest: list[str], body: dict[str, Any]
) -> tuple[int, Any]:
    entity, source = _record(world, entity_id)
    if not rest:
        return 200, _only_get(method, lambda: _record_view(world, source, entity))
    if rest == ["game-diff"]:
        return 200, _only_get(method, lambda: _game_diff(source, entity))
    if rest == ["write-to-game"]:
        if method != "POST":
            raise BadRequest(405, "method_not_allowed", f"{method} is not allowed here")
        return 200, _write_to_game(source, entity, body)
    raise BadRequest(404, "route_not_found", "no such route")


def _source(sources: tuple[DialogueSource, ...], source_id: str) -> DialogueSource:
    for source in sources:
        if source.id == source_id:
            return source
    raise NotFound(f"no dialogue source {source_id!r}", "dialogue_source_not_found")


def copies_of(world: World, source: DialogueSource) -> dict[str, str]:
    """The ids of this source's records, by conversation id."""
    return {
        str(e["data"]["conversation"]): e["id"]
        for e in world.list_entities(DIALOGUE_KIND)
        if e["data"].get("source") == source.id
    }


def _listing(world: World, source: DialogueSource) -> dict[str, Any]:
    records = copies_of(world, source)
    reader = READERS[source.adapter]

    def portrait(speaker: str | None) -> str | None:
        """The headshot of a conversation's speaker, for the list beside it."""
        if speaker is None or not reader.portrait(source, speaker):
            return None
        return f"/api/v1/projects/{world.project.slug}/dialogue/{source.id}/portraits/{speaker}"

    return {
        "id": source.id,
        "name": source.name,
        "adapter": source.adapter,
        "writable": source.writable,
        "conversations": [
            {**c, "record": records.get(c["id"]), "portrait": portrait(c["speaker"])}
            for c in reader.conversations(source)
        ],
    }


def _portrait(source: DialogueSource, speaker: str) -> FileBody:
    file = READERS[source.adapter].portrait(source, speaker)
    if file is None:
        raise NotFound(f"no portrait for {speaker!r}", "portrait_not_found")
    return FileBody(file.read_bytes(), "image/png", file.name, inline=True)


def _vocabulary(world: World) -> Vocabulary:
    schema_dir = world.project.schema_dir
    found = load_vocabulary(schema_dir) if schema_dir else None
    if found:
        return found
    return Vocabulary({}, {}, (), OPERATORS, {}, EFFECT_KEY, {}, {}, ())


def _conversation(world: World, source: DialogueSource, conversation_id: str) -> dict[str, Any]:
    found: dict[str, Any] = READERS[source.adapter].conversation(source, conversation_id)
    return _decorate(world, source, found)


def _decorate(world: World, source: DialogueSource, found: dict[str, Any]) -> dict[str, Any]:
    """Add what a person reads: the headshot URLs, the words for each condition and effect, dangling targets."""
    vocabulary = _vocabulary(world)

    def when(condition: object) -> str | None:
        return None if condition is None else conditions.text(vocabulary, condition)

    def says(effects: list[Any]) -> list[str]:
        return [conditions.effect_text(vocabulary, e) for e in effects]

    reader = READERS[source.adapter]
    for speaker in found["speakers"]:
        speaker["portrait"] = (
            f"/api/v1/projects/{world.project.slug}/dialogue/{source.id}/portraits/{speaker['id']}"
            if reader.portrait(source, speaker["id"])
            else None
        )
    ids = {b["id"] for b in found["blocks"]}
    for block in found["blocks"]:
        block["when"] = when(block.get("requires"))
        block["effect_words"] = says(block.get("effects") or [])
        for variant in block.get("variants") or []:
            variant["when"] = when(variant.get("requires"))
        for choice in block["choices"]:
            choice["when"] = when(choice.get("requires"))
            choice["effect_words"] = says(choice.get("effects") or [])
            choice["missing"] = choice["next"] is not None and choice["next"] not in ids
    return found


def _record(world: World, entity_id: str) -> tuple[dict[str, Any], DialogueSource]:
    entity = world.get_entity(entity_id)
    if entity["kind"] != DIALOGUE_KIND:
        raise NotFound(f"{entity_id!r} is not a dialogue record", "not_a_dialogue_record")
    return entity, _source(world.project.dialogue_sources, str(entity["data"].get("source")))


def _record_view(world: World, source: DialogueSource, entity: dict[str, Any]) -> dict[str, Any]:
    data = entity["data"]
    found: dict[str, Any] = {
        "id": data["conversation"],
        "title": data["name"],
        "source": source.id,
        "start": "greeting",
        "speakers": [dict(s, portrait=False) for s in data["speakers"]],
        "blocks": [_with_defaults(b) for b in data["blocks"]],
    }
    view = _decorate(world, source, found)
    view["record"] = {
        "id": entity["id"],
        "revision": entity["revision"],
        "archived": entity["archived"],
    }
    view["writable"] = source.writable
    return view


def _with_defaults(block: dict[str, Any]) -> dict[str, Any]:
    return {"requires": None, "effects": [], "variants": [], "quoted": False, **block}


def _import(world: World, source: DialogueSource, conversation_id: str) -> tuple[int, Any]:
    """The record of a conversation: the one that exists (200), or a new one made from the game's file (201)."""
    existing = copies_of(world, source).get(conversation_id)
    if existing:
        return 200, world.get_entity(existing)
    data = fresh_data(source, conversation_id)
    return 201, world.create_entity(DIALOGUE_KIND, data, f"Imported from {source.name}")


def fresh_data(source: DialogueSource, conversation_id: str) -> dict[str, Any]:
    """The record data the game's file gives now (what Edit a copy stores, and what a re-import compares to)."""
    found = READERS[source.adapter].conversation(source, conversation_id)
    people = {s["id"]: s for s in found["speakers"]}
    people.setdefault("narrator", {"id": "narrator", "name": "Narration", "role": "narrator"})
    people.setdefault("player", {"id": "player", "name": "You", "role": "player"})
    return {
        "name": found["title"],
        "source": source.id,
        "conversation": conversation_id,
        "speakers": [{k: s[k] for k in ("id", "name", "role")} for s in people.values()],
        "blocks": [_block_data(b) for b in found["blocks"]],
    }


def _block_data(block: dict[str, Any]) -> dict[str, Any]:
    """A block as a record keeps it: no words, no flags the page derives."""
    return {
        "id": block["id"],
        "label": block["label"],
        "kind": block["kind"],
        "quoted": block["quoted"],
        "requires": block["requires"],
        "effects": block["effects"],
        "lines": block["lines"],
        "variants": block["variants"],
        "choices": [{k: v for k, v in c.items() if k != "missing"} for c in block["choices"]],
    }


def _game_file(source: DialogueSource, entity: dict[str, Any]) -> tuple[Path, str, str]:
    """(the game's file, the text it would have with the record written, the text it has now)."""
    path, new = READERS[source.adapter].merge(
        source, str(entity["data"]["conversation"]), entity["data"]
    )
    return path, new, path.read_text(encoding="utf-8")


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _game_diff(source: DialogueSource, entity: dict[str, Any]) -> dict[str, Any]:
    path, new, current = _game_file(source, entity)
    name = str(path.relative_to(source.root))
    diff = "".join(
        difflib.unified_diff(
            current.splitlines(keepends=True),
            new.splitlines(keepends=True),
            f"game/{name}",
            f"studio/{name}",
        )
    )
    return {
        "file": name,
        "changed": new != current,
        "diff": diff,
        "sha256": _sha(current),
        "revision": entity["revision"],
        "writable": source.writable,
    }


def _write_to_game(
    source: DialogueSource, entity: dict[str, Any], body: dict[str, Any]
) -> dict[str, Any]:
    """Write the record into the game's file, in the game's format. The body is what the diff carried: the record's
    `revision` and the file's `sha256`; if either has moved on, nothing is written."""
    if not source.writable:
        raise Conflict(
            f'source {source.id!r} is read-only; set "writable": true in the project file',
            "source_read_only",
        )
    if body.get("revision") != entity["revision"]:
        raise Conflict(
            "the record changed since the diff was shown; read the diff again", "stale_record"
        )
    path, new, current = _game_file(source, entity)
    name = str(path.relative_to(source.root))
    if body.get("sha256") != _sha(current):
        raise Conflict(
            "the game's file changed since the diff was shown; read the diff again",
            "game_file_changed",
        )
    if new == current:
        return {
            "file": name,
            "written": False,
            "sha256": _sha(current),
            "revision": entity["revision"],
        }
    temp = path.with_name(f".{path.name}.studio-write")
    temp.write_text(new, encoding="utf-8")
    os.replace(temp, path)
    return {"file": name, "written": True, "sha256": _sha(new), "revision": entity["revision"]}
