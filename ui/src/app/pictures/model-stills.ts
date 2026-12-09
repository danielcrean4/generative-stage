import { Injectable, inject } from '@angular/core';
import { VIEWER_ENGINE, ViewerEngine } from '../viewer/viewer-types';

const SIZE = 256;

/**
 * A still picture of a 3D file, for tiles and list rows that would otherwise be a grey box (#56). One hidden
 * canvas and one engine draw every model in turn, and each answer is kept, so a list of many models loads
 * each file once and never holds more than one WebGL context. Resolves null when the file or the engine
 * cannot be used; the caller then shows initials.
 */
@Injectable({ providedIn: 'root' })
export class ModelStills {
  private readonly loadEngine = inject(VIEWER_ENGINE);
  private readonly done = new Map<string, Promise<string | null>>();
  private engine: Promise<ViewerEngine | null> | null = null;
  private queue: Promise<unknown> = Promise.resolve();

  still(url: string): Promise<string | null> {
    let found = this.done.get(url);
    if (!found) {
      found = this.queue.then(() => this.draw(url));
      this.queue = found;
      this.done.set(url, found);
    }
    return found;
  }

  private async draw(url: string): Promise<string | null> {
    try {
      this.engine ??= this.loadEngine().then((factory) => factory(document.createElement('canvas')));
      const engine = await this.engine;
      if (!engine) return null;
      await engine.load(url);
      return engine.snapshot(SIZE);
    } catch {
      return null;
    }
  }
}
