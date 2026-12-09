"""Regenerate from the recipe (#58): the recipe behind a chosen file, where a run came from, and errors in words.

A recipe is read, never guessed. A run the Studio started has its job (prompt, choices, the adapters it used). A run
made elsewhere has its attempt record (the pipeline, style pack, motif, seed and prompt it recorded). A run with
neither (a `processed-*` or imported copy of a file) has no recipe of its own; it may name its source in a
`provenance.json` (`{"made_from": {"run_id": ...}}`), and when it does not the answer says so and lists the record's
generated runs to take a recipe from. Only the model pickers (adapters) are left to the person.
"""

import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from authoring import run_view
from authoring.job_store import JobStore
from core.errors import NotFound
from core.world import World

PROCESSED = "processed-"
IMPORTED = "import-"
MAX_DEPTH = 3
SIGNAL_BASE = 128

SIGNALS = {
    129: "hung up",
    130: "interrupted",
    134: "aborted",
    137: "usually out of memory",
    139: "crashed",
    143: "asked to stop",
}


def error_words(text: str | None) -> str | None:
    """A bare exit code, or `exited N`, in words: `143` is "stopped: killed by a signal (143)"."""
    if text is None:
        return None
    bare = re.fullmatch(r"\s*(?:exit(?:ed)?(?: code| status)?\s*)?(\d{1,3})\s*", text)
    if not bare:
        return re.sub(r"\bexited (\d{1,3})\b", lambda m: _inline(int(m.group(1))), text)
    return _code(int(bare.group(1)))


def _inline(code: int) -> str:
    """The words for `exited N` inside a longer message."""
    if code >= SIGNAL_BASE:
        return f"was killed by a signal ({code})" + (
            f", {SIGNALS[code]}" if code in SIGNALS else ""
        )
    return f"stopped with exit code {code}"


def _code(code: int) -> str:
    if code >= SIGNAL_BASE:
        what = SIGNALS.get(code)
        return f"stopped: killed by a signal ({code})" + (f", {what}" if what else "")
    return f"stopped: the tool exited with code {code}"


def _read(path: Path) -> dict[str, Any]:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def _kind(run_id: str) -> str:
    if run_id.startswith(PROCESSED):
        return "processed"
    if run_id.startswith(IMPORTED):
        return "imported"
    return "run"


def _attempt_recipe(runs_root: Path, run_id: str) -> dict[str, Any] | None:
    try:
        latest = run_view.get_run(runs_root, run_id)["latest_attempt_id"]
    except run_view.NotFound:
        return None
    if latest is None:
        return None
    doc = run_view.attempt_record(runs_root, run_id, latest) or {}
    found = doc.get("sources")
    sources: Mapping[str, Any] = found if isinstance(found, Mapping) else {}
    choices: dict[str, Any] = {}
    for name in ("style", "motif"):
        entry = sources.get(name)
        if isinstance(entry, Mapping) and isinstance(entry.get("id"), str):
            choices[name] = entry["id"]
    if isinstance(doc.get("seed"), int):
        choices["seed"] = doc["seed"]
    prompt = None
    stages = doc.get("stages")
    for entry in stages.values() if isinstance(stages, Mapping) else []:
        if isinstance(entry, Mapping) and isinstance(entry.get("prompt"), str):
            prompt = entry["prompt"]
            break
    pipeline = sources.get("pipeline")
    return {
        "pipeline": pipeline.get("id") if isinstance(pipeline, Mapping) else None,
        "prompt": prompt,
        "choices": choices,
        "adapters": {},
    }


def _made_from(runs_root: Path, run_id: str) -> str | None:
    """The run a run says it was made from, if its own provenance.json says so."""
    if not run_view.run_exists(runs_root, run_id):
        return None
    source = _read(runs_root / run_id / "provenance.json").get("made_from")
    named = source.get("run_id") if isinstance(source, Mapping) else None
    return named if isinstance(named, str) and run_view.run_exists(runs_root, named) else None


def recipe_of_run(store: JobStore, runs_root: Path, run_id: str, _depth: int = 0) -> dict[str, Any]:
    """`{run_id, source, pipeline, prompt, choices, adapters, from_run, note}` for one run. `source` is `job`, `attempt`
    or `none`; `adapters` are the models it used (shown, never reused); `from_run` is the run the recipe was read from
    when this one was processed from it."""
    found: dict[str, Any] = {
        "run_id": run_id,
        "source": "none",
        "pipeline": None,
        "prompt": None,
        "choices": {},
        "adapters": {},
        "from_run": None,
        "note": None,
    }
    try:
        job = store.job(run_id)
    except NotFound:
        job = None
    if job is not None:
        recipe = job["recipe"]
        found.update(
            source="job",
            pipeline=job["pipeline"],
            prompt=recipe.get("prompt"),
            choices=dict(recipe.get("choices") or {}),
            adapters=dict(recipe.get("adapters") or {}),
        )
        return found
    attempt = _attempt_recipe(runs_root, run_id)
    if attempt is not None:
        return {**found, **attempt, "source": "attempt"}
    parent = _made_from(runs_root, run_id)
    if parent is not None and _depth < MAX_DEPTH:
        return {
            **recipe_of_run(store, runs_root, parent, _depth + 1),
            "run_id": run_id,
            "from_run": parent,
        }
    found["note"] = (
        f"This file was {'processed' if _kind(run_id) == 'processed' else 'brought in'} after it was made, "
        "and the run keeps no record of the recipe behind it."
    )
    return found


def recipes_of_entity(
    world: World, store: JobStore, runs_root: Path, entity_id: str
) -> list[dict[str, Any]]:
    """The recipes of the runs attached to the record that have one, newest first."""
    found = []
    for attached in world.runs(entity_id):
        recipe = recipe_of_run(store, runs_root, attached["run_id"])
        if recipe["source"] != "none":
            found.append(recipe)
    return found


def chosen_recipe(
    world: World, store: JobStore, runs_root: Path, entity_id: str, slot: str
) -> dict[str, Any]:
    choice = world.chosen(entity_id).get(slot)
    if choice is None:
        raise NotFound(f"nothing is chosen in slot {slot!r}", "no_choice")
    recipe = recipe_of_run(store, runs_root, choice["run_id"])
    others = [
        r
        for r in recipes_of_entity(world, store, runs_root, entity_id)
        if r["run_id"] != recipe["run_id"]
    ]
    return {"recipe": recipe, "others": others}


def lineage(store: JobStore, entity_id: str, run_id: str) -> dict[str, Any]:
    """The run this one was regenerated from, and the runs regenerated from it (this project's jobs)."""
    jobs = store.jobs_of(entity_id)
    own = next((j for j in jobs if j["id"] == run_id), None)
    return {
        "regenerated_from": own["recipe"].get("regenerated_from") if own else None,
        "regenerated_as": [j["id"] for j in jobs if j["recipe"].get("regenerated_from") == run_id],
    }


def origin(
    world: World, store: JobStore, runs_root: Path, entity_id: str, run_id: str
) -> dict[str, Any]:
    """A short account of a run that has no attempts: what it is, what it holds, where it is chosen, and what it was
    made from (named in the run, else the record's generated runs, said to be unrecorded)."""
    try:
        files = [
            {"name": f["name"], "media_type": f["media_type"]}
            for f in run_view.get_run(runs_root, run_id)["root_files"]
        ]
    except run_view.NotFound as error:
        raise NotFound(str(error), "trace_not_found") from error
    kind = _kind(run_id)
    parent = _made_from(runs_root, run_id)
    words = {
        "processed": "A processing step (keying an icon, fitting a mesh) copied its result into this run. "
        "The run keeps the finished file only.",
        "imported": "This file was brought in from outside the Studio.",
        "run": "This run made no attempts, so there is no step-by-step trace.",
    }[kind]
    chosen = [
        {"slot": slot, "note": c.get("note"), "chosen_at": c["chosen_at"]}
        for slot, c in world.chosen(entity_id).items()
        if c["run_id"] == run_id
    ]
    generated = [
        r["run_id"]
        for r in recipes_of_entity(world, store, runs_root, entity_id)
        if r["run_id"] != run_id
    ]
    return {
        "run_id": run_id,
        "kind": kind,
        "words": words,
        "files": files,
        "chosen": chosen,
        "made_from": parent,
        "candidates": [] if parent else generated,
        "note": None
        if parent
        else "The run does not say which run it was made from. These are the generated runs of this record.",
    }
