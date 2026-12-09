"""The generation spool, as the Studio sees it (#59). A run started with Tonight is not held here: it is a `studio-run`
job in the spool (`bin/stage`, the machine config's `stage_command`), which waits its turn behind Godot and the gate, runs
only in the night window and survives a restart of the Studio or the machine. When its turn comes the spool calls the
Studio's `.../jobs/{job}/runs/{run}/execute` route, which runs the run here. The Studio only enqueues, asks what is still
pending and cancels; the spool's files are the one record of the wait.
"""

import json
import logging
import subprocess
import tempfile
from pathlib import Path

from core.errors import Conflict

log = logging.getLogger(__name__)
KIND = "studio-run"


class Spool:
    def __init__(self, command: tuple[str, ...]) -> None:
        self.command = command

    def _run(self, *args: str) -> str:
        try:
            done = subprocess.run(
                [*self.command, *args], capture_output=True, text=True, timeout=60, check=False
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise Conflict(
                f"the generation spool cannot be reached: {exc}", "spool_unavailable"
            ) from exc
        if done.returncode != 0:
            log.error("stage %s failed: %s", args[0], done.stderr.strip())
            raise Conflict(
                f"the generation spool refused: {done.stderr.strip() or done.returncode}",
                "spool_unavailable",
            )
        return done.stdout

    def enqueue(self, run_id: str, project: str, job_id: str, url: str) -> None:
        """Queue a night run. The job id is the run id, so the spool never holds one run twice."""
        job = {"id": run_id, "project": project, "job": job_id, "run": run_id, "url": url}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "job.json"
            path.write_text(json.dumps(job))
            self._run("enqueue", KIND, str(path), "--night")

    def waiting(self) -> set[str]:
        """The run ids the spool still holds: pending, or running and about to call back."""
        data = json.loads(self._run("status", "--json"))
        return {
            row["id"]
            for row in data["jobs"]
            if row["kind"] == KIND and row["state"] in ("pending", "running")
        }

    def cancel(self, run_id: str) -> bool:
        """Remove the pending file of a run. False when it is not pending (it has started or is gone)."""
        return bool(json.loads(self._run("cancel", KIND, run_id))["cancelled"])
