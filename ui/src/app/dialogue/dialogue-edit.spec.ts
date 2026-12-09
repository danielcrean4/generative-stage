import { addBlock, addChoice, addLine, moveBlock, moveChoice, moveLine, moved, recordData, removeBlock, removeChoice, removeLine, sameRecord, setChoiceTarget, setChoiceText, setLineSpeaker, setLineText } from './dialogue-edit';
import { Conversation, DialogueBlock } from './dialogue-models';

const line = (speaker: string, text: string, kind: 'say' | 'narration' = 'say') => ({ speaker, kind, text });
const block = (id: string, extra: Partial<DialogueBlock> = {}): DialogueBlock => ({
  id, label: id.split(':').pop()!, kind: id === 'greeting' ? 'greeting' : 'topic', when: null, effect_words: [], lines: [line('mara', 'Hello.')], variants: [], choices: [], ...extra,
});
const talk = (): Conversation => ({
  id: 'mara', title: 'Mara', source: 'shop', start: 'greeting',
  speakers: [
    { id: 'mara', name: 'Mara', role: 'npc', portrait: '/p' },
    { id: 'narrator', name: 'Narration', role: 'narrator', portrait: null },
    { id: 'player', name: 'You', role: 'player', portrait: null },
  ],
  blocks: [
    block('greeting', { lines: [line('mara', 'One.'), line('mara', 'Two.'), line('narrator', 'Three.', 'narration')] }),
    block('topic:a', { choices: [{ id: null, text: 'Yes', speaker: 'player', when: null, effect_words: [], once: false, next: 'node:n' }, { id: null, text: 'No', speaker: 'player', when: null, effect_words: [], once: false, next: null }] }),
    block('node:n', { kind: 'node' }),
  ],
});

describe('dialogue edits', () => {
  it('moves an item and clamps at the ends', () => {
    expect(moved([1, 2, 3], 0, 1)).toEqual([2, 1, 3]);
    expect(moved([1, 2, 3], 2, 5)).toEqual([1, 2, 3]);
    expect(moved([1, 2, 3], 1, -4)).toEqual([2, 1, 3]);
    expect(moved([1, 2, 3], 9, 0)).toEqual([1, 2, 3]);
  });

  it('edits a line and leaves the original untouched', () => {
    const before = talk();
    const after = setLineText(before, 0, 1, 'Second.');
    expect(after.blocks[0].lines[1].text).toBe('Second.');
    expect(before.blocks[0].lines[1].text).toBe('Two.');
  });

  it('makes a line narration when the narrator speaks it, and speech otherwise', () => {
    const narrated = setLineSpeaker(talk(), 0, 0, 'narrator');
    expect(narrated.blocks[0].lines[0]).toEqual(line('narrator', 'One.', 'narration'));
    expect(setLineSpeaker(narrated, 0, 0, 'mara').blocks[0].lines[0].kind).toBe('say');
  });

  it('adds a line by whoever last spoke in the block, removes and reorders lines', () => {
    const added = addLine(talk(), 0);
    expect(added.blocks[0].lines[3]).toEqual(line('mara', ''));
    expect(addLine(talk(), 2).blocks[2].lines[1]).toEqual(line('mara', ''));
    expect(removeLine(talk(), 0, 0).blocks[0].lines.map((l) => l.text)).toEqual(['Two.', 'Three.']);
    expect(moveLine(talk(), 0, 0, 1).blocks[0].lines.map((l) => l.text)).toEqual(['Two.', 'One.', 'Three.']);
  });

  it('adds a choice that ends the conversation, then points it, edits it, moves it and removes it', () => {
    let t = addChoice(talk(), 2);
    expect(t.blocks[2].choices).toEqual([{ id: null, text: '', speaker: 'player', when: null, effect_words: [], once: false, next: null }]);
    t = setChoiceText(t, 2, 0, 'Maybe');
    t = setChoiceTarget(t, 2, 0, 'node:n');
    expect(t.blocks[2].choices[0]).toMatchObject({ text: 'Maybe', next: 'node:n' });
    expect(moveChoice(talk(), 1, 0, 1).blocks[1].choices.map((c) => c.text)).toEqual(['No', 'Yes']);
    expect(removeChoice(talk(), 1, 0).blocks[1].choices.map((c) => c.text)).toEqual(['No']);
  });

  it('adds a named block once, refuses an empty or taken name, and moves blocks', () => {
    const added = addBlock(talk(), 'node', ' later ')!;
    expect(added.blocks[3]).toMatchObject({ id: 'node:later', label: 'later', kind: 'node' });
    expect(addBlock(added, 'node', 'later')).toBeNull();
    expect(addBlock(talk(), 'topic', '  ')).toBeNull();
    expect(moveBlock(talk(), 1, -1).blocks.map((b) => b.id)).toEqual(['topic:a', 'greeting', 'node:n']);
  });

  it('removing a block leaves the choices that led to it flagged, not deleted', () => {
    const t = removeBlock(talk(), 2);
    expect(t.blocks.map((b) => b.id)).toEqual(['greeting', 'topic:a']);
    expect(t.blocks[1].choices[0]).toMatchObject({ next: 'node:n', missing: true });
  });

  it('keeps only record data when saving, and tells a changed conversation from an unchanged one', () => {
    const data = recordData(talk(), 'Mara', 'shop') as { blocks: { choices: object[] }[]; speakers: object[] };
    expect(Object.keys(data.speakers[0])).toEqual(['id', 'name', 'role']);
    expect(Object.keys(data.blocks[1].choices[0])).toEqual(['id', 'text', 'speaker', 'requires', 'effects', 'once', 'next']);
    expect(sameRecord(talk(), talk())).toBe(true);
    expect(sameRecord(talk(), setLineText(talk(), 0, 0, 'x'))).toBe(false);
  });
});
