"""The adapter for the topic-tree format: one JSON file per speaker.

    {"greeting": {"text": ...}, "topics": {"<name>": {"text", "requires", "variants", "choices"}}, "nodes": {...}}

A topic or node holds the speaker's `text` (narration and quoted speech together), optional `variants` (another text
when a condition holds) and `choices` the player can pick, each with `text`, `requires`, `effects`, `once` and a
`next` that names a node or ends the conversation. A node may also set a quest stage (`quest`). The speakers file is a
list of `{id, name, dialogue}`; headshots are `<speaker id>.png` in the portraits folder. Files with no speaker listed
still read, with the file's name as the title and no portrait.
"""

import copy
import json
import re
from pathlib import Path
from typing import Any

from core.dialogue.source import DialogueSource
from core.errors import Invalid, NotFound

NARRATOR = "narrator"
PLAYER = "player"
PLAYER_NAME = "You"
ID = re.compile(r"[A-Za-z0-9_-]+")


def _read(file: Path) -> Any:
    try:
        return json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise Invalid(f"{file.name}: cannot read ({error})", "bad_dialogue_file") from error


def _speakers(source: DialogueSource) -> dict[str, dict[str, Any]]:
    """Speakers by the stem of their dialogue file."""
    listed = _read(source.speakers)
    if not isinstance(listed, list):
        raise Invalid(f"{source.speakers.name}: expected a list of speakers", "bad_dialogue_file")
    found: dict[str, dict[str, Any]] = {}
    for entry in listed:
        if isinstance(entry, dict) and isinstance(entry.get("id"), str) and entry.get("dialogue"):
            found[Path(str(entry["dialogue"])).stem] = entry
    return found


def _files(source: DialogueSource) -> dict[str, Path]:
    return {f.stem: f for f in sorted(source.dialogue.glob("*.json")) if ID.fullmatch(f.stem)}


def _title(stem: str, speaker: dict[str, Any] | None) -> str:
    if speaker:
        return str(speaker.get("name") or speaker["id"])
    return stem.replace("_", " ").replace("-", " ").title()


def conversations(source: DialogueSource) -> list[dict[str, Any]]:
    speakers = _speakers(source)
    return [
        {
            "id": stem,
            "title": _title(stem, speakers.get(stem)),
            "speaker": speakers[stem]["id"] if stem in speakers else None,
        }
        for stem in _files(source)
    ]


def portrait(source: DialogueSource, speaker_id: str) -> Path | None:
    if source.portraits is None or not ID.fullmatch(speaker_id):
        return None
    file = source.portraits / f"{speaker_id}.png"
    return file if file.is_file() else None


def conversation(source: DialogueSource, conversation_id: str) -> dict[str, Any]:
    files = _files(source)
    if conversation_id not in files:
        raise NotFound(f"no conversation {conversation_id!r}", "conversation_not_found")
    raw = _read(files[conversation_id])
    if not isinstance(raw, dict):
        raise Invalid(f"{files[conversation_id].name}: expected an object", "bad_dialogue_file")
    entry = _speakers(source).get(conversation_id)
    voice = str(entry["id"]) if entry else conversation_id
    people: dict[str, dict[str, Any]] = {
        voice: {
            "id": voice,
            "name": _title(conversation_id, entry),
            "role": "npc",
            "portrait": portrait(source, voice) is not None,
        }
    }
    blocks = [_block(raw.get("greeting"), "greeting", "greeting", "Greeting", voice, people)]
    for name, topic in (raw.get("topics") or {}).items():
        blocks.append(_block(topic, f"topic:{name}", "topic", name, voice, people))
    nodes = raw.get("nodes") or {}
    for name, node in nodes.items():
        blocks.append(_block(node, f"node:{name}", "node", name, voice, people))
    known = {b["id"] for b in blocks}
    for block in blocks:
        for choice in block["choices"]:
            if choice["next"] is not None:
                choice["next"] = f"node:{choice['next']}"
                choice["missing"] = choice["next"] not in known
    if any(c["speaker"] == PLAYER for b in blocks for c in b["choices"]):
        people[PLAYER] = {
            "id": PLAYER,
            "name": PLAYER_NAME,
            "role": "player",
            "portrait": portrait(source, PLAYER) is not None,
        }
    return {
        "id": conversation_id,
        "title": _title(conversation_id, entry),
        "source": source.id,
        "start": "greeting",
        "speakers": list(people.values()),
        "blocks": blocks,
    }


def _block(
    raw: Any, block_id: str, kind: str, label: str, voice: str, people: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    effects = []
    if isinstance(raw.get("quest"), dict):
        quest = raw["quest"]
        effects.append({"do": "set stage", "quest": quest.get("id"), "stage": quest.get("stage")})
    return {
        "id": block_id,
        "label": label,
        "kind": kind,
        "requires": raw.get("requires"),
        "effects": effects,
        "quoted": _quoted(raw.get("text")),
        "lines": _lines(raw.get("text"), voice, people),
        "variants": [
            {
                "requires": v.get("requires"),
                "quoted": _quoted(v.get("text")),
                "lines": _lines(v.get("text"), voice, people),
            }
            for v in raw.get("variants") or []
            if isinstance(v, dict)
        ],
        "choices": [
            {
                "id": c.get("id"),
                "text": str(c.get("text", "")),
                "speaker": PLAYER,
                "requires": c.get("requires"),
                "effects": list(c.get("effects") or []),
                "once": bool(c.get("once")),
                "next": c.get("next"),
            }
            for c in raw.get("choices") or []
            if isinstance(c, dict)
        ],
    }


def _quoted(text: Any) -> bool:
    """Whether the speech in a text is in quotation marks (a bare text is the speaker's whole, unquoted)."""
    return len(str(text or "").split('"')) % 2 == 1 and '"' in str(text)


def _lines(text: Any, voice: str, people: dict[str, dict[str, Any]]) -> list[dict[str, str]]:
    """Quoted words are the speaker's; what stands outside the quotes is narration. A text with no quotes, or
    with an unpaired quote, is the speaker's whole."""
    text = str(text or "").strip()
    if not text:
        return []
    parts = text.split('"')
    if len(parts) == 1 or len(parts) % 2 == 0:
        return [{"speaker": voice, "kind": "say", "text": text}]
    lines = []
    for i, part in enumerate(parts):
        part = part.strip()
        if not part:
            continue
        if i % 2:
            lines.append({"speaker": voice, "kind": "say", "text": part})
        else:
            people.setdefault(
                NARRATOR,
                {"id": NARRATOR, "name": "Narration", "role": "narrator", "portrait": False},
            )
            lines.append({"speaker": NARRATOR, "kind": "narration", "text": part})
    return lines


# Writing back. The Studio never edits a game file in place: `merge` returns the file's new text for a person to
# read as a diff and confirm. Whatever the Studio did not change is kept exactly as the game wrote it.


def conversation_file(source: DialogueSource, conversation_id: str) -> Path:
    files = _files(source)
    if conversation_id not in files:
        raise NotFound(f"no conversation {conversation_id!r}", "conversation_not_found")
    return files[conversation_id]


def _essence(block: dict[str, Any]) -> dict[str, Any]:
    """What a block says, without the words around it, to tell an edited block from an untouched one."""
    return {
        "requires": block.get("requires"),
        "effects": block.get("effects") or [],
        "quoted": bool(block.get("quoted")),
        "lines": [(ln["speaker"], ln["kind"], ln["text"]) for ln in block.get("lines") or []],
        "variants": [_variant_essence(v) for v in block.get("variants") or []],
        "choices": [_choice_essence(c) for c in block.get("choices") or []],
    }


def _variant_essence(v: dict[str, Any]) -> dict[str, Any]:
    return {
        "requires": v.get("requires"),
        "quoted": bool(v.get("quoted")),
        "lines": [(ln["speaker"], ln["kind"], ln["text"]) for ln in v.get("lines") or []],
    }


def _choice_essence(c: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": c.get("id"),
        "text": c.get("text"),
        "requires": c.get("requires"),
        "effects": c.get("effects") or [],
        "once": bool(c.get("once")),
        "next": c.get("next"),
    }


def _fail(pointer: str, message: str) -> Invalid:
    return Invalid(f"{pointer}: {message}", "not_writable", pointer)


def _join(lines: list[dict[str, Any]], quoted: bool, pointer: str, voice: str) -> str:
    """The text a list of lines stands for: speech in quotes when the block quotes or has narration."""
    quote = quoted or any(ln["kind"] == "narration" for ln in lines)
    parts = []
    for i, ln in enumerate(lines):
        where = f"{pointer}/{i}"
        narration = ln["kind"] == "narration"
        if ln["speaker"] != (NARRATOR if narration else voice):
            raise _fail(
                f"{where}/speaker",
                f"the topic-tree format holds only {voice} and narration in a text",
            )
        if not narration and quote and '"' in ln["text"]:
            raise _fail(f"{where}/text", "a quotation mark cannot be written inside quoted speech")
        parts.append(f'"{ln["text"]}"' if quote and not narration else ln["text"])
    return " ".join(parts)


def merge(source: DialogueSource, conversation_id: str, data: dict[str, Any]) -> tuple[Path, str]:
    """The conversation file's new text with `data` (a record of the dialogue kind) applied, and the file it is for.

    Raises Invalid, with the pointer of the value at fault, for what the format cannot hold."""
    path = conversation_file(source, conversation_id)
    raw = _read(path)
    entry = _speakers(source).get(conversation_id)
    voice = str(entry["id"]) if entry else conversation_id
    old = raw.get("greeting"), raw.get("topics") or {}, raw.get("nodes") or {}
    blocks = data.get("blocks") or []
    ids = [b["id"] for b in blocks]
    if len(set(ids)) != len(ids):
        raise _fail("/data/blocks", "two blocks have the same id")
    topics: dict[str, Any] = {}
    nodes: dict[str, Any] = {}
    greeting: Any = None
    for i, block in enumerate(blocks):
        at = f"/data/blocks/{i}"
        kind, _, name = str(block["id"]).partition(":")
        if (block["kind"] == "greeting") != (block["id"] == "greeting") or (
            block["kind"] != "greeting" and kind != block["kind"]
        ):
            raise _fail(
                f"{at}/id",
                f"a {block['kind']} block's id is '{block['kind']}:<name>' ('greeting' for the greeting)",
            )
        if block["kind"] != "greeting" and not name:
            raise _fail(f"{at}/id", "the block has no name")
        before = old[0] if kind == "greeting" else old[1 if kind == "topic" else 2].get(name)
        new = _merge_block(before, block, at, voice, set(ids))
        if kind == "greeting":
            greeting = new
        elif kind == "topic":
            topics[name] = new
        else:
            nodes[name] = new
    out = dict(raw)
    if greeting is not None or "greeting" in raw:
        out["greeting"] = greeting if greeting is not None else {}
    out["topics"] = topics
    if nodes or "nodes" in raw:
        out["nodes"] = nodes
    return path, json.dumps(out, indent=2, ensure_ascii=False) + "\n"


def _merge_block(
    before: Any, block: dict[str, Any], at: str, voice: str, known: set[str]
) -> dict[str, Any]:
    scratch: dict[str, dict[str, Any]] = {}
    was = (
        _block(before, block["id"], block["kind"], block["label"], voice, scratch)
        if before is not None
        else None
    )
    if was is not None:
        for choice in was["choices"]:
            choice["next"] = _node(choice["next"])
    if was is not None and _essence(was) == _essence(block):
        return before  # type: ignore[no-any-return]  # untouched: the game's own words, whatever they are
    problem = _unwritable(block, at, known, voice)
    if problem:
        raise problem
    new: dict[str, Any] = copy.deepcopy(before) if isinstance(before, dict) else {}
    if block.get("requires") is not None:
        new["requires"] = block["requires"]
    else:
        new.pop("requires", None)
    stage = [e for e in block.get("effects") or [] if e.get("do") == "set stage"]
    if stage:
        new["quest"] = {"id": stage[0].get("quest"), "stage": stage[0].get("stage")}
    else:
        new.pop("quest", None)
    if (
        was is None
        or _essence(was)["lines"] != _essence(block)["lines"]
        or was["quoted"] != block.get("quoted")
    ):
        new["text"] = _join(block["lines"], bool(block.get("quoted")), f"{at}/lines", voice)
    new.pop("variants", None)
    if block.get("variants"):
        old_variants = (before or {}).get("variants") or [] if isinstance(before, dict) else []
        made = []
        for j, variant in enumerate(block["variants"]):
            kept = next(
                (
                    o
                    for o in old_variants
                    if _variant_essence(
                        {
                            "requires": o.get("requires"),
                            "quoted": _quoted(o.get("text")),
                            "lines": _lines(o.get("text"), voice, scratch),
                        }
                    )
                    == _variant_essence(variant)
                ),
                None,
            )
            made.append(
                kept
                if kept is not None
                else {
                    **(
                        {"requires": variant["requires"]}
                        if variant.get("requires") is not None
                        else {}
                    ),
                    "text": _join(
                        variant["lines"],
                        bool(variant.get("quoted")),
                        f"{at}/variants/{j}/lines",
                        voice,
                    ),
                }
            )
        new["variants"] = made
    new.pop("choices", None)
    if block["choices"]:
        old_choices = (
            [c for c in (before or {}).get("choices") or [] if isinstance(c, dict)]
            if isinstance(before, dict)
            else []
        )
        made_choices = []
        for choice in block["choices"]:
            kept = next(
                (
                    o
                    for o in old_choices
                    if _choice_essence({**_choice_of(o), "next": _node(o.get("next"))})
                    == _choice_essence(choice)
                ),
                None,
            )
            made_choices.append(kept if kept is not None else _new_choice(choice))
        new["choices"] = made_choices
    return new


def _node(next_id: Any) -> Any:
    return None if next_id is None else f"node:{next_id}"


def _choice_of(raw: dict[str, Any]) -> dict[str, Any]:
    return {k: raw.get(k) for k in ("id", "text", "requires", "effects", "once")}


def _new_choice(choice: dict[str, Any]) -> dict[str, Any]:
    made: dict[str, Any] = {}
    if choice.get("id"):
        made["id"] = choice["id"]
    if choice.get("once"):
        made["once"] = True
    made["text"] = choice["text"]
    if choice.get("requires") is not None:
        made["requires"] = choice["requires"]
    if choice.get("effects"):
        made["effects"] = choice["effects"]
    made["next"] = None if choice["next"] is None else str(choice["next"]).partition(":")[2]
    return made


def _unwritable(block: dict[str, Any], at: str, known: set[str], voice: str) -> Invalid | None:
    """Why the topic-tree format cannot hold this block, or None."""
    for i, effect in enumerate(block.get("effects") or []):
        if effect.get("do") != "set stage":
            return _fail(
                f"{at}/effects/{i}",
                "the topic-tree format has no effects on a block except a quest stage",
            )
    for i, choice in enumerate(block["choices"]):
        if choice["speaker"] != PLAYER:
            return _fail(f"{at}/choices/{i}/speaker", "a choice is the player's")
        target = choice["next"]
        if target is not None and not (str(target).startswith("node:") and target in known):
            return _fail(
                f"{at}/choices/{i}/next",
                "a choice leads to a response part of this conversation, or ends it",
            )
    for i, line in enumerate(block["lines"]):
        if line["speaker"] not in (voice, NARRATOR):
            return _fail(
                f"{at}/lines/{i}/speaker",
                f"the topic-tree format holds only {voice} and narration in a text",
            )
    return None
