import { Component, computed, effect, inject, signal } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { Thumb } from '../pictures/thumb';
import { formatTime } from '../run-view-format';
import { WorldApi, toWorldError } from '../world/world-api';
import { WorldProjectService } from '../world/world-project.service';
import { InboxItem, InboxResponse, VERDICT_WORDS, WaitingRecord, approvalWords, isNew, shown, took } from './inbox-model';

const LAST_SEEN = 'inbox-last-seen';

const WORDS = {
  title: 'Inbox',
  intro: 'What finished, newest first: the Studio’s own runs and, when the machine config names a results feed, the overnight jobs.',
  finished: 'Finished',
  waiting: 'Waiting for a choice',
  attention: 'Only what needs a look',
  loading: 'Loading…',
  empty: 'Nothing has finished yet.',
  noFeed: 'No results feed is set, so only the Studio’s own runs are listed. Name one as results_feed in the machine config (server/docs/configuration.md).',
  unreadable: 'The results feed is set but cannot be read.',
  isNew: 'New',
  open: 'Open the run',
  again: 'Again',
  againFailed: 'Could not start again:',
  approve: 'Approve',
  reject: 'Reject',
  note: 'Note (optional)',
  noProject: 'Pick a project to see its records waiting for a choice.',
  nothingWaiting: 'Every record has a choice.',
  candidates: (n: number) => (n === 0 ? 'No candidates yet' : n === 1 ? '1 candidate' : `${n} candidates`),
};

/** What finished, with its picture and verdict, and the records still waiting for a person's choice. */
@Component({
  selector: 'app-inbox-page',
  imports: [RouterLink, Thumb],
  styleUrls: ['../world/world-pages.scss', './inbox-page.scss'],
  templateUrl: './inbox-page.html',
})
export class InboxPage {
  readonly w = WORDS;
  readonly verdictWords = VERDICT_WORDS;
  readonly took = took;
  readonly approvalWords = approvalWords;
  readonly formatTime = formatTime;
  private readonly api = inject(WorldApi);
  private readonly world = inject(WorldProjectService);

  readonly tab = signal<'finished' | 'waiting'>('finished');
  readonly onlyAttention = signal(false);
  readonly loaded = signal<InboxResponse | null>(null);
  readonly error = signal<string | null>(null);
  readonly waiting = signal<WaitingRecord[] | null>(null);
  /** The note being typed per feed row, and the row being written. */
  readonly notes = signal<Record<string, string>>({});
  readonly deciding = signal<string | null>(null);
  readonly slug = this.world.slug;
  private readonly router = inject(Router);

  /** Again on a Studio row: open the record that run was made for, with Generate filled in from that run's recipe. */
  async again(item: InboxItem): Promise<void> {
    const slug = this.slug();
    if (!slug || !item.run) return;
    try {
      const view = await firstValueFrom(this.api.job(slug, item.run));
      const kind = view.job.recipe?.content_snapshot?.kind;
      if (!kind) throw new Error('This run does not say which record it was made for.');
      await this.router.navigate(['/world', kind, view.job.entity_id], { queryParams: { again: item.run } });
    } catch (err) {
      this.error.set(`${this.w.againFailed} ${toWorldError(err).message}`);
    }
  }
  /** When the person last opened the Inbox, read before this visit is recorded. */
  readonly lastSeen = signal<string | null>(localStorage.getItem(LAST_SEEN));

  readonly rows = computed(() => shown(this.loaded()?.items ?? [], this.onlyAttention()));
  readonly newCount = computed(() => (this.loaded()?.items ?? []).filter((i) => isNew(i, this.lastSeen())).length);

  constructor() {
    void this.load();
    effect(() => {
      const slug = this.world.slug();
      this.waiting.set(null);
      if (slug) void this.loadWaiting(slug);
    });
  }

  isNew(item: InboxItem): boolean {
    return isNew(item, this.lastSeen());
  }

  setNote(id: string, text: string): void {
    this.notes.update((n) => ({ ...n, [id]: text }));
  }

  /** Approve or Reject a feed row: the Studio writes the mark under the configured person's name. */
  async decide(item: InboxItem, decision: 'approve' | 'reject'): Promise<void> {
    this.deciding.set(item.id);
    this.error.set(null);
    try {
      const approval = await firstValueFrom(this.api.decide(item.id.replace(/^feed:/, ''), decision, this.notes()[item.id] ?? ''));
      this.loaded.update((r) => (r ? { ...r, items: r.items.map((i) => (i.id === item.id ? { ...i, approval } : i)) } : r));
    } catch (err) {
      this.error.set(toWorldError(err).message);
    } finally {
      this.deciding.set(null);
    }
  }

  private async load(): Promise<void> {
    try {
      this.loaded.set(await firstValueFrom(this.api.inbox()));
      localStorage.setItem(LAST_SEEN, new Date().toISOString());
    } catch (err) {
      this.error.set(err instanceof Error ? err.message : String(err));
    }
  }

  private async loadWaiting(slug: string): Promise<void> {
    try {
      this.waiting.set(await firstValueFrom(this.api.waiting(slug)));
    } catch (err) {
      this.error.set(err instanceof Error ? err.message : String(err));
    }
  }
}
