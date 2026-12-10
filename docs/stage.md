# The Stage

The Stage page (`/stage`) sets models beside each other on a lit ground, so you can see them in
combination before they are in a game. Nothing is written outside the Studio: a scene is a record.

## A scene is a record

A scene is an entity of the `scene` kind (family `stage`), a built-in kind every project has (`core/builtin_kinds/`) unless its own `kinds/` defines the id. Its data:

| Field | Meaning |
| --- | --- |
| `name` | Required. |
| `brief`, `tags` | Optional, as for any kind. |
| `pieces` | Up to 200 pieces, listed below. |

Each piece is `{id, entity, slot, position, rotation, scale}`:

- `entity` is the id of the entity whose 3D file the piece shows.
- `slot` is `chosen`, which follows the entity's chosen 3D file (so a new choice changes the scene
  without editing it), or `candidate:<run>/<file>`, which pins one candidate of an attached run.
- `position` is in metres (x, y up, z), `rotation` in degrees about x, y, z, and `scale` per axis
  (0.001 to 1000). A model's base sits on its origin, so `y = 0` is the ground.

Saving goes through the entity revisions API (`PUT /api/v1/projects/{slug}/entities/{id}`), so a scene
has a history, and a bad value is refused with 422 and a pointer such as `/data/pieces/0/scale/0`.

## The page

- Pick or make a scene. A piece is added from an entity that has a chosen 3D file or a 3D candidate;
  an entity with neither says so.
- Click a piece in the list, or click it in the view, to select it. The Move, Rotate and Scale buttons
  switch the gizmo; the number fields beside the list set a value exactly, and keep it inside the
  schema's range.
- The view has one default light rig (a sky light, a shadow-casting key light and a fill), a matte
  ground and a one-metre grid. Drag empty space to orbit, scroll to zoom, and Reset view frames all
  the pieces.
- Leaving with unsaved changes asks first.

Out of this slice: custom lights, writing a scene to a game, snapping, multi-select and animation.

## The generation spool (`bin/stage`)

`bin/stage` is a small job runner for generation work that must wait its turn: a queue of plain files, one runner, one
result line per job. The Studio's Tonight button enqueues a `studio-run` job here (`stage_command` in the Studio's
machine config defaults to this repository's `bin/stage`). The code is the top-level `stage/` package; its tests are
`stage/tests` (`scripts/check.sh stage`).

    bin/stage enqueue KIND jobs.json [--night|--day]   write one pending file per job; runs nothing
    bin/stage run [--limit N]                          work through the eligible pending jobs, then exit
    bin/stage KIND --job job.json                      one job now, outside the queue
    bin/stage cancel KIND ID | status [--json] | results [--since 24h] [--json]

`GENSTAGE_PROMPT_LINT`, when set, is a command run on the jobs file before `enqueue` queues anything (a project's prompt
lint); a non-zero exit refuses the whole file.

State lives under `STAGE_STATE` (default `~/.local/state/generative-stage`): `queue/{pending,running,done,failed}/`, `queue/STOP`
(ends the run after the job in hand), `queue/skip.json` (`{"ids": [], "patterns": []}` holds jobs back) and the append-only
`results.jsonl`. A job is `{id, ...}`; its output goes to `output_dir` (default `STAGE_STATE/out/<kind>/<id>`). The result
line is `{id, kind, status (accepted | rejected | error), outputs, record, sheet, seconds, error}`; a finished batch gets a
contact sheet of up to 16 tiles under `STAGE_STATE/sheets/` when Pillow is present.

Scheduling (`stage/schedule.py`): a kind with `gpu: true` is queued for the night window (`STAGE_NIGHT`, default
`23:00-06:30`, `off` to disable) and holds the two Godot slots while it runs; every kind stands back while Godot or the
gate queue wants the machine, except inside the night window. The exit code of a job's command is its verdict: 0
accepted, 2 rejected, anything else an error.

Logs go to `~/Library/Logs/generative-stage/stage/` (`GENSTAGE_LOG_DIR` moves the root; `RPG_LOG` sets the level, as for the Studio).

### Kinds and plugins

Built in: `studio-run`, and two stand-ins that do no work, `echo` and `echo-gpu` (job field `outcome`: `accepted`,
`rejected` or `error`; `sleep` seconds). Any other kind comes from a plugin.

A plugin is a Python module with a module-level `KINDS: dict[str, dict]`. Each kind is

    {'gpu': bool,                       # take the Godot slots and queue for the night window
     'command': f(job_file) -> argv,    # the process to run on the job file (a JSON file: the job plus output_dir)
     'collect': f(job) -> (outputs, record, sheet, error),   # optional: read what the command left in output_dir
     'prepare': f(job) -> job}          # optional: fill in defaults before the job file is written

Plugins are named, in this order, by

- the environment variable `GENSTAGE_STAGE_PLUGINS`: a colon-separated list;
- the `stage_plugins` list of the pipeline's machine config (`~/.config/generative-stage/machine.json`, or the file
  `GENSTAGE_MACHINE_CONFIG` names; a `./dir` entry is taken from the file's folder).

An entry is either a directory, in which case every `*.py` file in it that defines `KINDS` is loaded (and the directory
is put on `sys.path` so the files may import each other), or an importable module path. A plugin cannot redefine a
built-in kind or a stage command name (`enqueue`, `run`, `cancel`, `status`, `results`), and one that cannot be loaded is an
error that names it, so a mistyped path never looks like a missing kind. Plugin code runs with the runner's rights: only name
code you trust. Kinds a plugin adds work everywhere a kind does: `enqueue`, `run`, `KIND --job` and the results record.
