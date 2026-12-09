"""The dialogue routes (/api/v1/projects/<slug>/dialogue) through HTTP, on the invented shop fixture."""

import json
import shutil
from pathlib import Path
from typing import Any

from test_api_v1 import Api, api, project  # noqa: F401  (fixtures)

FIXTURE = Path(__file__).resolve().parents[2] / "core" / "tests" / "fixtures" / "dialogue_world"
PNG = b"\x89PNG\r\n\x1a\n"


def shop(api: Api, project: str, writable: bool = False) -> str:
    """Point the project at a copy of the fixture, then open it again so the file is read."""
    root = api.root / "game"
    shutil.copytree(FIXTURE, root)
    file = api.root / "sample" / "studio.project.json"
    data = json.loads(file.read_text(encoding="utf-8"))
    data["dialogue_sources"] = [
        {
            "id": "shop",
            "name": "Shop",
            "adapter": "topic-tree",
            "root": str(root),
            "speakers": "data/residents.json",
            "dialogue": "data/dialogue",
            "portraits": "portraits",
            "writable": writable,
        }
    ]
    file.write_text(json.dumps(data), encoding="utf-8")
    api.ok("DELETE", project)
    api.ok("POST", "/api/v1/projects", {"project_file": str(file)}, 201)
    return f"{project}/dialogue"


def test_a_project_with_no_sources_lists_none(api: Api, project: str) -> None:
    assert api.ok("GET", f"{project}/dialogue") == {"sources": []}
    api.fails(
        "GET", f"{project}/dialogue/shop/conversations/mara", None, 404, "dialogue_source_not_found"
    )


def test_the_sources_list_their_conversations(api: Api, project: str) -> None:
    base = shop(api, project)
    (source,) = api.ok("GET", base)["sources"]
    assert (source["id"], source["adapter"]) == ("shop", "topic-tree")
    assert [c["id"] for c in source["conversations"]] == ["mara", "notice_board", "sign"]
    by_id = {c["id"]: c for c in source["conversations"]}
    assert (
        by_id["mara"]["portrait"] == f"{base}/shop/portraits/nora_finch"
    )  # the list shows her face
    assert by_id["sign"]["portrait"] is None  # no speaker, so initials


def test_a_conversation_comes_with_words_for_its_conditions_and_effects(
    api: Api, project: str
) -> None:
    base = shop(api, project)
    talk = api.ok("GET", f"{base}/shop/conversations/mara")
    assert talk["title"] == "Nora Finch"
    mara = next(s for s in talk["speakers"] if s["id"] == "nora_finch")
    assert mara["portrait"] == f"{base}/shop/portraits/nora_finch"
    blocks = {b["id"]: b for b in talk["blocks"]}
    ledger = blocks["topic:ledger"]["choices"][0]
    assert (
        ledger["when"] == "shop(mara).trust is at least 2" and ledger["next"] == "node:show_ledger"
    )
    assert blocks["topic:weather"]["variants"][0]["when"] == "shop(mara).raining is true"
    assert blocks["topic:errand"]["choices"][0]["effect_words"] == ["start_errand errand parcel"]
    assert blocks["node:show_ledger"]["effect_words"] == ["set stage quest parcel, stage 20"]
    sign = api.ok("GET", f"{base}/shop/conversations/sign")
    assert [s["portrait"] for s in sign["speakers"]] == [
        None
    ]  # a speaker with no headshot has none


def test_a_portrait_is_the_headshot_and_a_missing_one_is_a_404(api: Api, project: str) -> None:
    base = shop(api, project)
    from http.client import HTTPConnection

    client = HTTPConnection("127.0.0.1", api.port, timeout=10)
    client.request("GET", f"{base}/shop/portraits/nora_finch")
    reply = client.getresponse()
    assert reply.status == 200 and reply.getheader("Content-Type") == "image/png"
    assert reply.read().startswith(PNG)
    client.close()
    api.fails("GET", f"{base}/shop/portraits/no_face", None, 404, "portrait_not_found")
    api.fails("GET", f"{base}/shop/portraits/..", None, 404, "portrait_not_found")
    api.fails("GET", f"{base}/shop/conversations/nope", None, 404, "conversation_not_found")


def test_the_dialogue_routes_only_read(api: Api, project: str) -> None:
    base = shop(api, project)
    api.fails("PUT", f"{base}/shop/conversations/mara", {}, 405, "method_not_allowed")
    api.fails("GET", f"{base}/shop/other", None, 404, "route_not_found")


def record(api: Api, base: str) -> dict[str, Any]:
    made: dict[str, Any] = api.ok("POST", f"{base}/shop/conversations/mara/record", {}, 201)
    return made


def test_a_conversation_is_imported_once_as_a_record_with_revisions(api: Api, project: str) -> None:
    base = shop(api, project)
    made = record(api, base)
    assert (made["kind"], made["revision"], made["data"]["name"]) == (
        "conversation",
        1,
        "Nora Finch",
    )
    assert [s["id"] for s in made["data"]["speakers"]] == ["nora_finch", "narrator", "player"]
    again = api.ok("POST", f"{base}/shop/conversations/mara/record", {})
    assert again["id"] == made["id"]
    (source,) = api.ok("GET", base)["sources"]
    assert {c["id"]: c["record"] for c in source["conversations"]}["mara"] == made["id"]
    assert {c["id"]: c["record"] for c in source["conversations"]}["sign"] is None
    api.fails("POST", f"{base}/shop/conversations/nope/record", {}, 404, "conversation_not_found")
    api.fails("POST", f"{base}/shop/conversations/mara", {}, 405, "method_not_allowed")


def test_an_edit_is_a_revision_and_a_bad_edit_names_its_field(api: Api, project: str) -> None:
    base = shop(api, project)
    made = record(api, base)
    data = made["data"]
    data["blocks"][1]["lines"][0]["text"] = "Written down once."
    saved = api.ok("PUT", f"{project}/entities/{made['id']}", {"revision": 1, "data": data})
    assert saved["revision"] == 2
    data["blocks"][1]["lines"][0]["text"] = 7
    api.fails(
        "PUT",
        f"{project}/entities/{made['id']}",
        {"revision": 2, "data": data},
        422,
        "invalid_entity",
        "/data/blocks/1/lines/0/text",
    )
    view = api.ok("GET", f"{base}/records/{made['id']}")
    assert (
        view["record"]["revision"] == 2
        and view["blocks"][1]["lines"][0]["text"] == "Written down once."
    )
    assert view["blocks"][1]["choices"][0]["when"] == "shop(mara).trust is at least 2"
    assert view["speakers"][0]["portrait"] == f"{base}/shop/portraits/nora_finch"
    api.fails("GET", f"{base}/records/{made['id']}/nope", None, 404, "route_not_found")
    other = api.ok("POST", f"{project}/entities", {"kind": "prop", "data": {"name": "Key"}}, 201)
    api.fails("GET", f"{base}/records/{other['id']}", None, 404, "not_a_dialogue_record")


def test_a_game_kind_named_dialogue_does_not_get_in_the_way(api: Api, project: str) -> None:
    """The game's own `dialogue` kind (a file with a required `key`) stays; copies are `conversation` records."""
    base = shop(api, project)
    folder = api.root / "sample" / "kinds"
    (folder / "game_dialogue.schema.json").write_text(
        json.dumps(
            {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "type": "object",
                "required": ["key"],
                "properties": {"key": {"type": "string"}},
            }
        ),
        encoding="utf-8",
    )
    listed = json.loads((folder / "kinds.json").read_text(encoding="utf-8"))
    listed["kinds"].append(
        {
            "id": "dialogue",
            "label": "Dialogue file",
            "plural_label": "Dialogue files",
            "schema": "game_dialogue.schema.json",
            "title_field": "key",
            "icon": "forum",
            "family": "script",
            "form": "branching",
        }
    )
    (folder / "kinds.json").write_text(json.dumps(listed), encoding="utf-8")
    api.ok("DELETE", project)
    api.ok(
        "POST",
        "/api/v1/projects",
        {"project_file": str(api.root / "sample" / "studio.project.json")},
        201,
    )
    made = api.call("POST", f"{base}/shop/conversations/mara/record", {})[1]
    assert made["kind"] == "conversation"
    kinds = {k["id"]: k for k in api.ok("GET", f"{project}/kinds")["kinds"]}
    assert kinds["dialogue"]["plural_label"] == "Dialogue files"
    assert "conversation" in kinds


def edited(api: Api, project: str, base: str) -> dict[str, Any]:
    made = api.call("POST", f"{base}/shop/conversations/mara/record", {})[1]
    data = made["data"]
    data["blocks"][1]["lines"][0]["text"] = "Written down once."
    saved: dict[str, Any] = api.ok(
        "PUT", f"{project}/entities/{made['id']}", {"revision": 1, "data": data}
    )
    return saved


def test_the_diff_shows_what_would_change_and_writes_nothing(api: Api, project: str) -> None:
    base = shop(api, project)
    game = api.root / "game" / "data" / "dialogue" / "mara.json"
    before = game.read_bytes()
    plain = record(api, base)
    unchanged = api.ok("GET", f"{base}/records/{plain['id']}/game-diff")
    assert (unchanged["changed"], unchanged["diff"], unchanged["file"]) == (
        False,
        "",
        "data/dialogue/mara.json",
    )
    saved = edited(api, project, base)
    diff = api.ok("GET", f"{base}/records/{saved['id']}/game-diff")
    assert diff["changed"] and diff["revision"] == 2 and diff["writable"] is False
    assert '-      "text": "\\"Every sale is written down twice.\\""' in diff["diff"]
    assert '+      "text": "\\"Written down once.\\""' in diff["diff"]
    assert game.read_bytes() == before


def test_a_read_only_source_is_never_written(api: Api, project: str) -> None:
    base = shop(api, project)
    saved = edited(api, project, base)
    diff = api.ok("GET", f"{base}/records/{saved['id']}/game-diff")
    game = api.root / "game" / "data" / "dialogue" / "mara.json"
    before = game.read_bytes()
    api.fails(
        "POST",
        f"{base}/records/{saved['id']}/write-to-game",
        {"revision": 2, "sha256": diff["sha256"]},
        409,
        "source_read_only",
    )
    assert game.read_bytes() == before


def test_writing_to_the_game_needs_the_revision_and_file_the_diff_showed(
    api: Api, project: str
) -> None:
    base = shop(api, project, writable=True)
    saved = edited(api, project, base)
    game = api.root / "game" / "data" / "dialogue" / "mara.json"
    before = game.read_bytes()
    diff = api.ok("GET", f"{base}/records/{saved['id']}/game-diff")
    write = f"{base}/records/{saved['id']}/write-to-game"
    api.fails("POST", write, {"revision": 1, "sha256": diff["sha256"]}, 409, "stale_record")
    api.fails("POST", write, {"revision": 2, "sha256": "0" * 64}, 409, "game_file_changed")
    api.fails("POST", write, {}, 409, "stale_record")
    assert game.read_bytes() == before
    done = api.ok("POST", write, {"revision": 2, "sha256": diff["sha256"]})
    assert done["written"] is True and done["file"] == "data/dialogue/mara.json"
    assert (
        json.loads(game.read_text(encoding="utf-8"))["topics"]["ledger"]["text"]
        == '"Written down once."'
    )
    assert not list(game.parent.glob(".*studio-write"))
    after = api.ok("GET", f"{base}/records/{saved['id']}/game-diff")
    assert after["changed"] is False and after["sha256"] == done["sha256"]
    again = api.ok("POST", write, {"revision": 2, "sha256": after["sha256"]})
    assert again["written"] is False


def test_what_the_game_format_cannot_hold_is_refused_before_anything_is_written(
    api: Api, project: str
) -> None:
    base = shop(api, project, writable=True)
    made = record(api, base)
    data = made["data"]
    data["blocks"][1]["lines"][0]["speaker"] = "player"
    saved = api.ok(
        "PUT", f"{project}/entities/{made['id']}", {"revision": 1, "data": data}
    )  # a record may hold it
    api.fails(
        "GET",
        f"{base}/records/{saved['id']}/game-diff",
        None,
        422,
        "not_writable",
        "/data/blocks/1/lines/0/speaker",
    )
    api.fails(
        "POST",
        f"{base}/records/{saved['id']}/write-to-game",
        {"revision": 2, "sha256": "x"},
        422,
        "not_writable",
    )
