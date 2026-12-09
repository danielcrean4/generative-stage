import { expect, test, type Page } from '@playwright/test';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

/**
 * Tonight (#59), on the throwaway API server (ports 4311 and 4310), whose machine config names a stand-in spool CLI:
 * a run started with Tonight is queued there and does not start, the record says it is waiting and offers Cancel, and a cancelled run is
 * gone from the waiting list. A run started with Start now still runs.
 */

const WRITE = { 'X-Studio-Request': '1' };
const shots = process.env['WORLD_SCREENSHOT_DIR'];

async function shot(page: Page, name: string): Promise<void> {
  if (shots) await page.screenshot({ path: join(shots, `${name}.png`), fullPage: true });
}

test('Tonight holds a run, the record shows it waiting, and it can be cancelled', async ({ page, request }) => {
  test.setTimeout(120_000);
  const folder = join(mkdtempSync(join(tmpdir(), 'world-e2e-tonight-')), 'tonight-demo');
  const created = await request.post('/api/v1/projects', { headers: WRITE, data: { folder, slug: 'tonight-demo', name: 'Tonight Demo' } });
  expect(created.status()).toBe(201);
  const made = await request.post('/api/v1/projects/tonight-demo/entities', {
    headers: WRITE,
    data: { kind: 'prop', data: { name: 'Brass key', brief: 'A heavy brass key on a ring.', size: 'hand' } },
  });
  const key = (await made.json()) as { id: string };
  try {
    await page.goto(`/world/prop/${key.id}`);
    await page.locator('[data-action="generate"]').click();
    const panel = page.locator('[data-panel="generate"]');
    await expect(panel.locator('[data-field="pipeline"] option')).toHaveCount(4);
    await panel.locator('[data-field="pipeline"]').selectOption({ label: 'Concept images' });

    await test.step('Tonight does not start the run; it waits and says so', async () => {
      await expect(panel.locator('[data-action="start-run"]')).toHaveText('Start now');
      await panel.locator('[data-action="start-tonight"]').click();
      const state = page.getByTestId('run-status');
      await expect(state).toHaveAttribute('data-status', 'waiting');
      await expect(state).toContainText('Waiting for tonight');
      await expect(panel.locator('[data-action="cancel-waiting"]')).toBeVisible();
      await page.waitForTimeout(3500); // a few polls: it stays waiting
      await expect(state).toHaveAttribute('data-status', 'waiting');
      await shot(page, 'tonight-01-panel');
    });

    await test.step('the record shows it waiting, also after a reload', async () => {
      await page.reload();
      const waiting = page.locator('[data-panel="waiting-tonight"]');
      await expect(waiting).toHaveCount(1);
      await expect(waiting).toContainText('Waiting for tonight');
      await shot(page, 'tonight-02-record');
    });

    await test.step('cancel takes it off the record', async () => {
      await page.locator('[data-action="cancel-waiting-job"]').click();
      await expect(page.locator('[data-panel="waiting-tonight"]')).toHaveCount(0);
      const jobs = await request.get(`/api/v1/projects/tonight-demo/entities/${key.id}/jobs`);
      const body = (await jobs.json()) as { jobs: { runs: { status: string }[] }[] };
      expect(body.jobs[0].runs[0].status).toBe('cancelled');
    });
  } finally {
    await request.delete('/api/v1/projects/tonight-demo', { headers: WRITE });
  }
});
