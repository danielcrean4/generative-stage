import { Component, computed, effect, inject, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { WorldApi } from '../world/world-api';
import { WorldGate } from '../world/world-gate';
import { WorldProjectService } from '../world/world-project.service';
import { ADAPTERS, CopyChange, GameSource, SourceDraft, changeWords, draftOf, rawSource } from './game-models';
import { GameStatusService } from './game-status.service';

const WORDS = {
  title: 'Game folder',
  intro: "The game is the source of truth. Dialogue is read from the game's own files, live. A copy you open to edit is a record in this project; a re-import brings a copy back in line with the game's file, as a new revision, so the old one stays in its history.",
  none: 'No game folder yet. Add one to read its dialogue.',
  add: 'Add a game folder',
  edit: 'Edit',
  remove: 'Remove',
  save: 'Save',
  cancel: 'Cancel',
  id: 'Id',
  name: 'Name',
  adapter: 'Format',
  root: 'Game folder (absolute path)',
  speakers: 'Speakers file',
  dialogue: 'Dialogue folder',
  portraits: 'Headshots folder (optional)',
  writable: 'Allow writing edited conversations back to the game, after reading the diff',
  commit: 'Commit',
  noGit: 'Not a git folder',
  newest: 'Newest change in the dialogue folder',
  copies: (total: number, behind: number) => {
    const noun = total === 1 ? '1 copy' : `${total} copies`;
    return total === 0 ? 'No copies yet' : behind === 0 ? `${noun}, all match the game` : `${noun}, ${behind} behind the game`;
  },
  check: 'Check for changes',
  checking: 'Checking…',
  nothing: 'Every copy matches the game.',
  apply: 'Re-import the ticked copies',
  edited: 'You edited this copy. Re-importing replaces your edits with the game (they stay in its history).',
  removeConfirm: 'Remove this game folder from the project? Your copies stay; the game folder is not touched.',
  applied: (n: number) => `Re-imported ${n} ${n === 1 ? 'copy' : 'copies'} as new revisions.`,
};

/** Where the game data is, how far the copies have drifted from it, and a re-import that shows what changes before it applies. */
@Component({
  selector: 'app-game-page',
  imports: [WorldGate],
  styleUrls: ['../world/world-pages.scss', './game-page.scss'],
  templateUrl: './game-page.html',
})
export class GamePage {
  readonly w = WORDS;
  readonly adapters = ADAPTERS;
  readonly changeWords = changeWords;
  private readonly api = inject(WorldApi);
  private readonly world = inject(WorldProjectService);
  private readonly game = inject(GameStatusService);

  readonly sources = computed<GameSource[]>(() => this.game.status()?.sources ?? []);
  /** The form: null when closed; `original` is the id being edited, null for a new one. */
  readonly form = signal<{ draft: SourceDraft; original: string | null } | null>(null);
  readonly error = signal<string | null>(null);
  readonly note = signal<string | null>(null);
  readonly busy = signal(false);
  /** The preview of a re-import, by source id, and the copies ticked in it. */
  readonly previews = signal<Record<string, CopyChange[]>>({});
  readonly ticked = signal<Set<string>>(new Set());

  constructor() {
    effect(() => {
      this.world.slug();
      this.form.set(null);
      this.previews.set({});
    });
  }

  openNew(): void {
    this.form.set({ original: null, draft: { id: '', name: '', adapter: ADAPTERS[0], root: '', speakers: '', dialogue: '', portraits: '', writable: false } });
  }

  openEdit(source: GameSource): void {
    this.form.set({ original: source.id, draft: draftOf(source) });
  }

  field(key: keyof SourceDraft, value: string | boolean): void {
    const form = this.form();
    if (form) this.form.set({ ...form, draft: { ...form.draft, [key]: value } });
  }

  async save(): Promise<void> {
    const form = this.form();
    if (!form) return;
    const others = this.sources().filter((s) => s.id !== form.original).map((s) => rawSource(draftOf(s)));
    await this.send([...others, rawSource(form.draft)], () => this.form.set(null));
  }

  async remove(source: GameSource): Promise<void> {
    if (!confirm(this.w.removeConfirm)) return;
    await this.send(this.sources().filter((s) => s.id !== source.id).map((s) => rawSource(draftOf(s))));
  }

  async check(source: GameSource): Promise<void> {
    const slug = this.world.slug();
    if (!slug) return;
    await this.run(async () => {
      const preview = await firstValueFrom(this.api.reimport(slug, source.id));
      this.previews.update((p) => ({ ...p, [source.id]: preview.changes }));
      this.ticked.set(new Set(preview.changes.filter((c) => c.state === 'changed' && !c.edited).map((c) => c.record)));
    });
  }

  tick(record: string): void {
    this.ticked.update((t) => {
      const next = new Set(t);
      if (!next.delete(record)) next.add(record);
      return next;
    });
  }

  async apply(source: GameSource): Promise<void> {
    const slug = this.world.slug();
    const records = [...this.ticked()];
    if (!slug || !records.length) return;
    await this.run(async () => {
      const done = await firstValueFrom(this.api.reimport(slug, source.id, records));
      this.previews.update((p) => ({ ...p, [source.id]: done.changes }));
      this.ticked.set(new Set());
      this.note.set(this.w.applied(records.length));
      await this.game.refresh(slug);
    });
  }

  changed(source: GameSource): CopyChange[] {
    return (this.previews()[source.id] ?? []).filter((c) => c.state !== 'same');
  }

  private async send(list: Record<string, unknown>[], after?: () => void): Promise<void> {
    const slug = this.world.slug();
    if (!slug) return;
    await this.run(async () => {
      this.game.set(await firstValueFrom(this.api.saveGameSources(slug, list)));
      after?.();
    });
  }

  private async run(work: () => Promise<void>): Promise<void> {
    this.error.set(null);
    this.note.set(null);
    this.busy.set(true);
    try {
      await work();
    } catch (err) {
      this.error.set(err instanceof Error ? err.message : String(err));
    }
    this.busy.set(false);
  }
}
