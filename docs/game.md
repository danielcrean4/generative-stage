# The game folder

The game is the source of truth. A project points at the game's folder (its `dialogue_sources`, see
[dialogue](dialogue.md)) and reads dialogue from it live. What can fall behind is a **copy**: a record of the
`conversation` kind made by Edit a copy. The **Game folder** page (left nav) and the line under the toolbar keep
that honest. There is nothing else to re-import.

## In the UI

- **Add a game folder** opens a form (id, name, format, the game folder, speakers file, dialogue folder, optional
  headshots folder, and whether edited conversations may be written back). Saving checks it exactly as the project
  file is checked and writes `studio.project.json`; a mistake is shown by its key, for example
  `key 'dialogue_sources[0].root'`, and nothing is written.
- **The line under the toolbar** on every page: `Game data read live from <folder> at <commit>`, and, when copies are
  behind the game, a link to the page.
- **Check for changes** lists the copies that differ from the game's file now, with how many parts changed, were
  added or removed. Ticked copies are re-imported as **new revisions**; the old revision stays in the copy's history.
  A copy a person edited in the Studio (revision above 1) is flagged and not ticked. A copy whose game file is gone
  is listed and left alone.

## Routes

All under `/api/v1/projects/{slug}/game`. Writes need the `X-Studio-Request` header like every write.

| Route | Answer |
| --- | --- |
| `GET .../game` | `read_at` and, per source, its fields, the folder's git `commit` and `dirty` flag (null when it is not a git folder), `newest_change` in the dialogue folder and `copies: {total, behind}` |
| `PUT .../game` | body `{"dialogue_sources": [...]}` replaces the list as the project file would hold it; 422 `bad_project_file` naming the key when it is wrong, with the file unchanged |
| `POST .../game/reimport` | body `{"source": id}` previews: `changes` per copy with `state` (`same`, `changed`, `removed`, `unreadable`), `edited` and the ids of the parts added, removed or changed. With `"records": [ids]` it applies those copies (each must be `changed`) and answers the new state |

A copy is "behind" when the record's data differs from what the game's file gives now, including when the
difference is the person's own edit; that is why edited copies are flagged.
