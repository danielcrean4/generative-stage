"""The dialogue writer's reading side: conversations from a game's data, in one shape.

A game keeps its conversations in its own files. An adapter here reads one such format, read-only, and returns
every conversation in the same shape, so the screens, the API and the tests know nothing of any game's files:

    conversation = {id, title, source, start, speakers, blocks}
    speaker      = {id, name, role: npc | player | narrator, portrait: bool}
    block        = {id, label, kind: greeting | topic | node, requires, effects, lines, variants, choices}
    line         = {speaker, kind: say | narration, text}
    variant      = {requires, lines}
    choice       = {id, text, speaker, requires, effects, once, next}

`requires` is a condition and `effects` a list of effects, as the game wrote them: the API words them with the
project's vocabulary. `choice.next` is a block id, or None where the conversation ends. See docs/dialogue.md.
"""
