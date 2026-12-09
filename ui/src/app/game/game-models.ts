/** The game folder: what GET .../game and POST .../game/reimport answer (docs/game.md). */

export interface GameSource {
  id: string;
  name: string;
  adapter: string;
  root: string;
  writable: boolean;
  speakers: string;
  dialogue: string;
  portraits: string | null;
  commit: string | null;
  dirty: boolean | null;
  newest_change: string | null;
  copies: { total: number; behind: number };
}

export interface GameStatus {
  read_at: string;
  sources: GameSource[];
}

/** What a source looks like in the project file: the form edits these and PUT sends them back. */
export interface SourceDraft {
  id: string;
  name: string;
  adapter: string;
  root: string;
  speakers: string;
  dialogue: string;
  portraits: string;
  writable: boolean;
}

export interface CopyChange {
  record: string;
  conversation: string;
  title: string;
  revision: number;
  edited: boolean;
  updated_at: string;
  state: 'same' | 'changed' | 'removed' | 'unreadable';
  blocks: { added?: string[]; removed?: string[]; changed?: string[] };
  problem?: string;
}

export interface Reimport {
  source: string;
  applied: boolean;
  changes: CopyChange[];
}

export const ADAPTERS = ['topic-tree'];

export function draftOf(source: GameSource): SourceDraft {
  return {
    id: source.id,
    name: source.name,
    adapter: source.adapter,
    root: source.root,
    speakers: source.speakers,
    dialogue: source.dialogue,
    portraits: source.portraits ?? '',
    writable: source.writable,
  };
}

/** The project file's object for a draft: an empty headshot folder is left out. */
export function rawSource(draft: SourceDraft): Record<string, unknown> {
  const { portraits, ...rest } = draft;
  return portraits.trim() ? { ...rest, portraits: portraits.trim() } : rest;
}

export function copiesBehind(status: GameStatus | null): number {
  return (status?.sources ?? []).reduce((n, s) => n + s.copies.behind, 0);
}

/** The line every page shows under the toolbar; null when the project has no game folder. */
export function gameLine(status: GameStatus | null): { text: string; behind: number } | null {
  const first = status?.sources[0];
  if (!status || !first) return null;
  const where = first.commit ? `${first.root} at ${first.commit}${first.dirty ? ' (with changes)' : ''}` : first.root;
  const more = status.sources.length > 1 ? ` and ${status.sources.length - 1} more` : '';
  return { text: `Game data read live from ${where}${more}`, behind: copiesBehind(status) };
}

/** A change in plain words: "3 parts changed, 1 added". */
export function changeWords(change: CopyChange): string {
  if (change.state === 'removed') return "The game's file is gone";
  if (change.state === 'unreadable') return change.problem ?? "The game's file cannot be read";
  const parts: string[] = [];
  const n = (list?: string[]): number => list?.length ?? 0;
  if (n(change.blocks.changed)) parts.push(`${n(change.blocks.changed)} changed`);
  if (n(change.blocks.added)) parts.push(`${n(change.blocks.added)} added`);
  if (n(change.blocks.removed)) parts.push(`${n(change.blocks.removed)} removed`);
  return parts.length ? `Parts: ${parts.join(', ')}` : 'Speakers or title changed';
}
