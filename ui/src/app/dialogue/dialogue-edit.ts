import { Conversation, DialogueBlock, DialogueChoice, DialogueLine } from './dialogue-models';

/** Edits to a conversation as the page holds it. Each returns a new conversation and leaves the old one as it was. */

const NARRATOR = 'narrator';

function withBlock(talk: Conversation, index: number, change: (block: DialogueBlock) => DialogueBlock): Conversation {
  return { ...talk, blocks: talk.blocks.map((b, i) => (i === index ? change(b) : b)) };
}

/** A copy of `items` with the one at `from` moved to `to` (both clamped to the list). */
export function moved<T>(items: T[], from: number, to: number): T[] {
  if (from < 0 || from >= items.length) return items;
  const target = Math.max(0, Math.min(items.length - 1, to));
  const copy = [...items];
  const [item] = copy.splice(from, 1);
  copy.splice(target, 0, item);
  return copy;
}

function without<T>(items: T[], index: number): T[] {
  return items.filter((_, i) => i !== index);
}

export function setLineText(talk: Conversation, block: number, line: number, text: string): Conversation {
  return withBlock(talk, block, (b) => ({ ...b, lines: b.lines.map((l, i) => (i === line ? { ...l, text } : l)) }));
}

/** Changing the speaker to the narrator makes the line narration, and any other speaker makes it speech. */
export function setLineSpeaker(talk: Conversation, block: number, line: number, speaker: string): Conversation {
  const kind: DialogueLine['kind'] = speaker === NARRATOR ? 'narration' : 'say';
  return withBlock(talk, block, (b) => ({ ...b, lines: b.lines.map((l, i) => (i === line ? { ...l, speaker, kind } : l)) }));
}

/** A new line at the end of a block, spoken by whoever spoke the block's last line of speech (else the conversation's character). */
export function addLine(talk: Conversation, block: number): Conversation {
  const spoken = [...(talk.blocks[block]?.lines ?? [])].reverse().find((l) => l.kind === 'say');
  const voice = spoken?.speaker ?? talk.speakers.find((s) => s.role === 'npc')?.id ?? talk.speakers[0]?.id ?? '';
  return withBlock(talk, block, (b) => ({ ...b, lines: [...b.lines, { speaker: voice, kind: 'say', text: '' }] }));
}

export function removeLine(talk: Conversation, block: number, line: number): Conversation {
  return withBlock(talk, block, (b) => ({ ...b, lines: without(b.lines, line) }));
}

export function moveLine(talk: Conversation, block: number, line: number, by: number): Conversation {
  return withBlock(talk, block, (b) => ({ ...b, lines: moved(b.lines, line, line + by) }));
}

export function setChoiceText(talk: Conversation, block: number, choice: number, text: string): Conversation {
  return withBlock(talk, block, (b) => ({ ...b, choices: b.choices.map((c, i) => (i === choice ? { ...c, text } : c)) }));
}

/** Where a choice leads: a block id, or null to end the conversation. */
export function setChoiceTarget(talk: Conversation, block: number, choice: number, next: string | null): Conversation {
  return withBlock(talk, block, (b) => ({
    ...b,
    choices: b.choices.map((c, i) => (i === choice ? { ...c, next, missing: false } : c)),
  }));
}

/** A new player choice at the end of a block that ends the conversation until it is pointed somewhere. */
export function addChoice(talk: Conversation, block: number): Conversation {
  const player = talk.speakers.find((s) => s.role === 'player')?.id ?? 'player';
  const choice: DialogueChoice = { id: null, text: '', speaker: player, when: null, effect_words: [], once: false, next: null };
  return withBlock(talk, block, (b) => ({ ...b, choices: [...b.choices, choice] }));
}

export function removeChoice(talk: Conversation, block: number, choice: number): Conversation {
  return withBlock(talk, block, (b) => ({ ...b, choices: without(b.choices, choice) }));
}

export function moveChoice(talk: Conversation, block: number, choice: number, by: number): Conversation {
  return withBlock(talk, block, (b) => ({ ...b, choices: moved(b.choices, choice, choice + by) }));
}

export function moveBlock(talk: Conversation, block: number, by: number): Conversation {
  return { ...talk, blocks: moved(talk.blocks, block, block + by) };
}

/** A new empty topic, or a response part (a node, which a choice can lead to), named by the person; null when the name is taken or empty. */
export function addBlock(talk: Conversation, kind: 'topic' | 'node', name: string): Conversation | null {
  const label = name.trim();
  const id = `${kind}:${label}`;
  if (!label || talk.blocks.some((b) => b.id === id)) return null;
  const voice = talk.speakers.find((s) => s.role === 'npc')?.id ?? '';
  const block: DialogueBlock = {
    id, label, kind, when: null, effect_words: [], quoted: false, requires: null, effects: [], variants: [],
    lines: [{ speaker: voice, kind: 'say', text: '' }],
    choices: [],
  };
  return { ...talk, blocks: [...talk.blocks, block] };
}

/** Remove a block; choices that led to it stay and show as leading nowhere until pointed elsewhere. */
export function removeBlock(talk: Conversation, block: number): Conversation {
  const gone = talk.blocks[block]?.id;
  const rest = without(talk.blocks, block).map((b) => ({
    ...b,
    choices: b.choices.map((c) => (c.next === gone ? { ...c, missing: true } : c)),
  }));
  return { ...talk, blocks: rest };
}

/** The record's data: what the page holds, less the words and flags the server derives. */
export function recordData(talk: Conversation, name: string, source: string): Record<string, unknown> {
  return {
    name,
    source,
    conversation: talk.id,
    speakers: talk.speakers.map((s) => ({ id: s.id, name: s.name, role: s.role })),
    blocks: talk.blocks.map((b) => ({
      id: b.id,
      label: b.label,
      kind: b.kind,
      quoted: b.quoted ?? false,
      requires: b.requires ?? null,
      effects: b.effects ?? [],
      lines: b.lines,
      variants: (b.variants ?? []).map((v) => ({ requires: v.requires ?? null, quoted: v.quoted ?? false, lines: v.lines })),
      choices: b.choices.map((c) => ({
        id: c.id,
        text: c.text,
        speaker: c.speaker,
        requires: c.requires ?? null,
        effects: c.effects ?? [],
        once: c.once,
        next: c.next,
      })),
    })),
  };
}

/** Whether two states of a conversation hold the same record data. */
export function sameRecord(a: Conversation, b: Conversation): boolean {
  return JSON.stringify(recordData(a, '', '')) === JSON.stringify(recordData(b, '', ''));
}
