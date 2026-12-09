"""The dialogue readers and the project file's `dialogue_sources`, on the invented shop fixture."""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from core.dialogue import topic_tree
from core.dialogue.source import DialogueSource
from core.errors import Invalid, NotFound
from core.project_file import ProjectFileError, load_project_file

FIXTURE = Path(__file__).parent / "fixtures" / "dialogue_world"


@pytest.fixture
def source(tmp_path: Path) -> DialogueSource:
    root = tmp_path / "game"
    shutil.copytree(FIXTURE, root)
    return DialogueSource(
        "shop",
        "Shop",
        "topic-tree",
        root,
        root / "data/residents.json",
        root / "data/dialogue",
        root / "portraits",
    )


def test_every_file_is_a_conversation_and_a_listed_speaker_names_it(source: DialogueSource) -> None:
    found = {c["id"]: c for c in topic_tree.conversations(source)}
    assert sorted(found) == ["mara", "notice_board", "sign"]
    assert found["mara"] == {"id": "mara", "title": "Nora Finch", "speaker": "nora_finch"}
    assert found["notice_board"] == {"id": "notice_board", "title": "Notice Board", "speaker": None}


def test_quotes_are_speech_and_what_stands_outside_them_is_narration(
    source: DialogueSource,
) -> None:
    talk = topic_tree.conversation(source, "mara")
    greeting = talk["blocks"][0]
    assert [(line["kind"], line["text"]) for line in greeting["lines"]] == [
        ("narration", "Mara looks up from the ledger."),
        ("say", "Closing soon. What do you need?"),
        ("narration", "She waits."),
    ]
    assert {s["id"]: s["role"] for s in talk["speakers"]} == {
        "nora_finch": "npc",
        "narrator": "narrator",
        "player": "player",
    }


def test_choices_variants_and_nodes_keep_their_conditions_effects_and_targets(
    source: DialogueSource,
) -> None:
    talk = topic_tree.conversation(source, "mara")
    blocks = {b["id"]: b for b in talk["blocks"]}
    assert list(blocks) == [
        "greeting",
        "topic:ledger",
        "topic:weather",
        "topic:errand",
        "node:show_ledger",
        "node:parcel_given",
    ]
    ledger = blocks["topic:ledger"]["choices"]
    assert [c["next"] for c in ledger] == ["node:show_ledger", None]
    assert ledger[0]["requires"] == {"fact": "shop(mara).trust", "gte": 2}
    assert blocks["topic:weather"]["variants"][0]["lines"][0]["text"] == "It is raining already."
    errand = blocks["topic:errand"]["choices"]
    assert (errand[0]["id"], errand[0]["once"], errand[0]["effects"]) == (
        "take_parcel",
        True,
        [{"do": "start_errand", "errand": "parcel"}],
    )
    assert errand[1]["next"] == "node:nowhere" and errand[1]["missing"] is True
    assert blocks["node:show_ledger"]["effects"] == [
        {"do": "set stage", "quest": "parcel", "stage": 20}
    ]


def test_a_portrait_is_the_speakers_headshot_or_nothing(source: DialogueSource) -> None:
    assert topic_tree.portrait(source, "nora_finch") == source.root / "portraits/nora_finch.png"
    assert topic_tree.portrait(source, "no_face") is None
    assert topic_tree.portrait(source, "../data/residents") is None
    assert (
        topic_tree.portrait(
            DialogueSource(
                "s", "S", "topic-tree", source.root, source.speakers, source.dialogue, None
            ),
            "nora_finch",
        )
        is None
    )


def test_an_unknown_or_unreadable_conversation_is_named(source: DialogueSource) -> None:
    with pytest.raises(NotFound) as unknown:
        topic_tree.conversation(source, "../residents")
    assert unknown.value.code == "conversation_not_found"
    (source.dialogue / "broken.json").write_text("{", encoding="utf-8")
    with pytest.raises(Invalid) as broken:
        topic_tree.conversation(source, "broken")
    assert broken.value.code == "bad_dialogue_file"


def _project(tmp_path: Path, sources: object) -> Path:
    file = tmp_path / "studio.project.json"
    file.write_text(
        json.dumps({"slug": "p", "name": "P", "dialogue_sources": sources}), encoding="utf-8"
    )
    return file


def test_the_project_file_validates_each_dialogue_source(
    tmp_path: Path, source: DialogueSource
) -> None:
    good = {
        "id": "shop",
        "name": "Shop",
        "adapter": "topic-tree",
        "root": str(source.root),
        "speakers": "data/residents.json",
        "dialogue": "data/dialogue",
        "portraits": "portraits",
    }
    loaded = load_project_file(_project(tmp_path, [good])).dialogue_sources
    assert (
        loaded[0].dialogue == source.dialogue.resolve()
        and loaded[0].portraits == source.root.resolve() / "portraits"
    )
    bad = [
        ({**good, "adapter": "nope"}, "dialogue_sources[0].adapter"),
        ({**good, "root": "relative"}, "dialogue_sources[0].root"),
        ({**good, "dialogue": "../x"}, "dialogue_sources[0].dialogue"),
        ({**good, "speakers": "missing.json"}, "dialogue_sources[0].speakers"),
        ({**good, "extra": 1}, "dialogue_sources[0].extra"),
    ]
    for entry, key in bad:
        with pytest.raises(ProjectFileError, match=key.replace("[", r"\[").replace("]", r"\]")):
            load_project_file(_project(tmp_path, [entry]))
    with pytest.raises(ProjectFileError, match="same id"):
        load_project_file(_project(tmp_path, [good, good]))


def _record(source: DialogueSource) -> dict[str, Any]:
    return {"blocks": topic_tree.conversation(source, "mara")["blocks"]}


def _written(source: DialogueSource, data: dict[str, Any]) -> dict[str, Any]:
    path, text = topic_tree.merge(source, "mara", data)
    assert path == source.dialogue / "mara.json"
    result: dict[str, Any] = json.loads(text)
    return result


def test_a_record_nobody_edited_writes_back_the_file_byte_for_byte(source: DialogueSource) -> None:
    for entry in topic_tree.conversations(source):
        data = {"blocks": topic_tree.conversation(source, entry["id"])["blocks"]}
        path, text = topic_tree.merge(source, entry["id"], data)
        assert text == path.read_text(encoding="utf-8")


def test_an_edited_line_changes_only_its_own_text(source: DialogueSource) -> None:
    data = _record(source)
    data["blocks"][1]["lines"][0]["text"] = "Every sale is written down three times."
    written = _written(source, data)
    original = json.loads((source.dialogue / "mara.json").read_text(encoding="utf-8"))
    assert written["topics"]["ledger"]["text"] == '"Every sale is written down three times."'
    written["topics"]["ledger"]["text"] = original["topics"]["ledger"]["text"]
    assert written == original


def test_added_and_moved_things_are_written_in_the_games_format(source: DialogueSource) -> None:
    data = _record(source)
    greeting, ledger = data["blocks"][0], data["blocks"][1]
    greeting["lines"].append({"speaker": "nora_finch", "kind": "say", "text": "Well?"})
    ledger["choices"].reverse()
    ledger["choices"].append(
        {"id": None, "text": "Why twice?", "speaker": "player", "next": "node:parcel_given"}
    )
    written = _written(source, data)
    assert written["greeting"]["text"].endswith('She waits. "Well?"')
    assert [c["text"] for c in written["topics"]["ledger"]["choices"]] == [
        "Never mind.",
        "Can I see it?",
        "Why twice?",
    ]
    assert written["topics"]["ledger"]["choices"][2] == {
        "text": "Why twice?",
        "next": "parcel_given",
    }
    assert written["topics"]["ledger"]["choices"][1]["requires"] == {
        "fact": "shop(mara).trust",
        "gte": 2,
    }


def test_a_removed_block_is_removed_and_a_new_topic_is_added(source: DialogueSource) -> None:
    data = _record(source)
    data["blocks"] = [b for b in data["blocks"] if b["id"] != "topic:weather"]
    data["blocks"].append(
        {
            "id": "topic:rent",
            "label": "rent",
            "kind": "topic",
            "quoted": True,
            "lines": [{"speaker": "nora_finch", "kind": "say", "text": "Due on the first."}],
            "choices": [],
        }
    )
    written = _written(source, data)
    assert list(written["topics"]) == ["ledger", "errand", "rent"]
    assert written["topics"]["rent"] == {"text": '"Due on the first."'}


def test_what_the_format_cannot_hold_is_refused_with_the_pointer(source: DialogueSource) -> None:
    def refused(change: Any, pointer: str) -> None:
        data = _record(source)
        change(data)
        with pytest.raises(Invalid) as caught:
            topic_tree.merge(source, "mara", data)
        assert caught.value.field == pointer and caught.value.code == "not_writable"

    refused(
        lambda d: d["blocks"][1]["lines"][0].update(speaker="player"),
        "/data/blocks/1/lines/0/speaker",
    )
    refused(
        lambda d: d["blocks"][1]["choices"][0].update(next="node:nowhere"),
        "/data/blocks/1/choices/0/next",
    )
    refused(
        lambda d: d["blocks"][1]["choices"][0].update(next="topic:weather"),
        "/data/blocks/1/choices/0/next",
    )
    refused(
        lambda d: d["blocks"][1]["effects"].append({"do": "start_errand"}),
        "/data/blocks/1/effects/0",
    )
    refused(
        lambda d: d["blocks"][1]["lines"][0].update(text='say "no"'), "/data/blocks/1/lines/0/text"
    )
    refused(lambda d: d["blocks"].append(dict(d["blocks"][1])), "/data/blocks")
    refused(lambda d: d["blocks"][1].update(id="node:ledger"), "/data/blocks/1/id")
