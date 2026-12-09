import { expect, test, type Page } from '@playwright/test';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

/**
 * The Inbox against a real API server whose machine config names a results feed (start-api.mjs): finished jobs show
 * as pictures with a verdict, what is new since the last look is marked, only what needs a look can be shown, and
 * the Waiting tab lists the records with no choice. Set WORLD_SCREENSHOT_DIR to save screenshots.
 */

const shots = process.env['WORLD_SCREENSHOT_DIR'];
const WRITE = { 'X-Studio-Request': '1' };
const FEED = join(tmpdir(), `world-e2e-api-${process.env['WORLD_E2E_API_PORT'] ?? '4311'}`, 'feed');
const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==', 'base64');

async function shot(page: Page, name: string): Promise<void> {
  if (shots) await page.screenshot({ path: join(shots, `${name}.png`), fullPage: false });
}

test('the inbox shows overnight jobs with pictures and verdicts, and what waits for a choice', async ({ page, request }) => {
  test.setTimeout(60_000);
  const scratch = mkdtempSync(join(tmpdir(), 'world-e2e-inbox-'));
  const sheet = join(scratch, 'sheet.png');
  writeFileSync(sheet, PNG);
  const job = join(scratch, 'orin');
  mkdirSync(job);
  const record = join(job, 'provenance.json');
  writeFileSync(record, JSON.stringify({ id: 'headshot-orin' }, null, 2) + '\n');
  const at = (minutes: number): string => new Date(Date.now() - minutes * 60_000).toISOString();
  const rows = [
    { id: 'headshot-orin', kind: 'headshot', status: 'accepted', outputs: [sheet], record, sheet, seconds: 36.4, error: null, ts: at(30) },
    { id: 'mesh-lyra', kind: 'mesh', status: 'rejected', outputs: [], sheet: null, seconds: 125, error: null, ts: at(20) },
    { id: 'mesh-boom', kind: 'mesh', status: 'error', outputs: [], sheet: null, seconds: 3, error: 'out of memory', ts: at(10) },
  ];
  writeFileSync(join(FEED, 'results.jsonl'), rows.map((r) => JSON.stringify(r)).join('\n') + '\n');
  const created = await request.post('/api/v1/projects', { headers: WRITE, data: { folder: join(scratch, 'inbox-demo'), slug: 'inbox-demo', name: 'Inbox Demo' } });
  expect(created.status()).toBe(201);
  for (const name of ['Lamp', 'Crate']) {
    const made = await request.post('/api/v1/projects/inbox-demo/entities', { headers: WRITE, data: { kind: 'prop', data: { name } } });
    expect(made.status()).toBe(201);
  }
  try {
    await page.addInitScript((seen) => localStorage.setItem('inbox-last-seen', seen), at(25));
    await page.goto('/inbox');
    const list = page.getByTestId('inbox-rows');
    const feed = list.locator('[data-item^="feed:"]'); // other specs leave Studio runs in the same runs root
    await expect(feed).toHaveCount(3);
    await expect(feed.first()).toContainText('mesh-boom');
    await expect(list.locator('[data-item="feed:0"]')).toContainText('Pass');
    await expect(list.locator('[data-item="feed:1"]')).toContainText('Fail');
    await expect(list.locator('[data-item="feed:1"]')).toContainText('took 2m 5s');
    await expect(list.locator('[data-item="feed:2"]')).toContainText('out of memory');
    await expect(page.getByTestId('inbox-new-count')).toContainText('New');
    const picture = list.locator('[data-item="feed:0"] img');
    await expect(picture).toBeVisible();
    expect(await picture.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0);
    await shot(page, 'inbox-01-finished');

    // Approve and Reject write the person's mark into the job record; a row with no job record offers neither.
    const orin = list.locator('[data-item="feed:0"]');
    await expect(orin.getByTestId('approval-state')).toHaveText('Not approved');
    await expect(list.locator('[data-item="feed:1"]').getByTestId('approval-state')).toContainText('No job record');
    await expect(list.locator('[data-item="feed:1"] [data-action="approve"]')).toHaveCount(0);
    await orin.getByPlaceholder('Note (optional)').fill('good likeness');
    await orin.locator('[data-action="approve"]').click();
    await expect(orin.getByTestId('approval-state')).toContainText('Approved by Dan Tester');
    const marked = JSON.parse(readFileSync(record, 'utf8')) as { approval: { by: string; note: string } };
    expect(marked.approval.by).toBe('Dan Tester');
    expect(marked.approval.note).toBe('good likeness');
    await shot(page, 'inbox-01b-approved');
    await orin.locator('[data-action="reject"]').click();
    await expect(orin.getByTestId('approval-state')).toContainText('Rejected by Dan Tester');
    expect(JSON.parse(readFileSync(record, 'utf8'))).not.toHaveProperty('approval');

    await page.getByTestId('inbox-attention').check();
    await expect(feed).toHaveCount(2);
    await expect(list.locator('[data-item="feed:0"]')).toHaveCount(0);

    await page.getByTestId('inbox-tab-waiting').click();
    await expect(page.getByTestId('inbox-waiting').locator('[data-record]')).toHaveCount(2);
    await expect(page.getByTestId('inbox-waiting')).toContainText('Lamp');
    await shot(page, 'inbox-02-waiting');
  } finally {
    await request.delete('/api/v1/projects/inbox-demo', { headers: WRITE });
    rmSync(join(FEED, 'results.jsonl'), { force: true });
    rmSync(scratch, { recursive: true, force: true });
  }
});
