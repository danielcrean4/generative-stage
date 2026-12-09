import { comparableJobs, comparePairs, isChosenTile, rowsOf } from './compare-model';
import { Choice, JobView } from './world-models';

const cand = (candidate: string | null, verdict: 'pass' | 'review' | 'fail' | null = 'pass', reason: string | null = null) => ({
  id: candidate ?? 'x',
  job_id: 'j1',
  candidate,
  verdict,
  reason,
  note: '',
  created_at: '',
});

const view = (candidates: ReturnType<typeof cand>[], id = 'j1'): JobView => ({ job: { id, entity_id: 'e', entity_revision: 1 }, candidates });

describe('compare model', () => {
  const job = view([
    cand('attempts/a2/shape/mesh.glb', 'fail', '3 pieces, limit 1'),
    cand('attempts/a1/concept/final.png'),
    cand('attempts/a1/shape/mesh.glb'),
    cand('attempts/a2/concept/final.png'),
    cand('attempts/a1/concept/report.json'),
    cand(null),
  ]);

  it('pairs each attempt as one column with its pictures before its 3D files, attempts in order', () => {
    const pairs = comparePairs(job);
    expect(pairs.map((p) => p.attempt)).toEqual(['a1', 'a2']);
    expect(pairs[1].tiles.map((t) => [t.kind, t.slot, t.stage])).toEqual([
      ['image', 'main', 'concept'],
      ['model', 'mesh', 'shape'],
    ]);
  });

  it('carries the verdict and the reason on the tile', () => {
    const mesh = comparePairs(job)[1].tiles[1];
    expect(mesh.verdict).toBe('fail');
    expect(mesh.reason).toBe('3 pieces, limit 1');
  });

  it('knows which tile is chosen, and how many rows the sheet needs', () => {
    const tile = comparePairs(job)[0].tiles[0];
    const chosen: Record<string, Choice> = { main: { run_id: 'j1', candidate: tile.candidate } as Choice };
    expect(isChosenTile(tile, chosen)).toBe(true);
    expect(isChosenTile(comparePairs(job)[0].tiles[1], chosen)).toBe(false);
    expect(rowsOf(comparePairs(job))).toBe(2);
  });

  it('lists only the jobs that made something to compare', () => {
    expect(comparableJobs([view([cand(null)], 'none'), job]).map((j) => j.job.id)).toEqual(['j1']);
  });
});
