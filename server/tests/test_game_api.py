"""The game folder routes (/api/v1/projects/<slug>/game): sources from the UI, drift of the copies, re-import."""

# ruff: noqa: F811  (the api and project fixtures are imported, then named as arguments)
import json
from pathlib import Path
from typing import Any

from test_api_v1 import Api, api, project  # noqa: F401  (fixtures)
from test_dialogue_api import shop

SOURCE = {
    "id": "shop",
    "name": "Shop",
    "adapter": "topic-tree",
    "speakers": "data/residents.json",
    "dialogue": "data/dialogue",
    "portraits": "portraits",
}


def mara(api: Api) -> Path:
    return api.root / "game" / "data" / "dialogue" / "mara.json"


def test_a_source_is_added_from_the_ui_and_checked_like_the_project_file(
    api: Api,
    project: str,
) -> None:
    game = f"{project}/game"
    assert api.ok("GET", game)["sources"] == []
    shop(api, project)  # lays the game folder down; then take the source away again
    api.ok("PUT", game, {"dialogue_sources": []})
    root = str(api.root / "game")
    saved = api.ok("PUT", game, {"dialogue_sources": [{**SOURCE, "root": root}]})
    (source,) = saved["sources"]
    assert (source["id"], source["root"], source["writable"], source["copies"]) == (
        "shop",
        root,
        False,
        {"total": 0, "behind": 0},
    )
    assert source["newest_change"] and source["commit"] is None
    on_disk = json.loads((api.root / "sample" / "studio.project.json").read_text())
    assert on_disk["dialogue_sources"][0]["id"] == "shop" and on_disk["slug"] == "sample"
    assert [s["id"] for s in api.ok("GET", f"{project}/dialogue")["sources"]] == ["shop"]
    bad = {**SOURCE, "root": str(api.root / "nowhere")}
    reply = api.fails("PUT", game, {"dialogue_sources": [bad]}, 422, "bad_project_file")
    assert "dialogue_sources[0].root" in reply["message"]
    assert "studio-write" not in reply["message"]
    assert api.ok("GET", game)["sources"][0]["id"] == "shop"  # the failed write changed nothing
    api.fails("PUT", game, {"dialogue_sources": "x"}, 422, "bad_project_file")


def test_copies_that_drift_from_the_game_are_counted_and_re_imported(
    api: Api, project: str
) -> None:
    base = shop(api, project)
    game = f"{project}/game"
    made = api.call("POST", f"{base}/shop/conversations/mara/record", {})[1]
    (source,) = api.ok("GET", game)["sources"]
    assert source["copies"] == {"total": 1, "behind": 0}
    preview = api.ok("POST", f"{game}/reimport", {"source": "shop"})
    assert preview["applied"] is False and preview["changes"][0]["state"] == "same"

    text = mara(api).read_text(encoding="utf-8")
    assert "Closed on Sundays" not in text
    raw = json.loads(text)
    raw["greeting"]["text"] = '"Back again?" Mara says.'
    mara(api).write_text(json.dumps(raw), encoding="utf-8")

    (source,) = api.ok("GET", game)["sources"]
    assert source["copies"] == {"total": 1, "behind": 1}
    (change,) = api.ok("POST", f"{game}/reimport", {"source": "shop"})["changes"]
    assert (change["state"], change["edited"], change["blocks"]["changed"]) == (
        "changed",
        False,
        ["greeting"],
    )
    api.fails("POST", f"{game}/reimport", {"source": "shop", "records": ["nope"]}, 422, "invalid")
    done = api.ok("POST", f"{game}/reimport", {"source": "shop", "records": [made["id"]]})
    assert done["applied"] and done["changes"][0]["state"] == "same"
    now = api.ok("GET", f"{project}/entities/{made['id']}")
    assert now["revision"] == 2
    assert "Back again?" in json.dumps(now["data"])
    history: Any = api.ok("GET", f"{project}/entities/{made['id']}/revisions")
    assert len(history["revisions"]) == 2


def test_a_copy_a_person_edited_is_flagged_and_a_removed_file_is_reported(
    api: Api,
    project: str,
) -> None:
    base = shop(api, project)
    game = f"{project}/game"
    made = api.call("POST", f"{base}/shop/conversations/mara/record", {})[1]
    data = made["data"]
    data["blocks"][1]["lines"][0]["text"] = "Edited in the Studio."
    api.ok("PUT", f"{project}/entities/{made['id']}", {"revision": 1, "data": data})
    (change,) = api.ok("POST", f"{game}/reimport", {"source": "shop"})["changes"]
    assert (change["state"], change["edited"]) == ("changed", True)
    mara(api).unlink()
    (change,) = api.ok("POST", f"{game}/reimport", {"source": "shop"})["changes"]
    assert change["state"] == "removed"
    api.fails("POST", f"{game}/reimport", {"source": "other"}, 404, "dialogue_source_not_found")
    api.fails("DELETE", game, None, 405, "method_not_allowed")
