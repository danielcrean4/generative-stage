import { baseName, fileKind } from './profile-model';
import { Choice, JobView, Verdict } from './world-models';

/** One file on the contact sheet: a picture or a 3D file of one attempt, with its gate verdict and reason. */
export interface CompareTile {
  runId: string;
  candidate: string;
  kind: 'image' | 'model';
  /** The slot choosing the tile fills: images the Image slot, 3D files the 3D slot. */
  slot: 'main' | 'mesh';
  /** The stage folder that made it ("tidy"), to tell tiles of one attempt apart. */
  stage: string;
  name: string;
  verdict: Verdict | null;
  reason: string | null;
}

/** An attempt's files side by side: its pictures, then its 3D files, as one pair (or more) in a column. */
export interface ComparePair {
  attempt: string;
  tiles: CompareTile[];
}

/** The candidates of a run grouped by the attempt that made them, in the order the attempts were made. Reports and logs are left out. */
export function comparePairs(view: JobView): ComparePair[] {
  const byAttempt = new Map<string, CompareTile[]>();
  for (const c of view.candidates) {
    if (!c.candidate) continue;
    const kind = fileKind(c.candidate);
    if (kind !== 'image' && kind !== 'model') continue;
    const parts = c.candidate.split('/');
    const attempt = parts[0] === 'attempts' && parts.length >= 3 ? parts[1] : '';
    const tile: CompareTile = {
      runId: view.job.id,
      candidate: c.candidate,
      kind,
      slot: kind === 'model' ? 'mesh' : 'main',
      stage: parts.length >= 4 ? parts[2] : '',
      name: baseName(c.candidate),
      verdict: c.verdict,
      reason: c.reason ?? null,
    };
    byAttempt.set(attempt, [...(byAttempt.get(attempt) ?? []), tile]);
  }
  return [...byAttempt.entries()]
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([attempt, tiles]) => ({ attempt, tiles: [...tiles].sort((x, y) => Number(x.kind === 'model') - Number(y.kind === 'model')) }));
}

/** The jobs worth comparing, newest first: those that made a picture or a 3D file. */
export function comparableJobs(jobs: JobView[]): JobView[] {
  return jobs.filter((j) => comparePairs(j).length > 0);
}

export function isChosenTile(tile: CompareTile, chosen: Record<string, Choice>): boolean {
  const c = chosen[tile.slot];
  return !!c && c.run_id === tile.runId && c.candidate === tile.candidate;
}

/** The most tiles any one attempt has: the rows of the sheet. */
export function rowsOf(pairs: ComparePair[]): number {
  return Math.max(1, ...pairs.map((p) => p.tiles.length));
}
