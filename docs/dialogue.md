# Dialogue

The dialogue page shows a conversation as a chat, top to bottom: each line in a speech bubble beside its speaker's
headshot, the player's replies on the right, narration in between. It reads the game's own files. To change a
conversation you edit a **copy** (a record of the built-in `conversation` kind, with revisions); the game's file changes only when
you write the copy back, after reading the diff ([editing](#editing-a-copy-and-writing-it-to-the-game)).

## What the page shows

- **Blocks.** A conversation is a list of blocks: the greeting, each topic and each node a reply leads to. A block's
  heading carries the condition that gates it and the effects it has, in words.
- **Lines.** A speaker's lines sit in bubbles. A run of lines by one speaker shows the headshot once. Narration has no
  bubble. A **variant** is another version of the lines that applies when a condition holds.
- **Replies.** Each choice the player can pick is a bubble on the right with the player's headshot. It shows its
  condition, its effects and **Once** when it can be taken once. **Leads to ...** jumps to the block it opens;
  **Ends the conversation** is where it stops; a target that is not in the conversation is flagged.
- **No headshot.** A speaker with no headshot shows their initials, never a broken image.
- **Words.** Conditions and effects are worded with the project's [vocabulary](vocabulary.md). A project without one
  gets plain words for the common operators (`is at least`, `is below`, ...).

## Telling a project where the dialogue is

The game's files stay where the game keeps them. The project file names each source in `dialogue_sources`:

```json
{"dialogue_sources": [{
  "id": "shop", "name": "Shop", "adapter": "topic-tree", "root": "/absolute/path/to/game",
  "speakers": "data/residents.json", "dialogue": "data/dialogue", "portraits": "assets/people/headshots"
}]}
```

| Key | What it is |
|---|---|
| `id` | the source's id: lowercase letters, digits and hyphens |
| `name` | the name people see (default: the id) |
| `adapter` | the reader of the game's format: `topic-tree` |
| `root` | an absolute folder; it must exist and never reach into `.git` |
| `speakers` | a path inside `root`: the file listing who speaks |
| `dialogue` | a path inside `root`: the folder of conversation files |
| `portraits` | optional, a path inside `root`: the folder of headshots |
| `writable` | optional, default `false`: whether a copy may be written back to the game's files |

Each path is checked when the project is opened; a wrong one names the file and key. `records` cannot be a source id.
Nothing in these folders is written unless the source is `writable` and a person confirms a diff.

## Editing a copy, and writing it to the game

**Edit a copy** on a conversation makes a record of the `conversation` kind from the game's file. `conversation` (and the Stage's
`scene`) is a built-in kind, from `core/builtin_kinds/`, that every project has unless its own `kinds/` defines the id; so a
game with its own `dialogue` kind (its dialogue files) is never written into and never collides. The record keeps the conversation as the page shows it, so it has revisions, a history page and
the ordinary entity validation: a bad value is a 422 naming its field. Opening the same conversation again opens the same
record.

In a copy you can type in any line or reply, change a line's speaker, add and remove lines and choices, point a choice at
another response part or at the end, add a topic or a response part, and move lines, choices and topics up and down.
**Save** makes a new revision. Conditions and effects are shown but not edited here.

**Write to game...** is the only step that touches a game file, and it never happens silently:

1. It shows the diff between the game's file and what the saved copy would write, in the game's own format. Parts you did
   not change are kept exactly as the game wrote them, so an untouched copy has an empty diff.
2. **Write this to the game** is offered only when the source is `writable`, the copy is saved, and the diff has changes.
3. The write carries the revision and the file's hash the diff was made from. If the copy or the file has changed since,
   nothing is written and you read the diff again. The file is replaced in one step.

The game's own history (its git repository) is the way back. If the game's format cannot hold something (the `topic-tree`
adapter holds only the character and narration in a text, a choice only leads to a response part, and the only effect on
a block is a quest stage), the diff and the write are refused with a 422 naming the value, and the copy keeps what you
wrote.

## Adapters

An adapter reads one format and hands back every conversation in one shape (`core/dialogue/__init__.py`), so the page,
the API and the tests know no game's files. It is a module with `conversations`, `conversation`, `portrait` and `merge`, listed in
`core/dialogue/readers.py`.

**`topic-tree`** reads one JSON file per speaker:

```json
{"greeting": {"text": "..."},
 "topics": {"name": {"text": "...", "requires": {}, "variants": [{"requires": {}, "text": "..."}],
                     "choices": [{"id": "...", "text": "...", "requires": {}, "effects": [{"do": "..."}], "once": true, "next": "node"}]}},
 "nodes": {"node": {"text": "...", "quest": {"id": "...", "stage": 10}}}}
```

Quoted words in a `text` are the speaker's and the rest is narration; a text with no quotes is the speaker's whole.
The speakers file is a list of `{id, name, dialogue}`; a headshot is `<speaker id>.png`. A file with no listed speaker
still reads, titled from its file name, with no headshot.

## API

Read-only; every other method answers 405. Under `/api/v1/projects/{slug}/dialogue`:

| Route | Answer |
|---|---|
| `GET .../dialogue` | `{"sources": [{id, name, adapter, conversations: [{id, title, speaker, portrait, record}]}]}`; `portrait` is the speaker's headshot URL, or null |
| `GET .../dialogue/{source}/conversations/{id}` | the conversation: `{id, title, source, start, speakers, blocks}`. Each block has `when` and `effect_words` (words for its condition and effects), `lines`, `variants` and `choices`; each choice has `when`, `effect_words`, `once` and `next` (a block id, or null) |
| `GET .../dialogue/{source}/portraits/{speaker}` | the speaker's headshot, an image |

Editing routes (a record is an entity of the `conversation` kind; edit it with the ordinary [entity routes](api.md#entities)):

| Route | Answer |
|---|---|
| `POST .../dialogue/{source}/conversations/{id}/record` | 201 with a new record made from the game's file, or 200 with the one that exists |
| `GET .../dialogue/records/{entity}` | the record as the page shows it (as a conversation, with `record` and `writable`) |
| `GET .../dialogue/records/{entity}/game-diff` | `{file, changed, diff, sha256, revision, writable}`; writes nothing |
| `POST .../dialogue/records/{entity}/write-to-game` | body `{revision, sha256}` from the diff; writes the file and answers `{file, written, sha256, revision}`. 409 `source_read_only`, `stale_record` or `game_file_changed` write nothing |

`GET .../dialogue` also gives each conversation's `record` (an entity id or null) and each source's `writable`.

An unknown source, conversation or portrait is a 404 (`dialogue_source_not_found`, `conversation_not_found`,
`portrait_not_found`); a file the adapter cannot read is a 422 (`bad_dialogue_file`), and a record the format cannot hold is a 422 (`not_writable`, with the pointer of the value).
