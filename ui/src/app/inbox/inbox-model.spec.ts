import { describe, expect, it } from 'vitest';
import { InboxItem, approvalWords, isNew, shown, took } from './inbox-model';

const item = (over: Partial<InboxItem>): InboxItem => ({
  id: 'x', source: 'feed', kind: 'headshot', title: 'orin', verdict: 'pass', status: 'accepted', seconds: 36.4, when: '2026-12-08T14:00:00+00:00',
  thumb: null, record: null, message: null, run: null, approval: { state: 'not_approved' }, ...over,
});

describe('inbox model', () => {
  it('says how long a job took', () => {
    expect(took(36.4)).toBe('36s');
    expect(took(125)).toBe('2m 5s');
    expect(took(3900)).toBe('1h 5m');
    expect(took(null)).toBeNull();
    expect(took(-1)).toBeNull();
  });

  it('marks what finished since the last look, and nothing the first time', () => {
    expect(isNew(item({}), '2026-12-08T13:00:00+00:00')).toBe(true);
    expect(isNew(item({}), '2026-12-08T15:00:00+00:00')).toBe(false);
    expect(isNew(item({}), null)).toBe(false);
    expect(isNew(item({ when: null }), '2026-12-08T13:00:00+00:00')).toBe(false);
  });

  it('can show only what needs a person', () => {
    const rows = [item({ verdict: 'pass' }), item({ verdict: 'review' }), item({ verdict: 'fail' }), item({ verdict: 'running' })];
    expect(shown(rows, false)).toHaveLength(4);
    expect(shown(rows, true).map((r) => r.verdict)).toEqual(['review', 'fail']);
  });

  it('says where an asset stands in plain words', () => {
    const mark = { by: 'Dan', on: '2026-12-08' };
    expect(approvalWords({ state: 'not_approved' })).toBe('Not approved');
    expect(approvalWords({ state: 'no_record' })).toBe('No job record, so nothing to approve');
    expect(approvalWords({ state: 'approved', approval: mark })).toBe('Approved by Dan on 2026-12-08; not installed yet');
    expect(approvalWords({ state: 'rejected', rejection: mark })).toBe('Rejected by Dan on 2026-12-08');
    expect(approvalWords({ state: 'approved', approval: mark, installed: { on: '2026-12-09', commit: 'abc123' } })).toBe(
      'Approved by Dan on 2026-12-08; in the game since 2026-12-09 (abc123)',
    );
  });
});
