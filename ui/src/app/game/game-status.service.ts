import { Injectable, effect, inject, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { WorldApi } from '../world/world-api';
import { WorldProjectService } from '../world/world-project.service';
import { GameStatus } from './game-models';

/** How the current project stands against its game folder; the line under the toolbar and the Game page read it. */
@Injectable({ providedIn: 'root' })
export class GameStatusService {
  private readonly api = inject(WorldApi);
  private readonly world = inject(WorldProjectService);
  readonly status = signal<GameStatus | null>(null);
  private token = 0;

  constructor() {
    effect(() => {
      const slug = this.world.slug();
      this.status.set(null);
      if (slug) void this.refresh(slug);
    });
  }

  /** Read the status again (after a change); a project that cannot answer shows no line. */
  async refresh(slug = this.world.slug()): Promise<void> {
    if (!slug) return;
    const mine = ++this.token;
    try {
      const status = await firstValueFrom(this.api.game(slug));
      if (mine === this.token) this.status.set(status);
    } catch {
      if (mine === this.token) this.status.set(null);
    }
  }

  set(status: GameStatus): void {
    this.token++;
    this.status.set(status);
  }
}
