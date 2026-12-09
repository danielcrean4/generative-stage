"""A stand-in for the generation spool's CLI (bin/stage): `stand_in_stage.py STATE_DIR enqueue|status|cancel ...`. Pending jobs
are files in STATE_DIR/pending; a test moves one to STATE_DIR/running (or deletes it) as the real runner would."""

import json
import sys
from pathlib import Path

state = Path(sys.argv[1])
cmd, rest = sys.argv[2], sys.argv[3:]
for name in ("pending", "running"):
    (state / name).mkdir(parents=True, exist_ok=True)
if cmd == "enqueue":
    job = json.loads(Path(rest[1]).read_text())
    (state / "pending" / f"{rest[0]}-{job['id']}.json").write_text(
        json.dumps({"kind": rest[0], "when": "night" if "--night" in rest else "day", "job": job})
    )
elif cmd == "status":
    rows = [
        {"id": e["job"]["id"], "kind": e["kind"], "state": s}
        for s in ("pending", "running")
        for e in (json.loads(f.read_text()) for f in sorted((state / s).glob("*.json")))
    ]
    print(json.dumps({"jobs": rows}))
elif cmd == "cancel":
    files = list((state / "pending").glob(f"{rest[0]}-{rest[1]}.json"))
    for f in files:
        f.unlink()
    print(json.dumps({"cancelled": len(files)}))
else:
    sys.exit(f"unknown command {cmd}")
