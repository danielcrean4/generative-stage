import { signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { toWorldError, WorldApi } from './world-api';
import { Approval, AttachedRun, Choice, JobView, Revision } from './world-models';

/**
 * What the profile page reads about one entity besides its fields: the choice per slot, every
 * choice, the attached runs, the jobs with their candidates and the revisions. Each list is a
 * signal; `loadAll` reads them together and `loadRevisions` reads that list alone (after a save).
 */
export class ProfileData {
  readonly chosen = signal<Record<string, Choice>>({});
  readonly choices = signal<Choice[]>([]);
  /** Where each chosen slot's file stands: approved, rejected, installed (docs/approval.md). */
  readonly approvals = signal<Record<string, Approval>>({});
  readonly runs = signal<AttachedRun[]>([]);
  readonly jobs = signal<JobView[]>([]);
  readonly revisions = signal<Revision[]>([]);
  readonly loaded = signal(false);
  readonly error = signal<string | null>(null);

  constructor(
    private readonly api: WorldApi,
    readonly slug: string,
    readonly entityId: string,
  ) {}

  async loadAll(): Promise<void> {
    this.error.set(null);
    try {
      const [chosen, choices, runs, jobs, revisions] = await Promise.all([
        firstValueFrom(this.api.chosen(this.slug, this.entityId)),
        firstValueFrom(this.api.choices(this.slug, this.entityId)),
        firstValueFrom(this.api.runs(this.slug, this.entityId)),
        firstValueFrom(this.api.jobs(this.slug, this.entityId)),
        firstValueFrom(this.api.revisions(this.slug, this.entityId)),
      ]);
      this.chosen.set(chosen);
      await this.loadApprovals(chosen);
      this.choices.set(choices);
      this.runs.set(runs);
      this.jobs.set(jobs);
      this.revisions.set(revisions);
      this.loaded.set(true);
    } catch (err) {
      this.error.set(toWorldError(err).message);
    }
  }

  async loadRevisions(): Promise<void> {
    try {
      this.revisions.set(await firstValueFrom(this.api.revisions(this.slug, this.entityId)));
    } catch (err) {
      this.error.set(toWorldError(err).message);
    }
  }

  /** The approval of every chosen slot. A slot whose answer cannot be read just shows none. */
  private async loadApprovals(chosen: Record<string, Choice>): Promise<void> {
    const found: Record<string, Approval> = {};
    await Promise.all(
      Object.keys(chosen).map(async (slot) => {
        try {
          found[slot] = await firstValueFrom(this.api.chosenApproval(this.slug, this.entityId, slot));
        } catch {
          /* nothing to show for this slot */
        }
      }),
    );
    this.approvals.set(found);
  }

  /** Make a candidate the choice for a slot, then read the choices again. Resolves an error message, or null. */
  async choose(runId: string, candidate: string, slot: string, note?: string): Promise<string | null> {
    try {
      const made = await firstValueFrom(this.api.choose(this.slug, this.entityId, runId, candidate, slot, note));
      const [chosen, choices, runs] = await Promise.all([
        firstValueFrom(this.api.chosen(this.slug, this.entityId)),
        firstValueFrom(this.api.choices(this.slug, this.entityId)),
        firstValueFrom(this.api.runs(this.slug, this.entityId)),
      ]);
      this.chosen.set(chosen);
      await this.loadApprovals(chosen);
      this.choices.set(choices);
      this.runs.set(runs);
      // The reply knows why a mark could not be written (no person set); a later read does not.
      if (made.approval.problem) this.approvals.update((a) => ({ ...a, [slot]: made.approval }));
      return null;
    } catch (err) {
      return toWorldError(err).message;
    }
  }
}
