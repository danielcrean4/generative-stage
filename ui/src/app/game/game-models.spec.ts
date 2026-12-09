import { describe, expect, it } from 'vitest';
import { CopyChange, GameSource, GameStatus, changeWords, copiesBehind, draftOf, gameLine, rawSource } from './game-models';

const source = (over: Partial<GameSource> = {}): GameSource => ({
  id: 'shop', name: 'Shop', adapter: 'topic-tree', root: '/g', writable: false, speakers: 'a.json', dialogue: 'd', portraits: null,
  commit: 'abc1234', dirty: false, newest_change: null, copies: { total: 2, behind: 1 }, ...over,
});

describe('game folder models', () => {
  it('says nothing for a project with no game folder', () => {
    expect(gameLine(null)).toBeNull();
    expect(gameLine({ read_at: '', sources: [] })).toBeNull();
  });

  it('names the folder and commit and counts the copies that are behind', () => {
    const status: GameStatus = { read_at: '', sources: [source(), source({ id: 'b', copies: { total: 1, behind: 2 } })] };
    expect(gameLine(status)).toEqual({ text: 'Game data read live from /g at abc1234 and 1 more', behind: 3 });
    expect(copiesBehind(status)).toBe(3);
    expect(gameLine({ read_at: '', sources: [source({ commit: null })] })?.text).toBe('Game data read live from /g');
    expect(gameLine({ read_at: '', sources: [source({ dirty: true })] })?.text).toContain('(with changes)');
  });

  it('turns a source into a form and back, leaving out an empty headshot folder', () => {
    const draft = draftOf(source());
    expect(draft.portraits).toBe('');
    expect(rawSource(draft)).toEqual({ id: 'shop', name: 'Shop', adapter: 'topic-tree', root: '/g', speakers: 'a.json', dialogue: 'd', writable: false });
    expect(rawSource({ ...draft, portraits: ' faces ' })['portraits']).toBe('faces');
  });

  it('describes a change in words', () => {
    const base: CopyChange = { record: 'r', conversation: 'c', title: 'T', revision: 1, edited: false, updated_at: '', state: 'changed', blocks: { changed: ['a', 'b'], added: ['c'] } };
    expect(changeWords(base)).toBe('Parts: 2 changed, 1 added');
    expect(changeWords({ ...base, blocks: {} })).toBe('Speakers or title changed');
    expect(changeWords({ ...base, state: 'removed' })).toContain('gone');
  });
});
