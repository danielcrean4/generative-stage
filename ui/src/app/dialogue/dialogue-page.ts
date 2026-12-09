import { Component, computed, effect, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { firstValueFrom, map } from 'rxjs';
import { WorldApi } from '../world/world-api';
import { WorldGate } from '../world/world-gate';
import { WorldProjectService } from '../world/world-project.service';
import { WorldApiError } from '../world/world-models';
import * as edit from './dialogue-edit';
import { Thumb } from '../pictures/thumb';
import { initials, leadsTo, lineViews, speakerMap } from './dialogue-model';
import { Conversation, DialogueBlock, DialogueSourceListing, DialogueSpeaker, GameDiff } from './dialogue-models';

const WORDS = {
  title: 'Dialogue',
  intro: 'Conversations read from the project\'s game data, each line beside its speaker\'s headshot. Open a copy to edit it; the game\'s file changes only when you write it, after reading the diff.',
  loading: 'Loading…',
  none: 'This project has no dialogue source. Add one under dialogue_sources in its project file (docs/dialogue.md).',
  pick: 'Pick a conversation.',
  empty: 'This conversation has no lines.',
  when: 'When',
  effects: 'Does',
  once: 'Once',
  ends: 'Ends the conversation',
  leads: 'Leads to',
  missing: 'Leads to a part that is not in this conversation',
  otherwise: 'Otherwise',
  noHeadshot: 'No headshot',
  editCopy: 'Edit a copy',
  openCopy: 'Open the copy',
  gameView: 'Back to the game\'s version',
  copyOf: 'Your copy. The game\'s file is unchanged.',
  save: 'Save',
  saved: (n: number) => `Saved as revision ${n}`,
  unsaved: 'Unsaved changes',
  history: 'History',
  writeToGame: 'Write to game…',
  addLine: 'Add a line',
  addChoice: 'Add a choice',
  addTopic: 'Add a topic',
  addResponse: 'Add a response',
  newName: 'Name',
  up: 'Move up',
  down: 'Move down',
  remove: 'Remove',
  end: 'Ends the conversation',
  speaker: 'Speaker',
  line: 'Line',
  reply: 'Reply',
  leadsTo: 'Leads to',
  diffTitle: 'What would change in the game\'s file',
  noChange: 'The game\'s file already says this.',
  readOnly: 'This source is read-only. Set "writable": true in the project file to write to it.',
  confirm: 'Write this to the game',
  cancel: 'Close',
  wrote: (file: string) => `Written to ${file}. The game's own history keeps the old version.`,
  unsavedFirst: 'Save your changes first; the diff is of the saved copy.',
  taken: 'That name is taken, or empty.',
  copyFailed: 'The copy could not be made, so the conversation is unchanged. Check the project and try again.',
};

/** One conversation as a chat, top to bottom: the speaker's headshot beside each bubble, the player's replies on the right. A copy can be edited in place. */
@Component({
  selector: 'app-dialogue-page',
  imports: [WorldGate, RouterLink, Thumb],
  styleUrls: ['../world/world-pages.scss', './dialogue-page.scss', './dialogue-edit.scss'],
  templateUrl: './dialogue-page.html',
})
export class DialoguePage {
  readonly w = WORDS;
  readonly initials = initials;
  private readonly api = inject(WorldApi);
  private readonly world = inject(WorldProjectService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);

  readonly query = toSignal(
    this.route.queryParamMap.pipe(map((q) => ({ source: q.get('source'), id: q.get('c'), record: q.get('record') }))),
    { initialValue: { source: null, id: null, record: null } as { source: string | null; id: string | null; record: string | null } },
  );
  readonly status = signal<'loading' | 'ready'>('loading');
  readonly error = signal<string | null>(null);
  readonly sources = signal<DialogueSourceListing[]>([]);
  /** The conversation as the server sent it: the game's version, or the record as saved. */
  readonly loaded = signal<Conversation | null>(null);
  /** The conversation as shown: the loaded one, and in a record, with the person's edits. */
  readonly conversation = signal<Conversation | null>(null);
  readonly source = computed(() => this.sources().find((s) => s.id === this.query().source) ?? this.sources()[0] ?? null);
  readonly editing = computed(() => !!this.conversation()?.record);
  readonly dirty = computed(() => {
    const now = this.conversation();
    const was = this.loaded();
    return !!now && !!was && !edit.sameRecord(now, was);
  });
  readonly summary = computed(() => this.source()?.conversations.find((c) => c.id === (this.conversation()?.id ?? this.query().id)) ?? null);
  readonly speakers = computed(() => speakerMap(this.conversation()?.speakers ?? []));
  readonly saveNote = signal<string | null>(null);
  readonly saveError = signal<string | null>(null);
  readonly diff = signal<GameDiff | null>(null);
  readonly diffError = signal<string | null>(null);
  readonly written = signal<string | null>(null);
  readonly adding = signal<'topic' | 'node' | null>(null);
  readonly addError = signal(false);
  readonly blocks = computed(() => {
    const talk = this.conversation();
    if (!talk) return [];
    return talk.blocks.map((block) => ({
      block,
      lines: lineViews(block.lines, this.speakers()),
      variants: (block.variants ?? []).map((v) => ({ when: v.when, lines: lineViews(v.lines, this.speakers()) })),
      choices: block.choices.map((choice) => ({
        choice,
        speaker: this.speakers().get(choice.speaker) ?? ({ id: choice.speaker, name: 'You', role: 'player', portrait: null } as DialogueSpeaker),
        leads: leadsTo(talk.blocks, choice.next),
      })),
    }));
  });
  /** Blocks a choice can lead to: the response parts (nodes). */
  readonly targets = computed(() => (this.conversation()?.blocks ?? []).filter((b) => b.kind === 'node'));
  private loadedFor: string | null = null; // the project the source list was read for

  constructor() {
    effect(() => {
      const slug = this.world.slug();
      if (slug && this.world.catalogStatus() === 'ready') void this.load(slug, this.query());
    });
  }

  open(id: string): void {
    void this.router.navigate([], { queryParams: { source: this.source()?.id, c: id, record: null } });
  }

  anchor(block: DialogueBlock): string {
    return `block-${block.id.replace(/[^A-Za-z0-9_-]/g, '_')}`;
  }

  jump(next: string): void {
    document.getElementById(this.anchor({ id: next } as DialogueBlock))?.scrollIntoView({ block: 'start', behavior: 'smooth' });
  }

  /** Change the working copy of a record; every edit goes through the functions in dialogue-edit.ts. */
  change(next: Conversation | null): void {
    if (next) {
      this.conversation.set(next);
      this.saveNote.set(null);
      this.saveError.set(null);
      this.written.set(null);
    }
  }

  text(event: Event): string {
    return (event.target as HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement).value;
  }

  setNext(bi: number, ci: number, value: string): void {
    this.change(edit.setChoiceTarget(this.conversation()!, bi, ci, value === '' ? null : value));
  }

  startAdding(kind: 'topic' | 'node' | null): void {
    this.adding.set(kind);
    this.addError.set(false);
  }

  confirmAdding(name: string): void {
    const kind = this.adding();
    const next = kind ? edit.addBlock(this.conversation()!, kind, name) : null;
    if (!next) {
      this.addError.set(true);
      return;
    }
    this.change(next);
    this.startAdding(null);
  }

  readonly ops = edit;

  async editCopy(): Promise<void> {
    const slug = this.world.slug();
    const source = this.source();
    const id = this.conversation()?.id;
    if (!slug || !source || !id) return;
    this.error.set(null);
    try {
      const record = await firstValueFrom(this.api.importConversation(slug, source.id, id));
      this.loadedFor = null; // the source list now names the record
      await this.router.navigate([], { queryParams: { source: source.id, c: id, record: record.id } });
    } catch (err) {
      this.error.set(`${WORDS.copyFailed} (${err instanceof Error ? err.message : String(err)})`);
    }
  }

  async save(): Promise<void> {
    const slug = this.world.slug();
    const talk = this.conversation();
    if (!slug || !talk?.record || !this.source()) return;
    this.saveError.set(null);
    try {
      const entity = await firstValueFrom(this.api.updateEntity(slug, talk.record.id, talk.record.revision, edit.recordData(talk, talk.title, this.source()!.id) as never));
      const fresh = await firstValueFrom(this.api.dialogueRecord(slug, talk.record.id));
      this.loaded.set(fresh);
      this.conversation.set(fresh);
      this.saveNote.set(WORDS.saved(entity.revision));
      this.diff.set(null);
    } catch (err) {
      this.saveError.set(err instanceof WorldApiError ? `${err.message}` : err instanceof Error ? err.message : String(err));
    }
  }

  async openDiff(): Promise<void> {
    const slug = this.world.slug();
    const id = this.conversation()?.record?.id;
    if (!slug || !id) return;
    this.diffError.set(null);
    this.written.set(null);
    try {
      this.diff.set(await firstValueFrom(this.api.gameDiff(slug, id)));
      setTimeout(() => document.querySelector('[data-testid="dialogue-diff"]')?.scrollIntoView({ block: 'start' }));
    } catch (err) {
      this.diff.set(null);
      this.diffError.set(err instanceof Error ? err.message : String(err));
    }
  }

  async confirmWrite(): Promise<void> {
    const slug = this.world.slug();
    const id = this.conversation()?.record?.id;
    const diff = this.diff();
    if (!slug || !id || !diff) return;
    this.diffError.set(null);
    try {
      const done = await firstValueFrom(this.api.writeToGame(slug, id, diff.revision, diff.sha256));
      this.written.set(WORDS.wrote(done.file));
      this.diff.set(null);
    } catch (err) {
      this.diffError.set(err instanceof Error ? err.message : String(err));
    }
  }

  closeDiff(): void {
    this.diff.set(null);
    this.diffError.set(null);
  }

  /** One line of a diff, classed for its colour. */
  diffLines(): { text: string; kind: 'add' | 'del' | 'hunk' | 'ctx' }[] {
    return (this.diff()?.diff ?? '').split('\n').filter((t, i, all) => t !== '' || i < all.length - 1).map((text) => ({
      text,
      kind: text.startsWith('+++') || text.startsWith('---') || text.startsWith('@@') ? 'hunk' : text.startsWith('+') ? 'add' : text.startsWith('-') ? 'del' : 'ctx',
    }));
  }

  private async load(slug: string, query: { source: string | null; id: string | null; record: string | null }): Promise<void> {
    this.status.set('loading');
    this.error.set(null);
    this.closeDiff();
    try {
      if (this.loadedFor !== slug) {
        this.sources.set(await firstValueFrom(this.api.dialogueSources(slug)));
        this.loadedFor = slug;
      }
      const source = this.source();
      let talk: Conversation | null = null;
      if (query.record) {
        talk = await firstValueFrom(this.api.dialogueRecord(slug, query.record));
      } else {
        const id = query.id ?? source?.conversations[0]?.id ?? null;
        talk = source && id ? await firstValueFrom(this.api.conversation(slug, source.id, id)) : null;
      }
      this.loaded.set(talk);
      this.conversation.set(talk);
      this.saveNote.set(null);
      this.saveError.set(null);
    } catch (err) {
      this.error.set(err instanceof Error ? err.message : String(err));
    }
    this.status.set('ready');
  }
}
