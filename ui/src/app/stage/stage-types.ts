import { InjectionToken } from '@angular/core';
import { Transform } from './stage-model';

export type GizmoMode = 'translate' | 'rotate' | 'scale';
export type PieceStatus = 'loading' | 'ready' | 'error';

/** What the engine needs to show one piece: where its file is (null when there is none) and where it stands. */
export interface StagePiece {
  id: string;
  url: string | null;
  transform: Transform;
}

/** The part of the Stage that touches WebGL. The page works against this; tests provide a fake. */
export interface StageEngine {
  /** Makes the scene show exactly these pieces: loads new or changed files, moves the rest, drops the gone. */
  setPieces(pieces: StagePiece[]): void;
  select(id: string | null): void;
  setMode(mode: GizmoMode): void;
  /** Frames every piece (or the empty ground). */
  resetView(): void;
  onSelect(listener: (id: string | null) => void): void;
  /** A piece moved by its gizmo. */
  onChange(listener: (id: string, transform: Transform) => void): void;
  onStatus(listener: (id: string, status: PieceStatus) => void): void;
  dispose(): void;
}

export type StageEngineFactory = (canvas: HTMLCanvasElement) => StageEngine;

/** Like VIEWER_ENGINE: three.js loads on first use as its own chunk. */
export const STAGE_ENGINE = new InjectionToken<() => Promise<StageEngineFactory>>('STAGE_ENGINE', {
  providedIn: 'root',
  factory: () => async () => (await import('./stage-engine')).createStageEngine,
});
