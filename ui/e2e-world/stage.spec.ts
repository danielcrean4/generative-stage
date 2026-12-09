import { expect, test, type APIRequestContext, type Locator, type Page } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

/**
 * The Stage against a real API server. Two stand-in entities each get the rigged example model as
 * their chosen 3D file. The test makes a scene, places one piece that follows the chosen file and
 * one pinned to a candidate, moves and turns them with the number fields, saves, reloads and checks
 * the transforms come back, and checks the canvas draws something lit that changes as pieces move.
 * Set WORLD_SCREENSHOT_DIR to also save screenshots.
 */

const shots = process.env['WORLD_SCREENSHOT_DIR'];
const WRITE = { 'X-Studio-Request': '1' };
const RUNS_ROOT = join(tmpdir(), `world-e2e-api-${process.env['WORLD_E2E_API_PORT'] ?? '4311'}`, 'data', 'asset-runs');
const SERVER = resolve(__dirname, '..', '..', 'server');
const MODEL = resolve(__dirname, '..', '..', 'blender', 'examples', 'rigged', 'biped.glb');
const SLUG = 'stage-e2e';

async function shot(page: Page, name: string): Promise<void> {
  if (!shots) return;
  const size = page.viewportSize()!;
  await page.setViewportSize({ width: size.width, height: Math.max(size.height, 1000) });
  await page.waitForTimeout(400);
  await page.screenshot({ path: join(shots, `${name}.png`) });
  await page.setViewportSize(size);
}

async function api<T>(request: APIRequestContext, method: 'post' | 'get', path: string, data?: unknown): Promise<T> {
  const response = await request[method](`/api/v1/projects/${SLUG}${path}`, { headers: WRITE, data });
  expect(response.status(), `${method} ${path}: ${await response.text()}`).toBeLessThan(300);
  return (await response.json()) as T;
}

/** Mean brightness of a canvas and whether it differs from another picture of it. */
async function brightness(page: Page, canvas: Locator): Promise<number> {
  const png = (await canvas.screenshot()).toString('base64');
  return page.evaluate(async (data) => {
    const image = new Image();
    image.src = `data:image/png;base64,${data}`;
    await image.decode();
    const c = document.createElement('canvas');
    c.width = image.width;
    c.height = image.height;
    const ctx = c.getContext('2d')!;
    ctx.drawImage(image, 0, 0);
    const px = ctx.getImageData(0, 0, c.width, c.height).data;
    let sum = 0;
    for (let i = 0; i < px.length; i += 4) sum += (px[i] + px[i + 1] + px[i + 2]) / 3;
    return sum / (px.length / 4);
  }, png);
}

async function seedEntity(request: APIRequestContext, folder: string, name: string): Promise<{ id: string; job: string; mesh: string }> {
  const made = await api<{ id: string; revision: number }>(request, 'post', '/entities', { kind: 'prop', data: { name, brief: `${name}, a jointed figure.` } });
  const seeded = JSON.parse(execFileSync('uv', ['run', 'python', resolve(__dirname, 'seed_run.py'), folder, made.id, String(made.revision), RUNS_ROOT, MODEL], { cwd: SERVER, encoding: 'utf8' })) as {
    job_id: string;
    candidates: string[];
  };
  const mesh = seeded.candidates[3];
  await api(request, 'post', `/entities/${made.id}/runs`, { run_id: seeded.job_id });
  await api(request, 'post', `/entities/${made.id}/chosen`, { run_id: seeded.job_id, candidate: mesh, slot: 'mesh' });
  return { id: made.id, job: seeded.job_id, mesh };
}

async function number(page: Page, field: string, value: string): Promise<void> {
  const input = page.locator(`[data-field="${field}"]`);
  await input.fill(value);
  await input.dispatchEvent('change');
}

test('stage: place a followed and a pinned piece, move them, save, reload and find them where they were', async ({ page, request }) => {
  test.setTimeout(120_000);
  const problems: string[] = [];
  page.on('pageerror', (e) => problems.push(e.message));
  page.on('console', (m) => {
    if (m.type() === 'error' && !m.text().includes('Failed to load resource') && !m.text().includes('ERR_FAILED')) problems.push(m.text());
  });
  const folder = join(mkdtempSync(join(tmpdir(), 'world-e2e-project-')), SLUG);
  const created = await request.post('/api/v1/projects', { headers: WRITE, data: { folder, slug: SLUG, name: SLUG } });
  expect(created.status()).toBe(201);
  try {
    const walker = await seedEntity(request, folder, 'Walker');
    const second = await seedEntity(request, folder, 'Second walker');
    const bare = await api<{ id: string }>(request, 'post', '/entities', { kind: 'prop', data: { name: 'Bare prop', brief: 'No model yet.' } });

    await page.goto('/stage');
    await expect(page.getByTestId('stage-none')).toBeVisible();
    await page.getByTestId('stage-new').click();
    await page.getByTestId('stage-new-name').fill('Yard');
    await page.getByTestId('stage-create').click();
    await expect(page.getByTestId('stage-scene')).toHaveValue(/.+/);
    const stage = page.locator('[data-page="stage"]');
    await expect(stage).toHaveAttribute('data-state', 'ready', { timeout: 30_000 });
    const canvas = page.getByTestId('stage-canvas');
    const empty = await canvas.screenshot();
    const emptyBrightness = await brightness(page, canvas);
    expect(emptyBrightness, 'the ground is lit, not black').toBeGreaterThan(100);
    await shot(page, 'stage-01-empty');

    await test.step('an entity with no 3D file says so and offers nothing to add', async () => {
      await page.getByTestId('stage-add-entity').selectOption(bare.id);
      await expect(page.getByText('has no 3D file yet')).toBeVisible();
      await expect(page.getByTestId('stage-add')).toHaveCount(0);
    });

    await test.step('add a piece that follows the chosen file', async () => {
      await page.getByTestId('stage-add-entity').selectOption(walker.id);
      await expect(page.getByTestId('stage-add-file').locator('option').first()).toContainText('chosen 3D file');
      await page.getByTestId('stage-add').click();
      await expect(page.locator('[data-piece="p1"]')).toHaveAttribute('data-status', 'ready', { timeout: 30_000 });
      await expect.poll(async () => !(await canvas.screenshot()).equals(empty)).toBe(true);
      await expect(page.getByTestId('stage-state')).toHaveText('Unsaved changes');
    });

    await test.step('add a second piece pinned to a candidate', async () => {
      await page.getByTestId('stage-add-entity').selectOption(second.id);
      const file = page.getByTestId('stage-add-file');
      await expect(file.locator('option')).toHaveCount(2);
      await file.selectOption({ index: 1 });
      await page.getByTestId('stage-add').click();
      await expect(page.locator('[data-piece="p2"]')).toHaveAttribute('data-status', 'ready', { timeout: 30_000 });
      await expect(page.locator('[data-piece="p2"]')).toContainText('pinned to');
      await expect(page.locator('[data-piece="p1"]')).toContainText('follows the chosen file');
    });

    await test.step('move and turn them with the number fields; a bad number is kept inside its range', async () => {
      await page.locator('[data-piece="p2"] .pick').click();
      const before = await canvas.screenshot();
      await number(page, 'position-x', '3.5');
      await number(page, 'position-z', '-1.25');
      await number(page, 'rotation-y', '90');
      await number(page, 'scale-x', '0');
      await expect(page.locator('[data-field="scale-x"]')).toHaveValue('0.001');
      await number(page, 'scale-x', '1.5');
      await expect.poll(async () => !(await canvas.screenshot()).equals(before)).toBe(true);
      await page.locator('[data-mode="rotate"]').click();
      await expect(page.locator('[data-mode="rotate"]')).toHaveAttribute('aria-pressed', 'true');
      await page.locator('[data-action="reset-view"]').click();
      expect(await brightness(page, canvas)).toBeGreaterThan(100);
      await shot(page, 'stage-02-two-pieces');
    });

    await test.step('the move gizmo drags a piece along its arrow, and the number fields follow', async () => {
      await page.locator('[data-piece="p1"] .pick').click();
      await page.locator('[data-mode="translate"]').click();
      await page.locator('[data-action="reset-view"]').click();
      await page.waitForTimeout(300);
      // Where the piece's x arrow is on screen: from the piece's origin, 45px along the screen direction of world +x.
      const grab = await page.evaluate(() => {
        const ng = (window as unknown as { ng: { getComponent(el: Element): Record<string, any> } }).ng;
        const engine = ng.getComponent(document.querySelector('app-stage-page')!)['engine'];
        const holder = engine.entries.get('p1').holder;
        const canvasBox = document.querySelector('[data-testid="stage-canvas"]')!.getBoundingClientRect();
        const toScreen = (v: { clone(): any }) => {
          const p = v.clone().project(engine.camera);
          return { x: canvasBox.left + ((p.x + 1) / 2) * canvasBox.width, y: canvasBox.top + ((1 - p.y) / 2) * canvasBox.height };
        };
        const origin = toScreen(holder.position);
        const along = holder.position.clone();
        along.x += 1;
        const ahead = toScreen(along);
        const length = Math.hypot(ahead.x - origin.x, ahead.y - origin.y);
        const unit = { x: (ahead.x - origin.x) / length, y: (ahead.y - origin.y) / length };
        return { x: origin.x + unit.x * 45, y: origin.y + unit.y * 45, dx: unit.x, dy: unit.y, pixelsPerMetre: length };
      });
      await page.mouse.move(grab.x, grab.y);
      await page.mouse.down();
      await page.mouse.move(grab.x + grab.dx * grab.pixelsPerMetre * 2, grab.y + grab.dy * grab.pixelsPerMetre * 2, { steps: 8 });
      await page.mouse.up();
      const moved = Number(await page.locator('[data-field="position-x"]').inputValue());
      expect(moved, 'dragged right by about two metres').toBeGreaterThan(1);
      expect(moved).toBeLessThan(3.5);
      expect(Number(await page.locator('[data-field="position-y"]').inputValue())).toBe(0);
      await expect(page.getByTestId('stage-state')).toHaveText('Unsaved changes');
      await shot(page, 'stage-02b-gizmo-moved');
    });

    await test.step('save, reload and find both where they were', async () => {
      await page.getByTestId('stage-save').click();
      await expect(page.getByTestId('stage-state')).toHaveText('Saved as revision 2');
      const sceneId = (await page.getByTestId('stage-scene').inputValue()) as string;
      const stored = await api<{ data: { pieces: { id: string; entity: string; slot: string; position: number[]; rotation: number[]; scale: number[] }[] } }>(request, 'get', `/entities/${sceneId}`);
      expect(stored.data.pieces).toHaveLength(2);
      expect(stored.data.pieces[0]).toMatchObject({ id: 'p1', entity: walker.id, slot: 'chosen' });
      expect(stored.data.pieces[0].position[0]).toBeGreaterThan(1);
      expect(stored.data.pieces[0].position.slice(1)).toEqual([0, 0]);
      expect(stored.data.pieces[1]).toMatchObject({ id: 'p2', entity: second.id, position: [3.5, 0, -1.25], rotation: [0, 90, 0], scale: [1.5, 1, 1] });
      expect(stored.data.pieces[1].slot).toMatch(/^candidate:.+\//);

      await page.reload();
      await expect(page.getByTestId('stage-scene')).toHaveValue(sceneId);
      await expect(page.locator('[data-piece]')).toHaveCount(2);
      await expect(page.locator('[data-piece="p2"]')).toHaveAttribute('data-status', 'ready', { timeout: 30_000 });
      await page.locator('[data-piece="p2"] .pick').click();
      await expect(page.locator('[data-field="position-x"]')).toHaveValue('3.5');
      await expect(page.locator('[data-field="position-z"]')).toHaveValue('-1.25');
      await expect(page.locator('[data-field="rotation-y"]')).toHaveValue('90');
      await expect(page.locator('[data-field="scale-x"]')).toHaveValue('1.5');
      await expect(page.getByTestId('stage-state')).toHaveText('');
      await page.locator('[data-action="reset-view"]').click();
      expect(await brightness(page, canvas)).toBeGreaterThan(100);
      await shot(page, 'stage-03-reloaded');
    });

    await test.step('removing a piece and saving keeps the other', async () => {
      await page.locator('[data-piece="p1"] [data-action="remove-piece"]').click();
      await expect(page.locator('[data-piece]')).toHaveCount(1);
      await page.getByTestId('stage-save').click();
      await expect(page.getByTestId('stage-state')).toHaveText('Saved as revision 3');
    });

    await test.step('phone width: no sideways scroll', async () => {
      await page.setViewportSize({ width: 390, height: 844 });
      await page.reload();
      await expect(page.locator('[data-piece]')).toHaveCount(1);
      const wide = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1);
      expect(wide).toBe(false);
      await shot(page, 'stage-04-phone-390');
    });
    expect(problems).toEqual([]);
  } finally {
    await request.delete(`/api/v1/projects/${SLUG}`, { headers: WRITE });
  }
});
