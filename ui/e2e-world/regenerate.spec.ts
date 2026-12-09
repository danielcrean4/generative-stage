import { expect, test, type Page } from '@playwright/test';
import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

/**
 * Generate again, the lineage between runs and the page for a processed run, on the stand-in adapters of the throwaway API
 * server (ports 4311 and 4310). A concept run is made and chosen; Generate again opens with its recipe filled in and only the
 * models left open; the second run and the first link to each other; a `processed-*` run (a copy of a made file, no attempts)
 * opens a short page and not an error; the Inbox's Again opens the record with the panel filled in.
 */

const WRITE = { 'X-Studio-Request': '1' };
const shots = process.env['WORLD_SCREENSHOT_DIR'];
const RUNS_ROOT = join(tmpdir(), `world-e2e-api-${process.env['WORLD_E2E_API_PORT'] ?? '4311'}`, 'data', 'asset-runs');

async function shot(page: Page, name: string): Promise<void> {
  if (shots) await page.screenshot({ path: join(shots, `${name}.png`) });
}

test('generate again from the recipe, with both runs linked', async ({ page, request }) => {
  test.setTimeout(240_000);
  const folder = join(mkdtempSync(join(tmpdir(), 'world-e2e-regen-')), 'regen-demo');
  const created = await request.post('/api/v1/projects', { headers: WRITE, data: { folder, slug: 'regen-demo', name: 'Regen Demo' } });
  expect(created.status()).toBe(201);
  const made = await request.post('/api/v1/projects/regen-demo/entities', {
    headers: WRITE,
    data: { kind: 'prop', data: { name: 'Pile spear', brief: 'A spear from the scrap pile.', size: 'hand' } },
  });
  const spear = (await made.json()) as { id: string };
  try {
    await page.goto(`/world/prop/${spear.id}`);
    await page.locator('[data-action="generate"]').click();
    const panel = page.locator('[data-panel="generate"]');
    await expect(panel.locator('[data-field="pipeline"] option')).toHaveCount(4);

    let first = '';
    await test.step('the first run, with its own settings, and choose a candidate', async () => {
      await panel.locator('[data-field="pipeline"]').selectOption({ label: 'Concept images' });
      await panel.locator('[data-field="prompt"]').fill('a rusted spear with a lashed grip');
      await panel.locator('[data-field="style"]').selectOption('sketch');
      await panel.locator('[data-field="candidates"]').fill('2');
      await panel.locator('[data-action="start-run"]').click();
      await expect(page.getByTestId('run-status')).toHaveAttribute('data-status', 'succeeded', { timeout: 120_000 });
      first = new URL(await panel.locator('[data-action="open-run"]').evaluate((a: HTMLAnchorElement) => a.href)).pathname.split('/').pop()!;
      const strip = page.getByTestId('candidate-strip');
      await strip.locator('[data-candidate]').first().click();
      await page.locator('[data-action="use-this"]').click();
      await expect(page.getByTestId('hero-image')).toBeVisible();
    });

    await test.step('Generate again opens with the recipe filled in', async () => {
      await page.goto(`/world/prop/${spear.id}`);
      await page.locator('[data-action="generate-again"]').click();
      await expect(panel.locator('[data-field="pipeline"] option')).toHaveCount(4);
      await expect(page.getByTestId('recipe-note')).toBeVisible();
      await expect(panel.locator('[data-field="prompt"]')).toHaveValue('a rusted spear with a lashed grip');
      await expect(panel.locator('[data-field="style"]')).toHaveValue('sketch');
      await expect(panel.locator('[data-field="candidates"]')).toHaveValue('2');
      await expect(panel.locator('[data-field="pipeline"] option:checked')).toHaveText(/Concept images/);
      await shot(page, 'regenerate-01-prefilled');
    });

    let second = '';
    await test.step('the new run links back to the first, and the first forward', async () => {
      await panel.locator('[data-action="start-run"]').click();
      await expect(page.getByTestId('run-status')).toHaveAttribute('data-status', 'succeeded', { timeout: 120_000 });
      second = new URL(await panel.locator('[data-action="open-run"]').evaluate((a: HTMLAnchorElement) => a.href)).pathname.split('/').pop()!;
      expect(second).not.toBe(first);
      await page.goto(`/world/prop/${spear.id}/runs/${second}`);
      await expect(page.getByTestId('lineage')).toContainText('Regenerated from');
      await expect(page.getByTestId('regenerated-from')).toBeVisible();
      await shot(page, 'regenerate-02-lineage-new');
      await page.goto(`/world/prop/${spear.id}/runs/${first}`);
      await expect(page.getByTestId('lineage')).toContainText('Regenerated as');
      await page.getByTestId('regenerated-as').first().click();
      await expect(page).toHaveURL(new RegExp(`/runs/${second}`));
    });

    await test.step('a processed run opens a short page, not an error', async () => {
      const processed = join(RUNS_ROOT, 'processed-pile-spear');
      mkdirSync(processed, { recursive: true });
      writeFileSync(join(processed, 'icon.png'), Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==', 'base64'));
      const attached = await request.post(`/api/v1/projects/regen-demo/entities/${spear.id}/runs`, {
        headers: WRITE,
        data: { run_id: 'processed-pile-spear', note: 'installed' },
      });
      expect(attached.status(), await attached.text()).toBeLessThan(300);
      await page.goto(`/world/prop/${spear.id}/runs/processed-pile-spear`);
      await expect(page.getByTestId('origin')).toBeVisible();
      await expect(page.getByTestId('origin')).toHaveAttribute('data-kind', 'processed');
      await expect(page.getByTestId('origin-candidate').first()).toBeVisible();
      await expect(page.getByTestId('trace-error')).toHaveCount(0);
      await shot(page, 'regenerate-03-processed-origin');
    });

    await test.step('the Inbox row has Again, which opens the record with the panel filled in', async () => {
      await page.goto('/inbox');
      await page.locator(`[data-item="studio:${second}"] [data-action="inbox-again"]`).click();
      await expect(page).toHaveURL(new RegExp(`/world/prop/${spear.id}`));
      await expect(page.getByTestId('recipe-note')).toBeVisible();
      await expect(panel.locator('[data-field="prompt"]')).toHaveValue('a rusted spear with a lashed grip');
      await shot(page, 'regenerate-04-inbox-again');
    });
  } finally {
    await request.delete('/api/v1/projects/regen-demo', { headers: WRITE });
  }
});
