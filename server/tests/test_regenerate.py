"""Regenerate from the recipe (#58): the recipe behind a chosen file, where a run came from, links between a run and its
regeneration, and errors in words."""

# ruff: noqa: F811  (the api and project fixtures are imported, then named as arguments)
import json
from pathlib import Path
from typing import Any

import pytest
from test_api_v1 import Api, api, entity, project  # noqa: F401  (fixtures)

from authoring import run_request
from authoring.job_store import JobStore
from authoring.regenerate import error_words
from core.errors import Invalid

PNG = b"\x89PNG\r\n\x1a\n"


def write(path: Path, data: bytes | str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode())


def make_job_run(api: Api, record: dict[str, Any], recipe: dict[str, Any], seed: int = 3) -> str:
    """A run the Studio started: its job in the store, and an attempt on disk, as the dispatcher leaves them."""
    store = JobStore.for_project(api.root / "sample")
    entity_now = {k: record[k] for k in ("id", "kind", "revision", "data")}
    job = store.create_job(entity_now, "prop", recipe)
    attempt = api.root / "runs" / job["id"] / "attempts" / "a1"
    write(attempt / "concept" / "final.png", PNG)
    write(
        attempt / "attempt.json",
        json.dumps(
            {
                "attempt": "a1",
                "run_id": job["id"],
                "status": "generated",
                "seed": seed,
                "stages": {},
                "sources": {},
            }
        ),
    )
    return str(job["id"])


def attach_and_choose(
    api: Api, project: str, record: dict[str, Any], run: str, candidate: str, slot: str = "main"
) -> None:
    base = f"{project}/entities/{record['id']}"
    api.ok("POST", f"{base}/runs", {"run_id": run}, 201)
    api.ok("POST", f"{base}/chosen", {"run_id": run, "candidate": candidate, "slot": slot}, 201)


def test_a_job_run_gives_back_its_recipe_and_the_models_it_used(api: Api, project: str) -> None:
    lamp = entity(api, project, "prop", "Lamp")
    recipe = {
        "prompt": "a brass lamp",
        "adapters": {"image": "painter"},
        "choices": {"style": "clay", "motif": "repair_shop", "seed": 9},
    }
    run = make_job_run(api, lamp, recipe)
    attach_and_choose(api, project, lamp, run, "attempts/a1/concept/final.png")
    got = api.ok("GET", f"{project}/entities/{lamp['id']}/chosen/main/recipe")
    assert got["recipe"] == {
        "run_id": run,
        "source": "job",
        "pipeline": "prop",
        "prompt": "a brass lamp",
        "choices": {"style": "clay", "motif": "repair_shop", "seed": 9},
        "adapters": {"image": "painter"},
        "from_run": None,
        "note": None,
    }
    assert got["others"] == []
    api.fails("GET", f"{project}/entities/{lamp['id']}/chosen/icon/recipe", None, 404, "no_choice")


def test_a_run_made_elsewhere_gives_the_recipe_its_attempt_recorded(api: Api, project: str) -> None:
    lamp = entity(api, project, "prop", "Lamp")
    attempt = api.root / "runs" / "run-1" / "attempts" / "a1"
    write(attempt / "concept" / "final.png", PNG)
    write(attempt / "concept" / "stage.json", "{}")
    write(
        attempt / "attempt.json",
        json.dumps(
            {
                "attempt": "a1",
                "status": "generated",
                "seed": 5,
                "sources": {
                    "pipeline": {"id": "icon"},
                    "style": {"id": "clay"},
                    "motif": {"id": "plain"},
                },
                "stages": {"concept": {"prompt": "a lamp icon"}},
            }
        ),
    )
    attach_and_choose(api, project, lamp, "run-1", "attempts/a1/concept/final.png")
    got = api.ok("GET", f"{project}/entities/{lamp['id']}/runs/run-1/recipe")["recipe"]
    assert (got["source"], got["pipeline"], got["prompt"]) == ("attempt", "icon", "a lamp icon")
    assert got["choices"] == {"style": "clay", "motif": "plain", "seed": 5}


def test_a_processed_run_has_no_recipe_but_names_its_source_when_it_can(
    api: Api, project: str
) -> None:
    lamp = entity(api, project, "prop", "Lamp")
    made = make_job_run(api, lamp, {"prompt": "a lamp", "adapters": {}, "choices": {"seed": 2}})
    attach_and_choose(api, project, lamp, made, "attempts/a1/concept/final.png")
    write(api.root / "runs" / "processed-prop-lamp-icon-1" / "icon.png", PNG)
    attach_and_choose(api, project, lamp, "processed-prop-lamp-icon-1", "icon.png", "icon")
    base = f"{project}/entities/{lamp['id']}"
    got = api.ok("GET", f"{base}/chosen/icon/recipe")
    assert got["recipe"]["source"] == "none" and "no record" in got["recipe"]["note"]
    assert [r["run_id"] for r in got["others"]] == [
        made
    ]  # a recipe to take instead, from this record's runs
    origin = api.ok("GET", f"{base}/runs/processed-prop-lamp-icon-1/origin")
    assert origin["kind"] == "processed" and origin["made_from"] is None
    assert origin["candidates"] == [made] and [f["name"] for f in origin["files"]] == ["icon.png"]
    assert origin["chosen"][0]["slot"] == "icon"
    write(
        api.root / "runs" / "processed-prop-lamp-icon-1" / "provenance.json",
        json.dumps({"made_from": {"run_id": made}}),
    )
    named = api.ok("GET", f"{base}/chosen/icon/recipe")["recipe"]
    assert (named["source"], named["from_run"], named["prompt"]) == ("job", made, "a lamp")
    assert api.ok("GET", f"{base}/runs/processed-prop-lamp-icon-1/origin")["made_from"] == made


def test_a_regenerated_run_and_its_source_link_to_each_other(api: Api, project: str) -> None:
    lamp = entity(api, project, "prop", "Lamp")
    first = make_job_run(api, lamp, {"prompt": "a lamp", "adapters": {}, "choices": {}})
    second = make_job_run(
        api,
        lamp,
        {
            "prompt": "a lamp",
            "adapters": {"image": "other"},
            "choices": {},
            "regenerated_from": first,
        },
    )
    base = f"{project}/entities/{lamp['id']}"
    for run in (first, second):
        api.ok("POST", f"{base}/runs", {"run_id": run}, 201)
    assert api.ok("GET", f"{base}/runs/{second}/trace")["regenerated_from"] == first
    seen = api.ok("GET", f"{base}/runs/{first}/trace")
    assert seen["regenerated_as"] == [second] and seen["regenerated_from"] is None


def test_a_request_may_name_the_run_it_repeats_and_that_run_must_exist(
    api: Api, project: str
) -> None:
    lamp = entity(api, project, "prop", "Lamp")
    root = api.root / "sample"
    runs = api.root / "runs"
    body = {"pipeline": "prop", "prompt": "a lamp", "regenerated_from": "run-1"}
    _, recipe = run_request.check(body, lamp, root, {}, runs)
    assert recipe["regenerated_from"] == "run-1"
    with pytest.raises(Invalid):
        run_request.check({**body, "regenerated_from": "run-404"}, lamp, root, {}, runs)
    with pytest.raises(Invalid):
        run_request.check({**body, "regenerated_from": 7}, lamp, root, {}, runs)


def test_exit_codes_are_said_in_words() -> None:
    assert error_words("143") == "stopped: killed by a signal (143), asked to stop"
    assert error_words("137") == "stopped: killed by a signal (137), usually out of memory"
    assert error_words("1") == "stopped: the tool exited with code 1"
    assert error_words("stage exited 2; see log") == "stage stopped with exit code 2; see log"
    assert (
        error_words("shape: the mesh tool ran out of memory")
        == "shape: the mesh tool ran out of memory"
    )
    assert error_words(None) is None
