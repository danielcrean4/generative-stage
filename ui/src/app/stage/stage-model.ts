import { Choice, Entity, JsonObject } from '../world/world-models';

/** x, y, z. */
export type Vec3 = [number, number, number];

/** One model placed in a scene. Rotation is in degrees; position in metres; scale per axis. */
export interface Piece {
  id: string;
  entity: string;
  /** `chosen` follows the entity's chosen 3D file; `candidate:<run>/<file>` pins one candidate. */
  slot: string;
  position: Vec3;
  rotation: Vec3;
  scale: Vec3;
}

export type Transform = Pick<Piece, 'position' | 'rotation' | 'scale'>;
export type Part = keyof Transform;
export const CHOSEN = 'chosen';
const MESH_SLOT = 'mesh';
const LIMITS: Record<Part, [number, number]> = { position: [-10000, 10000], rotation: [-360, 360], scale: [0.001, 1000] };

export function candidateSlot(runId: string, candidate: string): string {
  return `candidate:${runId}/${candidate}`;
}

/** Splits a pinned slot into its run and file; null for `chosen`. */
export function parseSlot(slot: string): { runId: string; candidate: string } | null {
  if (!slot.startsWith('candidate:')) return null;
  const rest = slot.slice('candidate:'.length);
  const cut = rest.indexOf('/');
  return cut > 0 ? { runId: rest.slice(0, cut), candidate: rest.slice(cut + 1) } : null;
}

/** Where a piece's file is served, given the file routes of the API and what the entity has chosen. */
export function pieceUrl(
  piece: Piece,
  files: { chosen(entity: string, slot: string): string; candidate(entity: string, run: string, file: string): string },
  chosen: Record<string, Choice | undefined>,
): string | null {
  const pinned = parseSlot(piece.slot);
  if (pinned) return files.candidate(piece.entity, pinned.runId, pinned.candidate);
  const choice = chosen[piece.entity];
  return choice ? `${files.chosen(piece.entity, MESH_SLOT)}?v=${encodeURIComponent(choice.chosen_at)}` : null;
}

/** A value kept inside what the schema allows; anything that is not a number reads as the fallback. */
export function clampPart(part: Part, value: number, fallback: number): number {
  if (!Number.isFinite(value)) return fallback;
  const [lo, hi] = LIMITS[part];
  return Math.min(hi, Math.max(lo, value));
}

/** Rounds to 3 decimals so a dragged value reads and saves cleanly. */
export function tidy(value: number): number {
  return Math.round(value * 1000) / 1000;
}

/** Rotation read back from a gizmo is any angle; the schema keeps -360..360. */
export function wrapDegrees(value: number): number {
  const wrapped = ((((value + 180) % 360) + 360) % 360) - 180;
  return tidy(wrapped);
}

export function withAxis(piece: Piece, part: Part, axis: 0 | 1 | 2, value: number): Piece {
  const next = [...piece[part]] as Vec3;
  next[axis] = tidy(clampPart(part, value, piece[part][axis]));
  return { ...piece, [part]: next };
}

export function withTransform(piece: Piece, t: Transform): Piece {
  return {
    ...piece,
    position: t.position.map((v) => tidy(clampPart('position', v, 0))) as Vec3,
    rotation: t.rotation.map((v) => wrapDegrees(v)) as Vec3,
    scale: t.scale.map((v) => tidy(clampPart('scale', v, 1))) as Vec3,
  };
}

/** A new piece beside the others: one metre along x from the last one, so it does not hide inside it. */
export function newPiece(pieces: Piece[], entity: string, slot: string): Piece {
  let n = pieces.length + 1;
  while (pieces.some((p) => p.id === `p${n}`)) n++;
  const last = pieces[pieces.length - 1];
  return { id: `p${n}`, entity, slot, position: last ? [tidy(last.position[0] + 1), 0, last.position[2]] : [0, 0, 0], rotation: [0, 0, 0], scale: [1, 1, 1] };
}

export function removePiece(pieces: Piece[], id: string): Piece[] {
  return pieces.filter((p) => p.id !== id);
}

export function replacePiece(pieces: Piece[], next: Piece): Piece[] {
  return pieces.map((p) => (p.id === next.id ? next : p));
}

/** The scene record's data for a name and its pieces (what the schema holds; `tags` and `brief` ride along unchanged). */
export function sceneData(name: string, pieces: Piece[], previous?: JsonObject): JsonObject {
  return { ...(previous ?? {}), name, pieces: pieces.map((p) => ({ ...p })) } as unknown as JsonObject;
}

/** The pieces held in a scene record, dropping anything malformed rather than failing the page. */
export function piecesOf(entity: Pick<Entity, 'data'>): Piece[] {
  const list = (entity.data as { pieces?: unknown }).pieces;
  if (!Array.isArray(list)) return [];
  const vec = (v: unknown): v is Vec3 => Array.isArray(v) && v.length === 3 && v.every((n) => typeof n === 'number');
  return list.filter(
    (p): p is Piece => !!p && typeof p.id === 'string' && typeof p.entity === 'string' && typeof p.slot === 'string' && vec(p.position) && vec(p.rotation) && vec(p.scale),
  );
}

export function samePieces(a: Piece[], b: Piece[]): boolean {
  const key = (p: Piece) => JSON.stringify([p.id, p.entity, p.slot, p.position, p.rotation, p.scale]); // the server may reorder keys
  return a.length === b.length && a.every((p, i) => key(p) === key(b[i]));
}
