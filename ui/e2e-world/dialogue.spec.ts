import { expect, test, type APIRequestContext, type Page } from '@playwright/test';
import { createHash } from 'node:crypto';
import { cpSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

/**
 * The dialogue page against a real API server: a project is pointed at a copy of the invented shop fixture
 * (core/tests/fixtures/dialogue_world), then the page reads a conversation beside its speakers' headshots,
 * shows a speaker with no headshot as a placeholder, follows a choice to the part it leads to and falls back
 * to one column at phone width. Another test edits a copy (typing, adding, reordering, saving), reads the diff and writes
 * it to the game's file, which is always a copy in a temp folder. With DIALOGUE_GAME_ROOT, DIALOGUE_SPEAKERS, DIALOGUE_DIR and DIALOGUE_PORTRAITS
 * set (paths inside the root), a second test opens a game's own data. Set WORLD_SCREENSHOT_DIR to save screenshots.
 */

const shots = process.env['WORLD_SCREENSHOT_DIR'];
const WRITE = { 'X-Studio-Request': '1' };
const FIXTURE = resolve(__dirname, '..', '..', 'core', 'tests', 'fixtures', 'dialogue_world');

async function shot(page: Page, name: string): Promise<void> {
  if (shots) await page.screenshot({ path: join(shots, `${name}.png`), fullPage: false });
}

/** What a game adapter writes: its own `dialogue` kind (its dialogue files, keyed by `key`), the same id the Studio once used. */
function addGameDialogueKind(kinds: string): void {
  writeFileSync(join(kinds, 'game_dialogue.schema.json'), JSON.stringify({
    $schema: 'https://json-schema.org/draft/2020-12/schema', type: 'object', required: ['key'], properties: { key: { type: 'string' } },
  }));
  const file = join(kinds, 'kinds.json');
  const listed = JSON.parse(readFileSync(file, 'utf8'));
  listed.kinds = listed.kinds.filter((k: { id: string }) => k.id !== 'dialogue');
  listed.kinds.push({ id: 'dialogue', label: 'Dialogue file', plural_label: 'Dialogue files', schema: 'game_dialogue.schema.json', title_field: 'key', icon: 'forum', family: 'script', form: 'branching' });
  writeFileSync(file, JSON.stringify(listed));
}

/** Make a project whose project file names the source, then open it by that file so the file is read. */
async function open(request: APIRequestContext, slug: string, source: object, withGameKind = false): Promise<string> {
  const root = mkdtempSync(join(tmpdir(), 'world-e2e-project-'));
  const folder = join(root, slug);
  const created = await request.post('/api/v1/projects', { headers: WRITE, data: { folder, slug, name: 'Dialogue Demo' } });
  expect(created.status()).toBe(201);
  const file = join(folder, 'studio.project.json');
  writeFileSync(file, JSON.stringify({ ...JSON.parse(readFileSync(file, 'utf8')), dialogue_sources: [source] }));
  if (withGameKind) addGameDialogueKind(join(folder, 'kinds'));
  await request.delete(`/api/v1/projects/${slug}`, { headers: WRITE });
  const opened = await request.post('/api/v1/projects', { headers: WRITE, data: { project_file: file } });
  expect(opened.status(), await opened.text()).toBe(201);
  return root;
}

test('the dialogue page reads a conversation beside headshots and follows a choice', async ({ page, request }) => {
  test.setTimeout(90_000);
  const problems: string[] = [];
  page.on('pageerror', (e) => problems.push(e.message));
  const game = mkdtempSync(join(tmpdir(), 'world-e2e-game-'));
  cpSync(FIXTURE, game, { recursive: true });
  const root = await open(request, 'dialogue-demo', {
    id: 'shop', name: 'Shop', adapter: 'topic-tree', root: game,
    speakers: 'data/residents.json', dialogue: 'data/dialogue', portraits: 'portraits',
  });
  try {
    await page.goto('/dialogue');
    await expect(page.locator('[data-conversation="mara"] app-thumb img')).toBeVisible(); // her face is in the list
    await expect(page.locator('[data-conversation="sign"] .initials')).toBeVisible(); // a conversation with no speaker: initials
    await page.locator('[data-conversation="mara"]').click();
    const chat = page.getByTestId('dialogue-chat');
    await expect(chat).toContainText('Closing soon. What do you need?');
    await expect(chat.locator('.face img').first()).toBeVisible();
    const loaded = await chat.locator('.face img').first().evaluate((img: HTMLImageElement) => img.complete && img.naturalWidth > 0);
    expect(loaded, 'the headshot loads').toBe(true);
    await expect(chat.locator('.narration').first()).toContainText('Mara looks up from the ledger.');
    await expect(chat.locator('[data-block="topic:ledger"]')).toContainText('shop(mara).trust is at least 2');
    await expect(chat.locator('[data-block="topic:errand"]')).toContainText('start_errand errand parcel');
    await shot(page, 'dialogue-01-conversation');

    await chat.locator('[data-block="topic:ledger"] .goes.link').click();
    await expect(chat.locator('[data-block="node:show_ledger"]')).toContainText('Page nine.');
    await expect(chat.locator('[data-block="topic:errand"]')).toContainText('Leads to a part that is not in this conversation');

    await page.locator('[data-conversation="sign"]').click();
    await expect(chat).toContainText('Closed on Sundays.');
    await expect(chat.locator('.face.blank')).toContainText('OS'); // no headshot: initials, never a broken image
    await expect(chat.locator('img')).toHaveCount(0);
    await shot(page, 'dialogue-02-no-headshot');

    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto('/dialogue?source=shop&c=mara');
    await expect(page.getByTestId('dialogue-chat')).toContainText('Closing soon.');
    const wide = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1);
    expect(wide, 'no sideways scrolling at phone width').toBe(false);
    await shot(page, 'dialogue-03-phone');
    expect(problems).toEqual([]);
  } finally {
    await request.delete('/api/v1/projects/dialogue-demo', { headers: WRITE });
    rmSync(root, { recursive: true, force: true });
    rmSync(game, { recursive: true, force: true });
  }
});

test('a project with no dialogue source says how to add one', async ({ page, request }) => {
  const root = mkdtempSync(join(tmpdir(), 'world-e2e-project-'));
  const created = await request.post('/api/v1/projects', { headers: WRITE, data: { folder: join(root, 'no-dialogue'), slug: 'no-dialogue', name: 'No Dialogue' } });
  expect(created.status()).toBe(201);
  try {
    await page.goto('/dialogue');
    await expect(page.getByTestId('dialogue-none')).toContainText('dialogue_sources');
  } finally {
    await request.delete('/api/v1/projects/no-dialogue', { headers: WRITE });
    rmSync(root, { recursive: true, force: true });
  }
});

const sha = (file: string): string => createHash('sha256').update(readFileSync(file)).digest('hex');

test('editing a copy: type, add, reorder, save, read the diff, then write it to the game file', async ({ page, request }) => {
  test.setTimeout(90_000);
  const problems: string[] = [];
  page.on('pageerror', (e) => problems.push(e.message));
  const game = mkdtempSync(join(tmpdir(), 'world-e2e-game-'));
  cpSync(FIXTURE, game, { recursive: true });
  const file = join(game, 'data', 'dialogue', 'mara.json');
  const original = sha(file);
  const root = await open(request, 'dialogue-edit', {
    id: 'shop', name: 'Shop', adapter: 'topic-tree', root: game, writable: true,
    speakers: 'data/residents.json', dialogue: 'data/dialogue', portraits: 'portraits',
  });
  try {
    await page.goto('/dialogue?source=shop&c=mara');
    await page.getByTestId('dialogue-edit-copy').click();
    await expect(page.getByTestId('dialogue-state')).toContainText('Your copy');
    expect(sha(file), 'making a copy writes nothing to the game').toBe(original);

    await page.locator('[data-line="1-0"] textarea').fill('Written down once.');
    await expect(page.getByTestId('dialogue-state')).toContainText('Unsaved changes');
    await page.locator('[data-add-line="0"]').click();
    await page.locator('[data-line="0-3"] textarea').fill('Anything else?');
    await page.locator('[data-add-choice="1"]').click();
    await page.locator('[data-choice="1-2"] .reply-input').fill('Why twice?');
    await page.locator('[data-choice="1-2"] select').selectOption('node:parcel_given');
    await page.locator('[data-choice="1-2"] button[title="Move up"]').click();
    await expect(page.locator('[data-choice="1-1"] .reply-input')).toHaveValue('Why twice?');
    await shot(page, 'dialogue-05-editing');

    await page.getByTestId('dialogue-save').click();
    await expect(page.getByTestId('dialogue-state')).toContainText('Saved as revision 2');

    await page.getByTestId('dialogue-write').click();
    const diff = page.getByTestId('dialogue-diff');
    await expect(diff).toContainText('Written down once.');
    await expect(diff).toContainText('Why twice?');
    await expect(diff).toContainText('Anything else?');
    await shot(page, 'dialogue-06-diff');
    expect(sha(file), 'showing the diff writes nothing to the game').toBe(original);

    await page.getByTestId('dialogue-confirm-write').click();
    await expect(page.getByTestId('dialogue-written')).toContainText('data/dialogue/mara.json');
    expect(sha(file)).not.toBe(original);
    const written = JSON.parse(readFileSync(file, 'utf8'));
    expect(written.topics.ledger.text).toBe('"Written down once."');
    expect(written.greeting.text).toContain('"Anything else?"');
    expect(written.topics.ledger.choices.map((c: { text: string }) => c.text)).toEqual(['Can I see it?', 'Why twice?', 'Never mind.']);
    expect(written.topics.ledger.choices[1]).toEqual({ text: 'Why twice?', next: 'parcel_given' });

    await page.getByTestId('dialogue-write').click();
    await expect(page.getByTestId('dialogue-diff')).toContainText('already says this');
    await page.goto('/dialogue?source=shop&c=mara');
    await expect(page.getByTestId('dialogue-chat')).toContainText('Written down once.');
    expect(problems).toEqual([]);
  } finally {
    await request.delete('/api/v1/projects/dialogue-edit', { headers: WRITE });
    rmSync(root, { recursive: true, force: true });
    rmSync(game, { recursive: true, force: true });
  }
});

test('a read-only source shows the diff but offers no write', async ({ page, request }) => {
  test.setTimeout(60_000);
  const game = mkdtempSync(join(tmpdir(), 'world-e2e-game-'));
  cpSync(FIXTURE, game, { recursive: true });
  const root = await open(request, 'dialogue-ro', {
    id: 'shop', name: 'Shop', adapter: 'topic-tree', root: game,
    speakers: 'data/residents.json', dialogue: 'data/dialogue', portraits: 'portraits',
  });
  try {
    await page.goto('/dialogue?source=shop&c=mara');
    await page.getByTestId('dialogue-edit-copy').click();
    await page.locator('[data-line="1-0"] textarea').fill('Different.');
    await page.getByTestId('dialogue-save').click();
    await page.getByTestId('dialogue-write').click();
    await expect(page.getByTestId('dialogue-diff')).toContainText('Different.');
    await expect(page.getByTestId('dialogue-diff')).toContainText('read-only');
    await expect(page.getByTestId('dialogue-confirm-write')).toBeDisabled();
  } finally {
    await request.delete('/api/v1/projects/dialogue-ro', { headers: WRITE });
    rmSync(root, { recursive: true, force: true });
    rmSync(game, { recursive: true, force: true });
  }
});

const GAME = process.env['DIALOGUE_GAME_ROOT'];
test('a game\'s own conversation is edited and written back, to a copy of its data in a temp folder', async ({ page, request }) => {
  test.skip(!GAME || !process.env['DIALOGUE_CONVERSATION'], 'set DIALOGUE_GAME_ROOT (and DIALOGUE_SPEAKERS, DIALOGUE_DIR, DIALOGUE_PORTRAITS, DIALOGUE_CONVERSATION) to run this');
  test.setTimeout(90_000);
  const speakers = process.env['DIALOGUE_SPEAKERS']!;
  const dialogue = process.env['DIALOGUE_DIR']!;
  const portraits = process.env['DIALOGUE_PORTRAITS']!;
  const id = process.env['DIALOGUE_CONVERSATION']!;
  // Only a copy is ever opened by the Studio: the game's checkout is read for the copy and never written.
  const copy = mkdtempSync(join(tmpdir(), 'world-e2e-game-copy-'));
  for (const path of [speakers, dialogue, portraits]) cpSync(join(GAME!, path), join(copy, path), { recursive: true });
  const real = join(GAME!, dialogue, `${id}.json`);
  const before = sha(real);
  const root = await open(request, 'game-dialogue', {
    id: 'game', name: 'Game', adapter: 'topic-tree', root: copy, writable: true, speakers, dialogue, portraits,
  });
  try {
    await page.setViewportSize({ width: 1280, height: 900 });
    await page.goto(`/dialogue?source=game&c=${id}`);
    await expect(page.getByTestId('dialogue-chat').locator('.face img').first()).toBeVisible();
    await shot(page, 'dialogue-04-game');
    await page.getByTestId('dialogue-edit-copy').click();
    await expect(page.getByTestId('dialogue-state')).toContainText('Your copy');
    await page.locator('[data-line="1-0"] textarea').fill('Patience is the whole of it.');
    await page.locator('[data-add-choice="1"]').click();
    await page.locator('[data-choice="1-2"] .reply-input').fill('Is that so.');
    await page.getByTestId('dialogue-save').click();
    await expect(page.getByTestId('dialogue-state')).toContainText('Saved as revision 2');
    await shot(page, 'dialogue-07-game-editing');
    await page.getByTestId('dialogue-write').click();
    await expect(page.getByTestId('dialogue-diff')).toContainText('Patience is the whole of it.');
    await shot(page, 'dialogue-08-game-diff');
    await page.getByTestId('dialogue-confirm-write').click();
    await expect(page.getByTestId('dialogue-written')).toBeVisible();
    expect(readFileSync(join(copy, dialogue, `${id}.json`), 'utf8')).toContain('Patience is the whole of it.');
    expect(sha(real), 'the real checkout is untouched').toBe(before);
  } finally {
    await request.delete('/api/v1/projects/game-dialogue', { headers: WRITE });
    rmSync(root, { recursive: true, force: true });
    rmSync(copy, { recursive: true, force: true });
  }
});

test('Edit a copy works beside a game kind named dialogue, and a failed copy keeps the conversation on screen', async ({ page, request }) => {
  test.setTimeout(90_000);
  const game = mkdtempSync(join(tmpdir(), 'world-e2e-game-'));
  cpSync(FIXTURE, game, { recursive: true });
  const root = await open(request, 'dialogue-collide', {
    id: 'shop', name: 'Shop', adapter: 'topic-tree', root: game,
    speakers: 'data/residents.json', dialogue: 'data/dialogue', portraits: 'portraits',
  }, true);
  try {
    await page.goto('/dialogue?source=shop&c=sign');
    await page.route('**/conversations/sign/record', (route) =>
      route.fulfill({ status: 422, contentType: 'application/json', body: JSON.stringify({ error: { code: 'invalid', message: 'nope', field: null } }) }));
    await page.getByTestId('dialogue-edit-copy').click();
    await expect(page.getByTestId('dialogue-error')).toContainText('conversation is unchanged');
    await expect(page.getByTestId('dialogue-edit-copy')).toBeVisible();
    await shot(page, 'dialogue-61-failed-copy');
    await page.unroute('**/conversations/sign/record');

    await page.goto('/dialogue?source=shop&c=mara');
    await page.getByTestId('dialogue-edit-copy').click();
    await expect(page.getByTestId('dialogue-state')).toContainText('Your copy');
    await expect(page.getByTestId('dialogue-error')).toHaveCount(0);
    await shot(page, 'dialogue-62-copy-beside-game-kind');
  } finally {
    await request.delete('/api/v1/projects/dialogue-collide', { headers: WRITE });
    rmSync(root, { recursive: true, force: true });
    rmSync(game, { recursive: true, force: true });
  }
});
