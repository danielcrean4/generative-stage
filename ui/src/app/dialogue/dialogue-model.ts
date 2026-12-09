import { DialogueBlock, DialogueLine, DialogueSpeaker } from './dialogue-models';

/** A line as the page draws it: whether it opens a run of one speaker (the headshot shows there only). */
export interface LineView {
  line: DialogueLine;
  speaker: DialogueSpeaker;
  first: boolean;
}

export { initialsOf as initials } from '../pictures/thumb';

const FALLBACK = (id: string): DialogueSpeaker => ({ id, name: id, role: 'npc', portrait: null });

/** Lines with their speakers; a line by the same speaker as the one before carries no headshot of its own. */
export function lineViews(lines: DialogueLine[], speakers: Map<string, DialogueSpeaker>): LineView[] {
  let before: string | null = null;
  return lines.map((line) => {
    const view = { line, speaker: speakers.get(line.speaker) ?? FALLBACK(line.speaker), first: before !== line.speaker };
    before = line.speaker;
    return view;
  });
}

export function speakerMap(speakers: DialogueSpeaker[]): Map<string, DialogueSpeaker> {
  return new Map(speakers.map((s) => [s.id, s]));
}

/** The block a choice leads to, for its "leads to" link: the block's label, or null where the conversation ends. */
export function leadsTo(blocks: DialogueBlock[], next: string | null): string | null {
  return next === null ? null : (blocks.find((b) => b.id === next)?.label ?? null);
}
