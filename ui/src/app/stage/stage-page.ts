import { Component, computed, effect, ElementRef, HostListener, inject, OnDestroy, signal, untracked, viewChild, afterNextRender } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { ActivatedRoute, Router } from '@angular/router';
import { firstValueFrom, map } from 'rxjs';
import { ConfirmService } from '../world/confirm';
import { candidateItems, fitsSlot, baseName } from '../world/profile-model';
import { WorldApi } from '../world/world-api';
import { WorldGate } from '../world/world-gate';
import { WorldProjectService } from '../world/world-project.service';
import { Choice, Entity, WorldApiError } from '../world/world-models';
import { candidateSlot, CHOSEN, newPiece, Part, parseSlot, Piece, piecesOf, pieceUrl, removePiece, replacePiece, samePieces, sceneData, Transform, withAxis, withTransform } from './stage-model';
import { GizmoMode, PieceStatus, STAGE_ENGINE, StageEngine, StagePiece } from './stage-types';

const WORDS = {
  title: 'Stage',
  intro: 'Set models beside each other on a lit ground before they are in the game. Each piece is an entity\'s 3D file: the chosen one, which it follows when the choice changes, or one candidate. A scene is saved as a record, with a history.',
  loading: 'Loading…',
  scene: 'Scene',
  newScene: 'New scene',
  name: 'Name',
  create: 'Create',
  noScenes: 'No scenes yet. Make one to start placing models.',
  canvas: 'Stage view. Click a piece to select it; drag its arrows to move it. Drag empty space to turn the view, scroll to zoom.',
  unavailable: 'The 3D view is not available in this browser.',
  move: 'Move',
  rotate: 'Rotate',
  scale: 'Scale',
  reset: 'Reset view',
  pieces: 'Pieces',
  none: 'Nothing placed yet. Add a model below.',
  add: 'Add a model',
  entity: 'Entity',
  file: '3D file',
  chosenFile: 'The chosen 3D file (follows changes)',
  candidateFile: (name: string) => `Candidate ${name}`,
  noFile: 'This entity has no 3D file yet. Generate one from its profile.',
  addPiece: 'Add to scene',
  remove: 'Remove',
  follows: 'follows the chosen file',
  pinned: (name: string) => `pinned to ${name}`,
  missingFile: 'No 3D file to show',
  position: 'Position (m)',
  rotation: 'Rotation (degrees)',
  scaleLabel: 'Scale',
  axes: ['x', 'y', 'z'],
  save: 'Save',
  unsaved: 'Unsaved changes',
  saved: (n: number) => `Saved as revision ${n}`,
  leaveTitle: 'Leave without saving?',
  leaveMessage: 'This scene has changes that are not saved. If you leave now they are lost.',
  leaveConfirm: 'Leave',
  stay: 'Stay',
  unknownEntity: 'An entity that is no longer in the project',
};

type Source = 'chosen' | string;

/** The Stage: a three.js view of a scene record's pieces, with gizmos to place them and a save back to the record. */
@Component({
  selector: 'app-stage-page',
  imports: [WorldGate],
  styleUrls: ['../world/world-pages.scss', './stage-page.scss'],
  templateUrl: './stage-page.html',
})
export class StagePage implements OnDestroy {
  readonly w = WORDS;
  readonly parts: { part: Part; label: string; step: number }[] = [
    { part: 'position', label: WORDS.position, step: 0.1 },
    { part: 'rotation', label: WORDS.rotation, step: 5 },
    { part: 'scale', label: WORDS.scaleLabel, step: 0.1 },
  ];
  readonly modes: { mode: GizmoMode; label: string }[] = [
    { mode: 'translate', label: WORDS.move },
    { mode: 'rotate', label: WORDS.rotate },
    { mode: 'scale', label: WORDS.scale },
  ];
  private readonly api = inject(WorldApi);
  private readonly world = inject(WorldProjectService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);
  private readonly confirm = inject(ConfirmService);
  private readonly loadEngine = inject(STAGE_ENGINE);
  private readonly canvas = viewChild<ElementRef<HTMLCanvasElement>>('canvas');

  readonly sceneId = toSignal(this.route.queryParamMap.pipe(map((q) => q.get('scene'))), { initialValue: null as string | null });
  readonly status = signal<'loading' | 'ready'>('loading');
  readonly error = signal<string | null>(null);
  readonly scenes = signal<Entity[]>([]);
  readonly entities = signal<Entity[]>([]);
  /** The saved scene record, and the pieces as they are being edited. */
  readonly record = signal<Entity | null>(null);
  readonly pieces = signal<Piece[]>([]);
  private readonly saved = signal<Piece[]>([]);
  /** Each placed entity's chosen 3D choice, so a following piece knows its file. */
  readonly chosen = signal<Record<string, Choice | undefined>>({});
  readonly selected = signal<string | null>(null);
  readonly mode = signal<GizmoMode>('translate');
  readonly statuses = signal<Record<string, PieceStatus>>({});
  readonly engineState = signal<'loading' | 'ready' | 'unavailable'>('loading');
  readonly saveNote = signal<string | null>(null);
  readonly saveError = signal<string | null>(null);
  readonly naming = signal(false);

  // The "add a model" picker
  readonly addEntity = signal('');
  readonly addOptions = signal<{ slot: string; label: string }[]>([]);
  readonly addSlot = signal<Source>(CHOSEN);
  readonly addLoading = signal(false);

  readonly dirty = computed(() => !!this.record() && !samePieces(this.pieces(), this.saved()));
  readonly titles = computed(() => new Map(this.entities().map((e) => [e.id, e.title])));
  readonly pickable = computed(() => this.entities().filter((e) => e.kind !== 'scene' && e.kind !== 'conversation'));
  readonly current = computed(() => this.pieces().find((p) => p.id === this.selected()) ?? null);
  readonly rows = computed(() =>
    this.pieces().map((p) => {
      const pinned = parseSlot(p.slot);
      return {
        piece: p,
        title: this.titles().get(p.entity) ?? WORDS.unknownEntity,
        how: pinned ? WORDS.pinned(baseName(pinned.candidate)) : WORDS.follows,
        status: this.statuses()[p.id] ?? 'loading',
        url: this.urlOf(p),
      };
    }),
  );
  /** The scene as a whole, for tests and for people who use a screen reader. */
  readonly state = computed(() => (this.engineState() !== 'ready' ? this.engineState() : this.rows().some((r) => r.status === 'loading' && r.url) ? 'loading' : 'ready'));

  private engine: StageEngine | null = null;
  private destroyed = false;
  private readonly engineReady = signal(false);
  private loadedFor: string | null = null;

  constructor() {
    afterNextRender(() => void this.start());
    effect(() => {
      const slug = this.world.slug();
      if (slug && this.world.catalogStatus() === 'ready') void this.load(slug, this.sceneId());
    });
    effect(() => {
      const view: StagePiece[] = this.rows().map((r) => ({ id: r.piece.id, url: r.url, transform: r.piece }));
      if (this.engineReady()) untracked(() => this.engine?.setPieces(view));
    });
    effect(() => {
      const id = this.selected();
      if (this.engineReady()) untracked(() => this.engine?.select(id));
    });
    effect(() => {
      const mode = this.mode();
      if (this.engineReady()) untracked(() => this.engine?.setMode(mode));
    });
  }

  ngOnDestroy(): void {
    this.destroyed = true;
    this.engine?.dispose();
    this.engine = null;
  }

  hasUnsavedChanges(): boolean {
    return this.dirty();
  }

  confirmLeave(): Promise<boolean> {
    return this.confirm.ask({ title: WORDS.leaveTitle, message: WORDS.leaveMessage, confirmLabel: WORDS.leaveConfirm, cancelLabel: WORDS.stay });
  }

  @HostListener('window:beforeunload', ['$event'])
  warnBeforeClosing(event: BeforeUnloadEvent): void {
    if (this.dirty()) event.preventDefault();
  }

  private urlOf(p: Piece): string | null {
    const slug = this.world.slug();
    if (!slug) return null;
    return pieceUrl(
      p,
      { chosen: (e, s) => this.api.chosenFileUrl(slug, e, s), candidate: (e, r, f) => this.api.candidateFileUrl(slug, e, r, f) },
      this.chosen(),
    );
  }

  private async start(): Promise<void> {
    const canvas = this.canvas();
    if (!canvas) return;
    try {
      const factory = await this.loadEngine();
      if (this.destroyed) return;
      this.engine = factory(canvas.nativeElement);
      this.engine.onSelect((id) => this.selected.set(id));
      this.engine.onChange((id, t) => this.moved(id, t));
      this.engine.onStatus((id, s) => this.statuses.update((all) => ({ ...all, [id]: s })));
      this.engineState.set('ready');
      this.engineReady.set(true);
    } catch {
      this.engineState.set('unavailable');
    }
  }

  private async load(slug: string, sceneId: string | null): Promise<void> {
    if (this.loadedFor === `${slug}|${sceneId}`) return;
    this.loadedFor = `${slug}|${sceneId}`;
    this.error.set(null);
    try {
      const [scenes, entities] = await Promise.all([firstValueFrom(this.api.entities(slug, { kind: 'scene' })), firstValueFrom(this.api.entities(slug))]);
      this.scenes.set(scenes);
      this.entities.set(entities);
      const record = sceneId ? (scenes.find((s) => s.id === sceneId) ?? null) : null;
      this.open(record);
      if (record) await this.loadChosen(slug, piecesOf(record).map((p) => p.entity));
    } catch (e) {
      this.error.set(e instanceof Error ? e.message : String(e));
    }
    this.status.set('ready');
  }

  private open(record: Entity | null): void {
    const pieces = record ? piecesOf(record) : [];
    this.record.set(record);
    this.pieces.set(pieces);
    this.saved.set(pieces);
    this.selected.set(null);
    this.statuses.set({});
    this.saveNote.set(null);
    this.saveError.set(null);
  }

  /** Reads each entity's chosen 3D file, the one a following piece shows. */
  private async loadChosen(slug: string, ids: string[]): Promise<void> {
    const next = { ...this.chosen() };
    await Promise.all(
      [...new Set(ids)].map(async (id) => {
        try {
          next[id] = (await firstValueFrom(this.api.chosen(slug, id)))['mesh'];
        } catch {
          next[id] = undefined;
        }
      }),
    );
    this.chosen.set(next);
  }

  pick(id: string): void {
    void this.router.navigate([], { queryParams: { scene: id || null } });
  }

  async create(name: string): Promise<void> {
    const slug = this.world.slug();
    const title = name.trim();
    if (!slug || !title) return;
    try {
      const made = await firstValueFrom(this.api.createEntity(slug, 'scene', sceneData(title, [])));
      this.loadedFor = null;
      this.naming.set(false);
      this.pick(made.id);
    } catch (e) {
      this.error.set(e instanceof Error ? e.message : String(e));
    }
  }

  setMode(mode: GizmoMode): void {
    this.mode.set(mode);
  }

  resetView(): void {
    this.engine?.resetView();
  }

  select(id: string | null): void {
    this.selected.set(id);
  }

  /** A gizmo moved a piece. */
  private moved(id: string, t: Transform): void {
    const piece = this.pieces().find((p) => p.id === id);
    if (piece) this.pieces.update((all) => replacePiece(all, withTransform(piece, t)));
  }

  setAxis(part: Part, axis: 0 | 1 | 2, event: Event): void {
    const piece = this.current();
    if (!piece) return;
    const input = event.target as HTMLInputElement;
    const value = input.valueAsNumber;
    const next = withAxis(piece, part, axis, value);
    this.pieces.update((all) => replacePiece(all, next));
    input.value = String(next[part][axis]); // show what was kept when the typed number was out of range
  }

  text(event: Event): string {
    return (event.target as HTMLInputElement | HTMLSelectElement).value;
  }

  // Adding a piece
  async chooseEntity(id: string): Promise<void> {
    this.addEntity.set(id);
    this.addOptions.set([]);
    this.addSlot.set(CHOSEN);
    const slug = this.world.slug();
    if (!id || !slug) return;
    this.addLoading.set(true);
    try {
      const [chosen, jobs, choices] = await Promise.all([firstValueFrom(this.api.chosen(slug, id)), firstValueFrom(this.api.jobs(slug, id)), firstValueFrom(this.api.choices(slug, id))]);
      const options: { slot: string; label: string }[] = [];
      if (chosen['mesh']) options.push({ slot: CHOSEN, label: WORDS.chosenFile });
      for (const c of candidateItems(jobs, choices).filter((c) => fitsSlot(c, 'mesh'))) {
        options.push({ slot: candidateSlot(c.runId, c.candidate), label: WORDS.candidateFile(`${baseName(c.candidate)} (${c.runId})`) });
      }
      this.addOptions.set(options);
      this.addSlot.set(options[0]?.slot ?? CHOSEN);
    } catch (e) {
      this.error.set(e instanceof Error ? e.message : String(e));
    }
    this.addLoading.set(false);
  }

  async addPiece(): Promise<void> {
    const slug = this.world.slug();
    const entity = this.addEntity();
    if (!slug || !entity || !this.record()) return;
    const piece = newPiece(this.pieces(), entity, this.addSlot());
    await this.loadChosen(slug, [entity]);
    this.pieces.update((all) => [...all, piece]);
    this.selected.set(piece.id);
    this.addEntity.set('');
    this.addOptions.set([]);
  }

  removeSelected(id: string): void {
    this.pieces.update((all) => removePiece(all, id));
    if (this.selected() === id) this.selected.set(null);
  }

  async save(): Promise<void> {
    const slug = this.world.slug();
    const record = this.record();
    if (!slug || !record) return;
    this.saveError.set(null);
    try {
      const entity = await firstValueFrom(this.api.updateEntity(slug, record.id, record.revision, sceneData(record.title, this.pieces(), record.data)));
      this.record.set(entity);
      this.saved.set(piecesOf(entity));
      this.scenes.update((all) => all.map((s) => (s.id === entity.id ? entity : s)));
      this.saveNote.set(WORDS.saved(entity.revision));
    } catch (e) {
      this.saveError.set(e instanceof WorldApiError ? `${e.message}${e.field ? ` (${e.field})` : ''}` : String(e));
    }
  }
}
