import { describe, expect, it } from 'vitest';
import { candidateSlot, clampPart, newPiece, parseSlot, Piece, piecesOf, pieceUrl, removePiece, samePieces, sceneData, withAxis, withTransform, wrapDegrees } from './stage-model';
import { Choice } from '../world/world-models';

const piece = (over: Partial<Piece> = {}): Piece => ({ id: 'p1', entity: 'e-1', slot: 'chosen', position: [0, 0, 0], rotation: [0, 0, 0], scale: [1, 1, 1], ...over });
const files = { chosen: (e: string, s: string) => `/c/${e}/${s}`, candidate: (e: string, r: string, f: string) => `/r/${e}/${r}/${f}` };
const choice = { chosen_at: '2026-12-08T10:00:00' } as Choice;

describe('stage model', () => {
  it('reads a pinned slot into its run and file, and chosen into nothing', () => {
    expect(parseSlot(candidateSlot('run-1', 'attempts/a1/mesh/out.glb'))).toEqual({ runId: 'run-1', candidate: 'attempts/a1/mesh/out.glb' });
    expect(parseSlot('chosen')).toBeNull();
    expect(parseSlot('candidate:nofile')).toBeNull();
  });

  it('serves a chosen piece from the entity\'s current choice, and says nothing when there is none', () => {
    expect(pieceUrl(piece(), files, { 'e-1': choice })).toBe('/c/e-1/mesh?v=2026-12-08T10%3A00%3A00');
    expect(pieceUrl(piece(), files, {})).toBeNull();
    expect(pieceUrl(piece({ slot: candidateSlot('r1', 'x/y.glb') }), files, {})).toBe('/r/e-1/r1/x/y.glb');
  });

  it('follows the chosen file when the choice changes', () => {
    const a = pieceUrl(piece(), files, { 'e-1': choice });
    const b = pieceUrl(piece(), files, { 'e-1': { chosen_at: 'later' } as Choice });
    expect(a).not.toBe(b);
  });

  it('keeps values in the schema range and ignores junk', () => {
    expect(clampPart('scale', 0, 1)).toBe(0.001);
    expect(clampPart('position', 99999, 0)).toBe(10000);
    expect(clampPart('position', NaN, 4)).toBe(4);
  });

  it('wraps rotation into one turn and rounds', () => {
    expect(wrapDegrees(190)).toBe(-170);
    expect(wrapDegrees(-190)).toBe(170);
    expect(wrapDegrees(360)).toBe(0);
    expect(wrapDegrees(90.00049)).toBe(90);
  });

  it('changes one axis and leaves the rest', () => {
    const next = withAxis(piece(), 'position', 2, 3.14159);
    expect(next.position).toEqual([0, 0, 3.142]);
    expect(next.scale).toEqual([1, 1, 1]);
  });

  it('takes a gizmo transform whole', () => {
    const next = withTransform(piece(), { position: [1.23456, 0, -2], rotation: [0, 270, 0], scale: [2, 2, 2] });
    expect(next).toMatchObject({ position: [1.235, 0, -2], rotation: [0, -90, 0], scale: [2, 2, 2] });
  });

  it('adds a piece beside the last, with a fresh id', () => {
    const one = newPiece([], 'e-1', 'chosen');
    expect(one).toMatchObject({ id: 'p1', position: [0, 0, 0] });
    const two = newPiece([one], 'e-2', 'chosen');
    expect(two).toMatchObject({ id: 'p2', position: [1, 0, 0] });
    expect(newPiece([one, { ...two, id: 'p3' }], 'e-3', 'chosen').id).toBe('p4');
    expect(removePiece([one, two], 'p1')).toEqual([two]);
  });

  it('maps a record to pieces and back without loss, keeping other fields', () => {
    const pieces = [piece(), piece({ id: 'p2', slot: candidateSlot('r', 'f.glb'), rotation: [0, 45, 0] })];
    const data = sceneData('Yard', pieces, { brief: 'x', tags: ['a'] });
    expect(data).toMatchObject({ name: 'Yard', brief: 'x', tags: ['a'] });
    expect(piecesOf({ data })).toEqual(pieces);
    expect(samePieces(piecesOf({ data }), pieces)).toBe(true);
    const shuffled = pieces.map((p) => ({ scale: p.scale, rotation: p.rotation, position: p.position, slot: p.slot, entity: p.entity, id: p.id }));
    expect(samePieces(shuffled, pieces)).toBe(true);
    expect(samePieces(pieces.slice(1), pieces)).toBe(false);
  });

  it('drops malformed pieces instead of failing', () => {
    expect(piecesOf({ data: { pieces: [piece(), { id: 'x' }, null, { ...piece({ id: 'p9' }), scale: [1, 1] }] } })).toEqual([piece()]);
    expect(piecesOf({ data: {} })).toEqual([]);
  });
});
