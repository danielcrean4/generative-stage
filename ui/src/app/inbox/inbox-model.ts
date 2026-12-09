import { Approval } from '../world/world-models';

/** What GET /api/v1/inbox and GET .../waiting answer (docs/inbox.md). */

export type Verdict = 'pass' | 'review' | 'fail' | 'running';

export interface InboxItem {
  id: string;
  source: 'studio' | 'feed';
  kind: string;
  title: string;
  verdict: Verdict;
  status: string | null;
  seconds: number | null;
  when: string | null;
  thumb: string | null;
  record: string | null;
  message: string | null;
  run: string | null;
  approval: Approval;
}

export interface InboxResponse {
  feed: { configured: boolean; readable: boolean };
  items: InboxItem[];
}

export interface WaitingRecord {
  id: string;
  kind: string;
  title: string | null;
  archived: boolean;
  candidates: number;
}

export const VERDICT_WORDS: Record<Verdict, string> = { pass: 'Pass', review: 'Needs review', fail: 'Fail', running: 'Running' };

/** A job's time in plain words: 36s, 2m 5s, 1h 3m. */
export function took(seconds: number | null): string | null {
  if (seconds === null || !Number.isFinite(seconds) || seconds < 0) return null;
  const s = Math.round(seconds);
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.floor(s / 60)}m ${s % 60}s`;
  return `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m`;
}

/** Finished since the person last looked (an ISO time, or null the first time). */
export function isNew(item: InboxItem, lastSeen: string | null): boolean {
  if (!lastSeen || !item.when) return false;
  return Date.parse(item.when) > Date.parse(lastSeen);
}

/** The rows to show: all, or only the ones that need a person (review and fail). */
export function shown(items: InboxItem[], onlyAttention: boolean): InboxItem[] {
  return onlyAttention ? items.filter((i) => i.verdict === 'review' || i.verdict === 'fail') : items;
}

/** An approval in plain words: "Approved by Dan on 2026-12-08", "Not approved", "In the game since …". */
export function approvalWords(a: Approval): string {
  const who = (m: { by: string; on: string }): string => `${m.by} on ${m.on}`;
  const base =
    a.state === 'approved' && a.approval
      ? `Approved by ${who(a.approval)}`
      : a.state === 'rejected' && a.rejection
        ? `Rejected by ${who(a.rejection)}`
        : a.state === 'no_record'
          ? 'No job record, so nothing to approve'
          : 'Not approved';
  if (a.installed) return `${base}; in the game since ${a.installed.on ?? 'an unknown date'}${a.installed.commit ? ` (${a.installed.commit})` : ''}`;
  return a.state === 'approved' ? `${base}; not installed yet` : base;
}
