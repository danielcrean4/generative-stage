import { expect, test, type Page } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

/**
 * The Compare view (#57): after a three-candidate run, one 1440x900 screen shows all three image and 3D pairs with their gate
 * verdicts and the reason, without scrolling, and one click chooses one (the same choice Use this makes).
 */

const shots = process.env['WORLD_SCREENSHOT_DIR'];
const API = '/api/v1/projects/compare-demo';
const WRITE = { 'X-Studio-Request': '1' };
const RUNS_ROOT = join(tmpdir(), `world-e2e-api-${process.env['WORLD_E2E_API_PORT'] ?? '4311'}`, 'data', 'asset-runs');
const SERVER = resolve(__dirname, '..', '..', 'server');
const MODEL = resolve(__dirname, '..', '..', 'blender', 'examples', 'rigged', 'biped.glb');

async function shot(page: Page, name: string): Promise<void> {
  if (shots) await page.screenshot({ path: join(shots, `${name}.png`) });
}

test('compare three candidates and choose one', async ({ page, request }) => {
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  const folder = join(mkdtempSync(join(tmpdir(), 'world-e2e-project-')), 'compare-demo');
  const created = await request.post('/api/v1/projects', { headers: WRITE, data: { folder, slug: 'compare-demo', name: 'Compare Demo' } });
  expect(created.status()).toBe(201);
  try {
    const made = await request.post(`${API}/entities`, { headers: WRITE, data: { kind: 'prop', data: { name: 'Workshop bench', brief: 'A worn bench.' } } });
    const bench = (await made.json()) as { id: string };
    const seeded = JSON.parse(execFileSync('uv', ['run', 'python', resolve(__dirname, 'seed_compare.py'), folder, bench.id, '1', RUNS_ROOT, MODEL], { cwd: SERVER, encoding: 'utf8' })) as { job_id: string; candidates: string[]; attempts: string[] };
    const attach = await request.post(`${API}/entities/${bench.id}/runs`, { headers: WRITE, data: { run_id: seeded.job_id, note: 'made by a job' } });
    expect(attach.status()).toBeLessThan(300);

    await test.step('the candidates panel offers Compare', async () => {
      await page.goto(`/world/prop/${bench.id}`);
      await page.locator('[data-action="compare-candidates"]').click();
      await expect(page).toHaveURL(new RegExp(`/world/prop/${bench.id}/compare$`));
    });

    await test.step('three pairs with verdicts fit one screen', async () => {
      const sheet = page.getByTestId('compare-sheet');
      await expect(sheet.locator('.pair')).toHaveCount(3);
      await expect(sheet.locator('[data-tile]')).toHaveCount(6);
      await expect(sheet.locator('[data-kind="image"] img')).toHaveCount(3);
      await expect(sheet.locator('[data-kind="model"] img')).toHaveCount(3, { timeout: 60_000 }); // a still of each 3D file
      await expect(sheet.locator('[data-verdict="pass"]')).toHaveCount(10); // five passing tiles, each with its badge
      const failing = sheet.locator(`[data-tile="attempts/${seeded.attempts[2]}/shape/mesh.glb"]`);
      await expect(failing).toHaveAttribute('data-verdict', 'fail');
      await expect(failing.getByTestId('tile-reason')).toHaveText('3 pieces, limit 1');
      // Nothing is below the fold: the page does not scroll and the last tile ends inside the window.
      const fits = await page.evaluate(() => {
        const last = [...document.querySelectorAll('[data-tile]')].map((t) => t.getBoundingClientRect().bottom);
        const content = document.querySelector('.content') ?? document.documentElement;
        return { bottom: Math.max(...last), scrolls: content.scrollHeight > content.clientHeight + 1, height: window.innerHeight };
      });
      expect(fits.bottom).toBeLessThanOrEqual(fits.height);
      expect(fits.scrolls).toBe(false);
      await shot(page, 'compare-01-sheet');
    });

    await test.step('one click chooses one, as Use this would', async () => {
      const tile = page.locator(`[data-tile="attempts/${seeded.attempts[1]}/concept/final.png"]`);
      await tile.click();
      await expect(tile).toHaveAttribute('aria-pressed', 'true');
      await expect(tile.locator('.tag')).toHaveText('Chosen');
      const chosen = await request.get(`${API}/entities/${bench.id}/chosen`);
      const body = (await chosen.json()) as { chosen: Record<string, { candidate: string; run_id: string }> };
      expect(body.chosen['main']).toMatchObject({ candidate: `attempts/${seeded.attempts[1]}/concept/final.png`, run_id: seeded.job_id });
      await shot(page, 'compare-02-chosen');
      await page.locator('[data-action="back-to-entity"]').click();
      await expect(page.getByTestId('status-line')).toContainText('Chosen from run');
    });
  } finally {
    await request.delete('/api/v1/projects/compare-demo', { headers: WRITE });
  }
});
