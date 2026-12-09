"""The approval mark (#55): the Studio writes the mark the host game's installer reads, and its own check agrees."""

# ruff: noqa: F811  (the project fixture is imported, then named as an argument)
import json
import os
import subprocess
import sys
import threading
from collections.abc import Iterator
from dataclasses import replace
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from studio_test_support import default_config
from test_api_v1 import Api, entity, project  # noqa: F401  (fixtures)

from authoring import approval, inbox
from authoring.server import handler
from core.errors import Conflict
from core.registry import RegistryFile
from core.workspace import Workspace

PNG = b"\x89PNG\r\n\x1a\n"
HOST_APPROVAL = os.environ.get("GENSTAGE_HOST_APPROVAL")  # opt-in: the host game's approval.py


def game_check(out: Path, job: str) -> int:
    """The host game's own check, the one the installer calls. Opt-in: set GENSTAGE_HOST_APPROVAL to its path."""
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-I", str(HOST_APPROVAL), str(out), job, "--check"],
        capture_output=True,
        text=True,
        check=False,
    )
    return done.returncode


@pytest.fixture
def api(tmp_path: Path) -> Iterator[Api]:
    """The API with a person named in the machine config, and a results feed holding one job."""
    runs = tmp_path / "runs"
    out = runs / "run-1"
    (out / "jobs" / "lamp").mkdir(parents=True)
    (out / "jobs" / "lamp" / "provenance.json").write_text(
        json.dumps({"job_id": "lamp", "seed": 3})
    )
    (out / "jobs" / "lamp" / "mesh.png").write_bytes(PNG)
    (out / "loose.png").write_bytes(PNG)  # a candidate with no job record
    feed = tmp_path / "feed"
    feed.mkdir()
    row = {
        "id": "lamp",
        "kind": "mesh",
        "status": "accepted",
        "outputs": [],
        "record": str(out / "jobs" / "lamp" / "provenance.json"),
        "seconds": 5,
        "ts": "2026-12-08T09:00:00Z",
    }
    (feed / "results.jsonl").write_text(json.dumps(row) + "\n")
    workspace = Workspace(
        RegistryFile(tmp_path / "data" / "registry.json"),
        run_exists=lambda run_id: (runs / run_id).is_dir(),
    )
    config = replace(default_config(), runs_root=runs, results_feed=feed, person="Dan Tester")
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler(config, workspace))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield Api(server.server_port, tmp_path)
    finally:
        server.shutdown()
        server.server_close()


def job_record(api: Api) -> dict[str, Any]:
    path = api.root / "runs" / "run-1" / "jobs" / "lamp" / "provenance.json"
    doc: dict[str, Any] = json.loads(path.read_text())
    return doc


def test_choosing_a_candidate_writes_the_mark_the_host_check_accepts(
    api: Api, project: str
) -> None:
    out = api.root / "runs" / "run-1"
    lamp = entity(api, project, "prop", "Lamp")
    base = f"{project}/entities/{lamp['id']}"
    api.ok("POST", f"{project}/entities/{lamp['id']}/runs", {"run_id": "run-1"}, 201)
    if HOST_APPROVAL:
        assert game_check(out, "lamp") == 1  # not approved yet
    chose = api.ok(
        "POST", f"{base}/chosen", {"run_id": "run-1", "candidate": "jobs/lamp/mesh.png"}, 201
    )
    mark = job_record(api)["approval"]
    assert set(mark) == {"by", "on", "note"} and mark["by"] == "Dan Tester"
    assert chose["approval"]["state"] == "approved" and chose["approval"]["approval"] == mark
    assert job_record(api)["seed"] == 3  # the rest of the record is untouched
    if HOST_APPROVAL:
        assert game_check(out, "lamp") == 0  # the installer's own check passes
    assert api.ok("GET", f"{base}/chosen/main/approval")["state"] == "approved"


def test_a_candidate_with_no_job_record_is_chosen_and_nothing_is_written(
    api: Api, project: str
) -> None:
    lamp = entity(api, project, "prop", "Lamp")
    base = f"{project}/entities/{lamp['id']}"
    api.ok("POST", f"{base}/runs", {"run_id": "run-1"}, 201)
    chose = api.ok("POST", f"{base}/chosen", {"run_id": "run-1", "candidate": "loose.png"}, 201)
    assert chose["approval"] == {"state": "no_record"}
    assert "approval" not in job_record(api)
    assert api.ok("GET", f"{base}/chosen/main/approval") == {"state": "no_record"}


def test_the_inbox_approves_and_rejects_a_feed_job_and_the_row_says_so(api: Api) -> None:
    def row() -> dict[str, Any]:
        items = {i["id"]: i for i in api.ok("GET", "/api/v1/inbox")["items"]}
        found: dict[str, Any] = items["feed:0"]
        return found

    assert row()["approval"]["state"] == "not_approved"
    done = api.ok("POST", "/api/v1/inbox/0/approval", {"decision": "approve", "note": "good light"})
    assert done["state"] == "approved" and done["approval"]["note"] == "good light"
    if HOST_APPROVAL:
        assert game_check(api.root / "runs" / "run-1", "lamp") == 0
    no = api.ok("POST", "/api/v1/inbox/0/approval", {"decision": "reject", "note": "too thin"})
    assert no["state"] == "rejected" and "approval" not in job_record(api)
    if HOST_APPROVAL:
        assert (
            game_check(api.root / "runs" / "run-1", "lamp") == 1
        )  # a rejected job is not installable
    assert row()["approval"]["state"] == "rejected"
    api.fails("POST", "/api/v1/inbox/0/approval", {"decision": "maybe"}, 422, "invalid")
    api.fails("POST", "/api/v1/inbox/7/approval", {"decision": "approve"}, 404, "job_not_found")


def test_without_a_person_nothing_is_signed(tmp_path: Path) -> None:
    record = tmp_path / "provenance.json"
    record.write_text("{}")
    with pytest.raises(Conflict) as caught:
        approval.approve(record, None)
    assert caught.value.code == "person_not_set" and json.loads(record.read_text()) == {}
    with pytest.raises(Conflict):
        approval.reject(record, "  ")


def test_the_record_is_the_nearest_provenance_inside_the_run(tmp_path: Path) -> None:
    run = tmp_path / "run"
    (run / "a" / "b").mkdir(parents=True)
    file = run / "a" / "b" / "x.png"
    file.write_bytes(PNG)
    assert approval.record_near(file, run) is None
    (tmp_path / RECORD_NAME).write_text("{}")  # outside the run: never used
    assert approval.record_near(file, run) is None
    (run / "a" / RECORD_NAME).write_text("{}")
    assert approval.record_near(file, run) == (run / "a" / RECORD_NAME).resolve()
    assert approval.status(None) == {"state": "no_record"}
    assert approval.status(run / "a" / RECORD_NAME)["state"] == "not_approved"


def test_the_game_may_say_when_it_installed(tmp_path: Path) -> None:
    record = tmp_path / "provenance.json"
    record.write_text(
        json.dumps(
            {
                "approval": {"by": "Dan", "on": "2026-12-08", "note": ""},
                "installed": {"on": "2026-12-09", "commit": "abc1234"},
            }
        )
    )
    assert approval.status(record)["installed"] == {"on": "2026-12-09", "commit": "abc1234"}
    assert inbox  # the inbox reads the same status for a feed row


RECORD_NAME = approval.RECORD


@pytest.mark.skipif(not HOST_APPROVAL, reason="GENSTAGE_HOST_APPROVAL not set")
def test_the_host_games_check_is_reachable() -> None:
    """With GENSTAGE_HOST_APPROVAL set, the checks above also run against the host game's own approval.py."""
    assert Path(str(HOST_APPROVAL)).is_file()
