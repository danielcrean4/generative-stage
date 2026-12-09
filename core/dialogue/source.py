"""One place a project reads dialogue from: game data that stays where the game keeps it."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class DialogueSource:
    """A source named in the project file's `dialogue_sources`. Every path is absolute and checked.

    `adapter` names the reader of the game's format (`core.dialogue.readers`); `root` is the game's folder;
    `speakers` is the file listing who speaks, `dialogue` the folder of conversation files and `portraits`
    the folder of headshots, or None when the game has none. `writable` says the Studio may, on a person's confirmation, write an edited
    conversation back to its file; the default is read-only."""

    id: str
    name: str
    adapter: str
    root: Path
    speakers: Path
    dialogue: Path
    portraits: Path | None
    writable: bool = False
