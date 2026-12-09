import { Component, computed, inject } from '@angular/core';
import { RouterLink } from '@angular/router';
import { gameLine } from './game-models';
import { GameStatusService } from './game-status.service';

/** The line under the toolbar on every page: where the game data is, and a warning when copies are behind it. */
@Component({
  selector: 'app-game-line',
  imports: [RouterLink],
  styles: `
    .game-line { display: flex; gap: 0.75rem; flex-wrap: wrap; align-items: baseline; padding: 0.25rem 1rem; font-size: 0.8rem; overflow-wrap: anywhere; background: var(--mat-sys-surface-container); }
    .behind { color: var(--mat-sys-error); }
    .muted { opacity: 0.7; }
  `,
  template: `
    @if (line(); as l) {
      <div class="game-line" data-testid="game-line">
        <span class="muted">{{ l.text }}</span>
        @if (l.behind) {
          <a class="behind" routerLink="/game" data-testid="game-behind">{{ l.behind }} {{ l.behind === 1 ? 'copy is' : 'copies are' }} behind the game. Re-import</a>
        }
      </div>
    }
  `,
})
export class GameLine {
  private readonly game = inject(GameStatusService);
  readonly line = computed(() => gameLine(this.game.status()));
}
