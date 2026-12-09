# Approval

Nothing generated goes into the game without a person's mark. The mark is a contract with the host game: the
game's install step refuses a job without it. The Studio writes the key the game reads; `server/authoring/approval.py`
holds the format, and the game's own check should name it back.

The mark sits in the job's `provenance.json`:

```json
{"approval": {"by": "Dan", "on": "2026-12-08", "note": "good likeness"}}
```

`by` is the `person` in the machine config ([configuration](../server/docs/configuration.md)), never a value
from a request, so an agent calling the API cannot sign as someone. `on` is today's date.

## Where it is written

- Choosing a candidate on a profile writes the mark into the nearest `provenance.json` at or above the
  candidate's file, inside its run folder. The profile then says "Approved by ... on ...", and "not installed
  yet" or "in the game since ...".
- Approve on an Inbox feed row writes the same mark into the record the feed line names. Reject writes a
  `rejection` of the same shape and removes any `approval`, so the game refuses the job.
- A candidate with no job record is chosen as before; nothing is written and the page says so.
- With no `person` set, choosing still works but nothing is approved, and the page asks for `person`.

## Keys the game's check ignores

- `rejection`: `{by, on, note}`, a person said no.
- `installed`: `{on, commit}`, to be written by the game's install step. The Studio only reads it; until the
  game writes it, an approved job shows "not installed yet".

Proof: `server/tests/test_approval.py` runs the host game's `approval.py OUT JOB --check` (opt-in: set `GENSTAGE_HOST_APPROVAL` to its path; skipped otherwise) (exit 1, then 0 after a
Studio choice or an Inbox Approve, then 1 after Reject).
