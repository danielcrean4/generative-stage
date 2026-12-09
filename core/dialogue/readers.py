"""The adapters the dialogue writer has, by name. An adapter is a module with three functions:

    conversations(source) -> list[{id, title, speaker}]   every conversation, by id
    conversation(source, id) -> the one conversation, in the shape of core.dialogue
    portrait(source, speaker_id) -> Path | None            the speaker's headshot file

A reader raises `NotFound` for an unknown id and `Invalid` for a file it cannot read."""

from types import ModuleType

from core.dialogue import topic_tree

READERS: dict[str, ModuleType] = {"topic-tree": topic_tree}
