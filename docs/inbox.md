# The Inbox

One page answers "what finished, and what needs me?". It replaces the old Runs list in the nav. A run's own page and
its attempts are still reached from an Inbox row (and from the trace); `/runs` redirects to `/inbox`.

**Finished** lists, newest first, the Studio's own runs and the jobs of a **results feed**: a JSONL file (or a folder
holding `results.jsonl`) named by `results_feed` in the machine config
([configuration](../server/docs/configuration.md)). The Studio only reads the feed and names no tool behind it. One
line per finished job:

```json
{"id": "headshot-orin", "kind": "headshot", "status": "accepted", "outputs": ["/abs/headshot.png"],
 "record": "/abs/provenance.json", "sheet": "/abs/sheet.png", "seconds": 36.4, "error": null,
 "ts": "2026-12-08T09:07:45-0500"}
```

`status` is `accepted` (shown as Pass), `rejected` or `error` (Fail). A Studio run's `generated` and `succeeded` are
Pass, `review` is Needs review, `failed` and `interrupted` are Fail. A row shows its picture (the line's `sheet`, else
its first image output), the verdict, how long it took, and any error. Rows finished since the Inbox was last opened
(this browser remembers when) are marked New. "Only what needs a look" hides the passes.

**Waiting for a choice** lists the records with no choice in force, which is the count Statistics shows as
`entities - entities_with_choice`; those with candidates come first, each linking to its profile.

## Routes

| Route | Answer |
| --- | --- |
| `GET /api/v1/inbox?limit=100` | `feed: {configured, readable}` and `items`, each `{id, source (studio or feed), kind, title, verdict (pass, review, fail, running), status, seconds, when (UTC), thumb, record, message, run}` |
| `GET /api/v1/inbox/files/{line}` | the picture of feed line `line`. Only a file a feed line names, and only an image, is served |
| `GET /api/v1/projects/{slug}/waiting` | `entities`: `{id, kind, title, archived, candidates}` |

Approve and Reject on a feed row write the person's [approval mark](approval.md) into the job's record; a row with no
job record offers neither. A Studio row's Again opens its record with Generate filled in from that run's recipe (it asks `GET .../jobs/{run}` which record the run was made for; a run with no job says so). A Studio run's row shows the first picture of its latest attempt's last stage (`GET /api/v1/inbox/runs/{run}/picture`), or initials when it has none.
