import { expect, test, type Page } from '@playwright/test';
import { cpSync, mkdtempSync, realpathSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

/**
 * The game folder page against a real API server: a project with no game folder gets one from the form (no JSON
 * editing), makes a copy of a conversation, the game's file changes under it, the line under the toolbar says the copy
 * is behind, and a re-import shows what changed and applies it as a new revision. The game is a temp copy of the shop
 * fixture. Set WORLD_SCREENSHOT_DIR to save screenshots.
 */

const FIXTURE = resolve(__dirname, '..', '..', 'core', 'tests', 'fixtures', 'dialogue_world');
const shots = process.env['WORLD_SCREENSHOT_DIR'];
const WRITE = { 'X-Studio-Request': '1' };

async function shot(page: Page, name: string): Promise<void> {
  if (shots) await page.screenshot({ path: join(shots, `${name}.png`), fullPage: false });
}

test('connect a game folder from the form, see a copy fall behind the game, re-import it', async ({ page, request }) => {
  test.setTimeout(90_000);
  const root = mkdtempSync(join(tmpdir(), 'world-e2e-project-'));
  const game = realpathSync(mkdtempSync(join(tmpdir(), 'world-e2e-game-')));
  cpSync(FIXTURE, game, { recursive: true });
  const created = await request.post('/api/v1/projects', { headers: WRITE, data: { folder: join(root, 'game-sync'), slug: 'game-sync', name: 'Game Sync' } });
  expect(created.status()).toBe(201);
  try {
    await page.goto('/game');
    await expect(page.getByTestId('game-none')).toBeVisible();
    await expect(page.getByTestId('game-line')).toHaveCount(0);

    await page.getByTestId('game-add').click();
    await page.locator('input[name="id"]').fill('shop');
    await page.locator('input[name="name"]').fill('Shop');
    await page.locator('input[name="root"]').fill(join(game, 'nowhere'));
    await page.locator('input[name="speakers"]').fill('data/residents.json');
    await page.locator('input[name="dialogue"]').fill('data/dialogue');
    await page.getByTestId('game-save').click();
    await expect(page.getByTestId('game-error')).toContainText('dialogue_sources[0].root');
    await page.locator('input[name="root"]').fill(game);
    await page.locator('input[name="portraits"]').fill('portraits');
    await page.getByTestId('game-save').click();
    await expect(page.locator('[data-source="shop"]')).toContainText(game);
    await expect(page.getByTestId('game-line')).toContainText(`Game data read live from ${game}`);
    await shot(page, 'game-01-connected');

    await page.goto('/dialogue?source=shop&c=mara');
    await page.getByTestId('dialogue-edit-copy').click();
    await expect(page.getByTestId('dialogue-state')).toContainText('Your copy');
    await page.goto('/game');
    await expect(page.getByTestId('game-copies')).toContainText('1 copy, all match the game');
    await expect(page.getByTestId('game-behind')).toHaveCount(0);

    const file = join(game, 'data', 'dialogue', 'mara.json');
    const raw = JSON.parse(readFileSync(file, 'utf8'));
    raw.greeting.text = '"Back again?" Mara says.';
    writeFileSync(file, JSON.stringify(raw));
    await page.reload();
    await expect(page.getByTestId('game-copies')).toContainText('1 behind the game');
    await expect(page.getByTestId('game-behind')).toContainText('1 copy is behind the game');
    await shot(page, 'game-02-behind');

    await page.getByTestId('game-check').click();
    await expect(page.getByTestId('game-changes')).toContainText('Nora Finch');
    await expect(page.getByTestId('game-changes')).toContainText('Parts: 1 changed');
    await shot(page, 'game-03-changes');
    await page.getByTestId('game-apply').click();
    await expect(page.getByTestId('game-note')).toContainText('Re-imported 1 copy');
    await expect(page.getByTestId('game-nothing')).toBeVisible();
    await expect(page.getByTestId('game-behind')).toHaveCount(0);

    await page.goto('/dialogue?source=shop&c=mara');
    await expect(page.getByTestId('dialogue-chat')).toContainText('Back again?');
  } finally {
    await request.delete('/api/v1/projects/game-sync', { headers: WRITE });
    rmSync(root, { recursive: true, force: true });
    rmSync(game, { recursive: true, force: true });
  }
});
