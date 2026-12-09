import { Component, computed, effect, inject, signal, untracked } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { combineLatest, map } from 'rxjs';
import { Thumb } from '../pictures/thumb';
import { comparableJobs, comparePairs, CompareTile, isChosenTile, rowsOf } from './compare-model';
import { ProfileData } from './profile-data';
import { shortId, slotLabel } from './profile-model';
import { WorldApi } from './world-api';
import { WorldGate } from './world-gate';
import { WorldProjectService } from './world-project.service';

/** Every word on this screen. */
const WORDS = {
  title: 'Compare candidates',
  back: 'Back to the record',
  help: 'Every file of a run, one column per attempt. Click a tile to choose it.',
  run: 'Run',
  none: 'No run of this record has made a picture or a 3D file yet.',
  loading: 'Loading…',
  chosen: 'Chosen',
  attempt: (id: string, n: number) => (id ? `Attempt ${n}` : 'Files'),
  choose: (name: string, slot: string, chosen: boolean) => (chosen ? `${name}, chosen as ${slot}` : `Choose ${name} as ${slot}`),
  noGate: 'No gate report',
  verdict: { pass: 'Pass', review: 'Needs review', fail: 'Fail' } as Record<string, string>,
};

/**
 * A contact sheet of one run's candidates (#57): every picture and 3D file side by side with its gate verdict and the
 * reason, an attempt's files in one column, and a click chooses a tile, which is the same action as Use this on the profile.
 */
@Component({
  selector: 'app-compare-page',
  imports: [RouterLink, Thumb, WorldGate],
  templateUrl: './compare-page.html',
  styleUrl: './compare-page.scss',
})
export class ComparePage {
  readonly w = WORDS;
  readonly world = inject(WorldProjectService);
  private readonly api = inject(WorldApi);
  private readonly route = inject(ActivatedRoute);

  private readonly params = toSignal(
    combineLatest([this.route.paramMap, this.route.queryParamMap]).pipe(map(([p, q]) => ({ kind: p.get('kind'), id: p.get('id'), run: q.get('run') }))),
    { initialValue: { kind: null as string | null, id: null as string | null, run: null as string | null } },
  );

  readonly kind = computed(() => this.params().kind);
  readonly id = computed(() => this.params().id);
  readonly data = signal<ProfileData | null>(null);
  /** The run picked in the list; the query's, else the newest that made something. */
  private readonly picked = signal<string | null>(null);
  readonly choosing = signal<string | null>(null);
  readonly error = signal<string | null>(null);

  readonly jobs = computed(() => comparableJobs(this.data()?.jobs() ?? []));
  readonly job = computed(() => {
    const jobs = this.jobs();
    const want = this.picked() ?? this.params().run;
    return jobs.find((j) => j.job.id === want) ?? jobs[0] ?? null;
  });
  readonly pairs = computed(() => {
    const job = this.job();
    return job ? comparePairs(job) : [];
  });
  readonly rows = computed(() => rowsOf(this.pairs()));
  readonly shortId = shortId;

  constructor() {
    effect(() => {
      const slug = this.world.slug();
      const id = this.id();
      untracked(() => {
        this.picked.set(null);
        if (!slug || !id) {
          this.data.set(null);
          return;
        }
        const data = new ProfileData(this.api, slug, id);
        this.data.set(data);
        void data.loadAll();
      });
    });
  }

  pick(run: string): void {
    this.picked.set(run);
  }

  url(tile: CompareTile): string {
    return this.api.candidateFileUrl(this.world.slug()!, this.id()!, tile.runId, tile.candidate);
  }

  isChosen(tile: CompareTile): boolean {
    return isChosenTile(tile, this.data()?.chosen() ?? {});
  }

  slotName(tile: CompareTile): string {
    return slotLabel(tile.slot);
  }

  async choose(tile: CompareTile): Promise<void> {
    const data = this.data();
    if (!data || this.isChosen(tile)) return;
    this.choosing.set(tile.candidate);
    this.error.set(null);
    const problem = await data.choose(tile.runId, tile.candidate, tile.slot);
    this.choosing.set(null);
    if (problem) this.error.set(problem);
  }
}
