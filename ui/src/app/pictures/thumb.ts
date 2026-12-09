import { Component, effect, inject, input, signal, untracked } from '@angular/core';
import { ModelStills } from './model-stills';

/** Up to two letters for a record with no picture: "Nora Finch" is "NF". */
export function initialsOf(name: string): string {
  const words = name.trim().split(/\s+/).filter(Boolean);
  if (words.length === 0) return '?';
  const letters = words.length === 1 ? [...words[0]].slice(0, 2) : [words[0], words[words.length - 1]].map((w) => [...w][0]);
  return letters.join('').toUpperCase();
}

/**
 * The picture beside a record's name in every list: the image, a still drawn from its 3D file, or its
 * initials when it has neither. The size is the host's: give the element a width and height.
 */
@Component({
  selector: 'app-thumb',
  template: `
    @if (shown(); as url) {
      <img [src]="url" alt="" loading="lazy" (error)="broken.set(true)" />
    } @else {
      <span class="initials" aria-hidden="true">{{ initials() }}</span>
    }
  `,
  styles: `
    :host { display: inline-flex; align-items: center; justify-content: center; overflow: hidden; border-radius: 6px; background: var(--mat-sys-surface-container-high, #2a2d33); flex: none; }
    img { width: 100%; height: 100%; object-fit: cover; display: block; }
    .initials { font-weight: 600; letter-spacing: 0.03em; color: var(--mat-sys-on-surface-variant, #aab); font-size: 1.1em; }
  `,
  host: { '[attr.data-thumb]': 'state()' },
})
export class Thumb {
  /** The file's URL, or null for a record with none. */
  readonly src = input<string | null>(null);
  /** What the file is: an image, or a 3D file to draw a still of. */
  readonly type = input<'image' | 'model' | null>('image');
  /** The record's name, for the initials. */
  readonly name = input('');

  private readonly stills = inject(ModelStills);
  protected readonly broken = signal(false);
  private readonly drawn = signal<string | null>(null);

  protected shown = () => {
    if (this.broken()) return null;
    return this.type() === 'model' ? this.drawn() : this.src();
  };
  protected initials = () => initialsOf(this.name());
  protected state = () => (this.shown() ? this.type() : 'none');

  constructor() {
    effect(() => {
      const url = this.src();
      const type = this.type();
      untracked(() => {
        this.broken.set(false);
        this.drawn.set(null);
        if (url && type === 'model') {
          void this.stills.still(url).then((still) => {
            if (url === this.src()) this.drawn.set(still);
          });
        }
      });
    });
  }
}
