import { initials, leadsTo, lineViews, speakerMap } from './dialogue-model';
import { DialogueBlock, DialogueLine, DialogueSpeaker } from './dialogue-models';

const mara: DialogueSpeaker = { id: 'mara', name: 'Nora Finch', role: 'npc', portrait: '/p/mara' };
const narrator: DialogueSpeaker = { id: 'narrator', name: 'Narration', role: 'narrator', portrait: null };
const line = (speaker: string, text: string, kind: DialogueLine['kind'] = 'say'): DialogueLine => ({ speaker, kind, text });
const block = (id: string, label: string): DialogueBlock => ({
  id, label, kind: 'topic', when: null, effect_words: [], lines: [], variants: [], choices: [],
});

describe('dialogue model', () => {
  it('makes initials for a speaker with no headshot', () => {
    expect(initials('Nora Finch')).toBe('NF');
    expect(initials('Old Sign')).toBe('OS');
    expect(initials('Orin')).toBe('OR');
    expect(initials('  ')).toBe('?');
  });

  it('shows a speaker only at the start of a run of their lines', () => {
    const views = lineViews([line('mara', 'One.'), line('mara', 'Two.'), line('narrator', 'She waits.', 'narration'), line('mara', 'Three.')], speakerMap([mara, narrator]));
    expect(views.map((v) => v.first)).toEqual([true, false, true, true]);
    expect(views[0].speaker.name).toBe('Nora Finch');
  });

  it('names an unknown speaker by its id instead of failing', () => {
    expect(lineViews([line('ghost', 'Boo.')], speakerMap([mara]))[0].speaker).toEqual({ id: 'ghost', name: 'ghost', role: 'npc', portrait: null });
  });

  it('says where a choice leads, or that it ends', () => {
    const blocks = [block('greeting', 'Greeting'), block('node:a', 'a')];
    expect(leadsTo(blocks, 'node:a')).toBe('a');
    expect(leadsTo(blocks, null)).toBeNull();
    expect(leadsTo(blocks, 'node:gone')).toBeNull();
  });
});
