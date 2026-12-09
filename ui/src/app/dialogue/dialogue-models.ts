/** The dialogue API's shapes (docs/dialogue.md). Everything here is read-only. */

export type SpeakerRole = 'npc' | 'player' | 'narrator';

export interface DialogueSpeaker {
  id: string;
  name: string;
  role: SpeakerRole;
  /** The headshot's URL, or null when the speaker has none. */
  portrait: string | null;
}

export interface DialogueLine {
  speaker: string;
  kind: 'say' | 'narration';
  text: string;
}

export interface DialogueVariant {
  when: string | null;
  requires?: unknown;
  quoted?: boolean;
  lines: DialogueLine[];
}

export interface DialogueChoice {
  id: string | null;
  text: string;
  speaker: string;
  when: string | null;
  effect_words: string[];
  once: boolean;
  /** A block id, or null where the conversation ends. */
  next: string | null;
  requires?: unknown;
  effects?: unknown[];
  /** The block `next` names is not in the conversation. */
  missing?: boolean;
}

export interface DialogueBlock {
  id: string;
  label: string;
  kind: 'greeting' | 'topic' | 'node';
  when: string | null;
  requires?: unknown;
  effects?: unknown[];
  quoted?: boolean;
  effect_words: string[];
  lines: DialogueLine[];
  variants: DialogueVariant[];
  choices: DialogueChoice[];
}

export interface Conversation {
  id: string;
  title: string;
  source: string;
  start: string;
  speakers: DialogueSpeaker[];
  blocks: DialogueBlock[];
  /** Present when this is a record (a copy being edited): its entity id and revision. */
  record?: { id: string; revision: number; archived: boolean };
  writable?: boolean;
}

export interface ConversationSummary {
  id: string;
  title: string;
  speaker: string | null;
  /** The speaker's headshot, or null when there is none. */
  portrait: string | null;
  /** The entity id of this conversation's record, or null when it has none. */
  record: string | null;
}

/** What writing a record to the game would change (GET .../records/{id}/game-diff). */
export interface GameDiff {
  file: string;
  changed: boolean;
  diff: string;
  sha256: string;
  revision: number;
  writable: boolean;
}

export interface GameWrite {
  file: string;
  written: boolean;
  sha256: string;
  revision: number;
}

export interface DialogueSourceListing {
  id: string;
  name: string;
  adapter: string;
  writable: boolean;
  conversations: ConversationSummary[];
}
