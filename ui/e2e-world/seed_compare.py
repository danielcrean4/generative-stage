"""Puts a three-candidate run in a project, for the Compare end-to-end test.

    uv run python ../ui/e2e-world/seed_compare.py <project folder> <entity id> <entity revision> <runs root> [model.glb]

Three attempts, each an image and a 3D file, written the way the pipeline runner writes them. The first two pass; the
third's shape gate fails with "3 pieces, limit 1". Prints the job id and the candidate paths as JSON. Needs no GPU.
"""

import json
import sys
from pathlib import Path

from authoring.job_store import JobStore
from seed_run import png

ATTEMPTS = ["20261110T100000Z-aaaa0001", "20261110T100100Z-bbbb0002", "20261110T100200Z-cccc0003"]
COLOURS = [((235, 232, 224), (200, 196, 186)), ((224, 232, 238), (186, 196, 204)), ((232, 226, 236), (196, 190, 202))]


def write(path: Path, doc: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc))


def main() -> None:
    folder, entity_id, revision, runs_root = sys.argv[1:5]
    model = Path(sys.argv[5]).read_bytes() if len(sys.argv) > 5 else b"glTF stand-in"
    store = JobStore.for_project(Path(folder))
    job = store.create_job(
        {"id": entity_id, "kind": "prop", "revision": int(revision), "data": {"name": "Bench"}},
        "concept",
        {"prompt": "a worn bench", "adapters": {}, "choices": {"seed": 1, "candidates": 3}},
    )
    run = Path(runs_root) / job["id"]
    made: list[str] = []
    for n, attempt in enumerate(ATTEMPTS):
        folder_ = run / "attempts" / attempt
        png(folder_ / "concept" / "final.png", COLOURS[n], n)
        write(folder_ / "concept" / "image-validation.json", {"verdict": "pass"})
        (folder_ / "shape").mkdir(parents=True, exist_ok=True)
        (folder_ / "shape" / "mesh.glb").write_bytes(model)
        failing = n == 2
        write(
            folder_ / "shape" / "mesh-validation.json",
            {"verdict": "fail" if failing else "pass", "reasons": ["3 pieces, limit 1"] if failing else []},
        )
        write(
            folder_ / "attempt.json",
            {"attempt": attempt, "run_id": job["id"], "status": "failed" if failing else "generated", "seed": n + 1, "stages": {}},
        )
        made += [f"attempts/{attempt}/concept/final.png", f"attempts/{attempt}/shape/mesh.glb"]
    write(run / "latest.json", {"attempt": ATTEMPTS[-1]})
    for ref in made:
        store.add_candidate(job["id"], str(run / ref), "stand-in")
    print(json.dumps({"job_id": job["id"], "candidates": made, "attempts": ATTEMPTS}))


if __name__ == "__main__":
    main()
