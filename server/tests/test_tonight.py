"""Tonight (#59): a run started with Tonight is a job in the generation spool, shown as waiting while the spool holds it,
cancelled by removing its pending file, and run when the spool's runner calls the Studio's execute route."""

import json
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from running_server import Running
from test_api_v1 import entity

from authoring import jobs
from authoring.machine_config import ConfigError, parse_machine_config

REQUEST = {
    "pipeline": "concept",
    "prompt": "a brass key",
    "adapters": {"image": "standin-image"},
    "choices": {"seed": 5},
}
STAND_IN = Path(__file__).with_name("stand_in_stage.py")


def with_spool(found: Running, state: Path) -> None:
    found.config = replace(found.config, stage_command=(sys.executable, str(STAND_IN), str(state)))
    found.set_config(found.config)


def start(found: Running, when: str | None = None) -> tuple[dict[str, Any], str]:
    record = entity(found.api, found.project, "prop", "Key")
    body = {**REQUEST, **({"when": when} if when else {})}
    made = found.api.ok("POST", f"{found.project}/entities/{record['id']}/jobs", body, 202)
    return made, record["id"]


def test_the_machine_config_names_the_spool_command(tmp_path: Path) -> None:
    default = parse_machine_config({}, "x", tmp_path, tmp_path).stage_command
    assert len(default) == 1 and default[0].endswith("bin/stage")  # this repository's own spool CLI
    assert parse_machine_config({"stage_command": []}, "x", tmp_path, tmp_path).stage_command == ()
    one = parse_machine_config({"stage_command": "/x/bin/stage"}, "x", tmp_path, tmp_path)
    assert one.stage_command == ("/x/bin/stage",)
    with pytest.raises(ConfigError, match="stage_command"):
        parse_machine_config({"stage_command": 7}, "x", tmp_path, tmp_path)


def test_tonight_enqueues_a_spool_job_and_waits_while_the_spool_holds_it(
    tmp_path: Path, bare_pipeline_environment: Path
) -> None:
    found = Running(tmp_path)
    state = tmp_path / "spool"
    try:
        with_spool(found, state)
        made, _ = start(found, "tonight")
        run = made["runs"][0]
        assert run["status"] == "waiting" and "tonight" in run["log_tail"].lower()
        assert made["job"]["recipe"]["when"] == "tonight"
        assert found.dispatcher.queue.empty()  # nothing is held in the Studio's memory
        (queued,) = (state / "pending").glob("studio-run-*.json")
        envelope = json.loads(queued.read_text())
        assert envelope["when"] == "night"
        assert envelope["job"] == {
            "id": run["id"],
            "project": "sample",
            "job": made["job"]["id"],
            "run": run["id"],
            "url": f"http://127.0.0.1:{found.server.server_port}",
        }
        again = found.api.ok("GET", f"{found.project}/jobs/{made['job']['id']}")
        assert again["runs"][0]["status"] == "waiting"
    finally:
        found.close()


def test_the_spool_runs_a_waiting_run_through_the_execute_route(
    tmp_path: Path, bare_pipeline_environment: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran: list[str] = []

    def stand_in(store: Any, job: Any, run_id: str, job_id: str, config: Any) -> None:
        ran.append(run_id)
        store.update_run(run_id, status="succeeded")

    monkeypatch.setattr(jobs, "run_pipeline_job", stand_in)
    found = Running(tmp_path)
    try:
        with_spool(found, tmp_path / "spool")
        made, _ = start(found, "tonight")
        job, run = made["job"]["id"], made["runs"][0]["id"]
        route = f"{found.project}/jobs/{job}/runs/{run}/execute"
        done = found.api.ok("POST", route, {})
        assert done == {"run": run, "status": "succeeded"} and ran == [run]
        assert (
            found.api.ok("GET", f"{found.project}/jobs/{job}")["runs"][0]["status"] == "succeeded"
        )
        found.api.fails("POST", route, {}, 409, "not_waiting")  # a run starts once
    finally:
        found.close()


def test_a_waiting_run_survives_a_restart_of_the_studio(
    tmp_path: Path, bare_pipeline_environment: Path
) -> None:
    from authoring.job_store import JobStore

    found = Running(tmp_path)
    try:
        with_spool(found, tmp_path / "spool")
        made, _ = start(found, "tonight")
        store = JobStore.for_project(tmp_path / "sample")
        assert store.fail_orphaned_runs() == 0
        assert store.runs_of(made["job"]["id"])[0]["status"] == "waiting"
    finally:
        found.close()


def test_cancel_removes_the_pending_file_once(
    tmp_path: Path, bare_pipeline_environment: Path
) -> None:
    found = Running(tmp_path)
    state = tmp_path / "spool"
    try:
        with_spool(found, state)
        made, _ = start(found, "tonight")
        job, run = made["job"]["id"], made["runs"][0]["id"]
        found.api.ok("POST", f"{found.project}/jobs/{job}/cancel", {})
        assert not list((state / "pending").glob("*.json"))
        assert (
            found.api.ok("GET", f"{found.project}/jobs/{job}")["runs"][0]["status"] == "cancelled"
        )
        found.api.fails("POST", f"{found.project}/jobs/{job}/cancel", {}, 409, "not_waiting")
        found.api.fails(
            "POST", f"{found.project}/jobs/{job}/runs/{run}/execute", {}, 409, "not_waiting"
        )
    finally:
        found.close()


def test_a_run_the_spool_no_longer_holds_is_marked_failed(
    tmp_path: Path, bare_pipeline_environment: Path
) -> None:
    found = Running(tmp_path)
    state = tmp_path / "spool"
    try:
        with_spool(found, state)
        made, _ = start(found, "tonight")
        for f in (state / "pending").glob("*.json"):
            f.unlink()  # removed outside the Studio
        seen = found.api.ok("GET", f"{found.project}/jobs/{made['job']['id']}")["runs"][0]
        assert seen["status"] == "failed" and "Start it again" in seen["log_tail"]
    finally:
        found.close()


def test_tonight_without_a_spool_is_refused_and_now_still_runs_at_once(
    tmp_path: Path, bare_pipeline_environment: Path
) -> None:
    found = Running(tmp_path)
    found.config = replace(
        found.config, stage_command=()
    )  # the default is this repository's bin/stage
    found.set_config(found.config)
    try:
        record = entity(found.api, found.project, "prop", "Key")
        route = f"{found.project}/entities/{record['id']}/jobs"
        found.api.fails("POST", route, {**REQUEST, "when": "tonight"}, 409, "no_spool")
        later = found.api.ok("POST", route, {**REQUEST, "when": "now"}, 202)
        assert later["runs"][0]["status"] == "queued"
        found.api.fails("POST", route, {**REQUEST, "when": "tomorrow"}, 422, "invalid", "/when")
    finally:
        found.close()
