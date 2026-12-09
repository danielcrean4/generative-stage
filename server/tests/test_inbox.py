"""The Inbox: finished runs from the Studio and from a results feed, their pictures, and the records waiting for a choice."""

# ruff: noqa: F811  (the api and project fixtures are imported, then named as arguments)
import json
from dataclasses import replace
from pathlib import Path

import pytest
from studio_test_support import default_config
from test_api_v1 import Api, api, entity, project  # noqa: F401  (fixtures)

from authoring import inbox
from core.errors import NotFound

PNG = b"\x89PNG\r\n\x1a\n"


def feed(tmp_path: Path, rows: list[object]) -> Path:
    file = tmp_path / "feed" / "results.jsonl"
    file.parent.mkdir()
    file.write_text("\n".join(r if isinstance(r, str) else json.dumps(r) for r in rows) + "\n")
    return file.parent


def config(tmp_path: Path, folder: Path | None):  # type: ignore[no-untyped-def]
    return replace(default_config(), runs_root=tmp_path / "runs", results_feed=folder)


def test_the_feed_lists_finished_jobs_newest_first_with_a_picture_and_a_verdict(
    tmp_path: Path,
) -> None:
    sheet = tmp_path / "sheet.png"
    sheet.write_bytes(PNG)
    secret = tmp_path / "secret.txt"
    secret.write_text("no")
    folder = feed(
        tmp_path,
        [
            {
                "id": "orin",
                "kind": "headshot",
                "status": "accepted",
                "outputs": [str(secret)],
                "sheet": str(sheet),
                "record": "/r/provenance.json",
                "seconds": 36.4,
                "error": None,
                "ts": "2026-12-08T09:07:45-0500",
            },
            "not json",
            {
                "id": "lyra",
                "kind": "mesh",
                "status": "rejected",
                "outputs": [],
                "sheet": None,
                "seconds": 5,
                "error": None,
                "ts": "2026-12-08T10:00:00-0500",
            },
            {
                "id": "boom",
                "kind": "mesh",
                "status": "error",
                "outputs": [],
                "seconds": 1,
                "error": "no GPU",
                "ts": "2026-12-08T11:00:00-0500",
            },
        ],
    )
    got = inbox.inbox(config(tmp_path, folder))
    assert got["feed"] == {"configured": True, "readable": True}
    assert [(i["title"], i["verdict"]) for i in got["items"]] == [
        ("boom", "fail"),
        ("lyra", "fail"),
        ("orin", "pass"),
    ]
    boom, lyra, orin = got["items"]
    assert (
        boom["message"] == "no GPU"
        and lyra["thumb"] is None
        and boom["when"].startswith("2026-12-08T16:00")
    )
    assert (orin["seconds"], orin["record"], orin["thumb"]) == (
        36.4,
        "/r/provenance.json",
        "/api/v1/inbox/files/0",
    )
    assert inbox.picture(config(tmp_path, folder), "0").data == PNG
    for wanted in ("1", "2", "x", "9"):  # not a line, no picture, not a number, no such line
        with pytest.raises(NotFound):
            inbox.picture(config(tmp_path, folder), wanted)


def test_only_a_picture_the_feed_names_is_served(tmp_path: Path) -> None:
    text = tmp_path / "notes.txt"
    text.write_text("private")
    folder = feed(
        tmp_path,
        [
            {
                "id": "a",
                "kind": "k",
                "status": "accepted",
                "outputs": [str(text)],
                "ts": "2026-12-08T09:00:00Z",
            }
        ],
    )
    with pytest.raises(NotFound):
        inbox.picture(config(tmp_path, folder), "0")


def test_the_studios_own_runs_are_rows_too_and_no_feed_is_fine(tmp_path: Path) -> None:
    attempt = tmp_path / "runs" / "run-1" / "attempts" / "a1"
    attempt.mkdir(parents=True)
    (attempt / "attempt.json").write_text(
        json.dumps(
            {
                "status": "review",
                "started_utc": "2026-12-08T01:00:00+00:00",
                "finished_utc": "2026-12-08T01:01:30+00:00",
            }
        )
    )
    got = inbox.inbox(config(tmp_path, None))
    assert got["feed"] == {"configured": False, "readable": False}
    (row,) = got["items"]
    assert (row["id"], row["verdict"], row["seconds"], row["run"]) == (
        "studio:run-1",
        "review",
        90.0,
        "run-1",
    )
    assert row["thumb"] == "/api/v1/inbox/runs/run-1/picture"
    with pytest.raises(NotFound):  # the run has no picture yet, so the list shows initials
        inbox.run_picture(config(tmp_path, None), "run-1")
    (attempt / "mesh").mkdir()
    (attempt / "mesh" / "look.png").write_bytes(PNG)
    assert inbox.run_picture(config(tmp_path, None), "run-1").data == PNG


def test_the_routes_answer_and_the_waiting_list_matches_statistics(api: Api, project: str) -> None:
    assert api.ok("GET", "/api/v1/inbox")["feed"]["configured"] is False
    api.fails("GET", "/api/v1/inbox/files/0", None, 404, "picture_not_found")
    api.fails("POST", "/api/v1/inbox", {}, 405, "method_not_allowed")
    entity(api, project, "prop", "Lamp")
    entity(api, project, "prop", "Crate")
    waiting = api.ok("GET", f"{project}/waiting")["entities"]
    assert sorted(e["title"] for e in waiting) == ["Crate", "Lamp"]
    assets = api.ok("GET", f"{project}/statistics")["assets"]
    assert assets["entities"] - assets["entities_with_choice"] == len(waiting)
