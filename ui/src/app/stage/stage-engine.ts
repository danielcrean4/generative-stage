import {
  AmbientLight,
  Box3,
  BoxGeometry,
  Color,
  DirectionalLight,
  GridHelper,
  Group,
  HemisphereLight,
  Mesh,
  MeshStandardMaterial,
  Object3D,
  PCFSoftShadowMap,
  PerspectiveCamera,
  PlaneGeometry,
  Raycaster,
  Scene,
  Vector2,
  Vector3,
  WebGLRenderer,
} from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { TransformControls } from 'three/examples/jsm/controls/TransformControls.js';
import { Transform } from './stage-model';
import { GizmoMode, PieceStatus, StageEngine, StageEngineFactory, StagePiece } from './stage-types';

const BACKGROUND = 0xd7dadf;
const GROUND = 0xc9ccd2;
const GRID_MAIN = 0x8b9099;
const GRID_SIDE = 0xb4b8bf;
const DEG = Math.PI / 180;
const GROUND_SIZE = 40;

interface Entry {
  /** What the gizmo moves: carries the piece's transform. */
  holder: Group;
  url: string | null;
  token: number;
  placeholder: Mesh;
}

function disposeTree(root: Object3D): void {
  root.traverse((node) => {
    const mesh = node as Mesh;
    if (!mesh.isMesh) return;
    mesh.geometry.dispose();
    for (const m of Array.isArray(mesh.material) ? mesh.material : [mesh.material]) m.dispose();
  });
}

class Stage implements StageEngine {
  private readonly renderer: WebGLRenderer;
  private readonly scene = new Scene();
  private readonly camera = new PerspectiveCamera(40, 1, 0.05, 500);
  private readonly orbit: OrbitControls;
  private readonly gizmo: TransformControls;
  private readonly observer: ResizeObserver;
  private readonly entries = new Map<string, Entry>();
  private readonly loader = new GLTFLoader();
  private selected: string | null = null;
  private frame = 0;
  private dirty = true;
  private disposed = false;
  private downAt: { x: number; y: number } | null = null;
  private onSelectCb: (id: string | null) => void = () => undefined;
  private onChangeCb: (id: string, t: Transform) => void = () => undefined;
  private onStatusCb: (id: string, s: PieceStatus) => void = () => undefined;

  constructor(private readonly canvas: HTMLCanvasElement) {
    this.renderer = new WebGLRenderer({ canvas, antialias: true });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = PCFSoftShadowMap;
    this.scene.background = new Color(BACKGROUND);
    this.addLightsAndGround();

    this.orbit = new OrbitControls(this.camera, canvas);
    this.orbit.enableDamping = false;
    this.orbit.maxPolarAngle = Math.PI * 0.495; // stay above the ground
    this.orbit.addEventListener('change', () => (this.dirty = true));
    this.gizmo = new TransformControls(this.camera, canvas);
    this.gizmo.setSize(0.8);
    this.gizmo.addEventListener('change', () => (this.dirty = true));
    this.gizmo.addEventListener('dragging-changed', (e) => (this.orbit.enabled = !(e as unknown as { value: boolean }).value));
    this.gizmo.addEventListener('objectChange', () => this.report());
    this.scene.add(this.gizmo.getHelper());

    canvas.addEventListener('pointerdown', this.pointerDown);
    canvas.addEventListener('pointerup', this.pointerUp);
    this.observer = new ResizeObserver(() => this.resize());
    this.observer.observe(canvas);
    this.resize();
    this.resetView();
    this.frame = requestAnimationFrame(() => this.tick());
  }

  /** The default look: one soft sky light, one key light that casts shadows, a matte ground and a metre grid. */
  private addLightsAndGround(): void {
    this.scene.add(new HemisphereLight(0xffffff, 0x8a8f98, 1.4));
    this.scene.add(new AmbientLight(0xffffff, 0.3));
    const key = new DirectionalLight(0xffffff, 2.4);
    key.position.set(6, 10, 7);
    key.castShadow = true;
    key.shadow.mapSize.set(2048, 2048);
    Object.assign(key.shadow.camera, { left: -12, right: 12, top: 12, bottom: -12, near: 1, far: 40 });
    key.shadow.bias = -0.0005;
    this.scene.add(key);
    const fill = new DirectionalLight(0xffffff, 0.7);
    fill.position.set(-6, 3, -5);
    this.scene.add(fill);
    const ground = new Mesh(new PlaneGeometry(GROUND_SIZE, GROUND_SIZE), new MeshStandardMaterial({ color: GROUND, roughness: 1 }));
    ground.rotation.x = -Math.PI / 2;
    ground.receiveShadow = true;
    ground.name = 'ground';
    this.scene.add(ground);
    const grid = new GridHelper(GROUND_SIZE, GROUND_SIZE, GRID_MAIN, GRID_SIDE);
    grid.position.y = 0.002;
    this.scene.add(grid);
  }

  setPieces(pieces: StagePiece[]): void {
    const ids = new Set(pieces.map((p) => p.id));
    for (const [id, entry] of this.entries) {
      if (ids.has(id)) continue;
      this.remove(id, entry);
    }
    for (const piece of pieces) {
      let entry = this.entries.get(piece.id);
      if (!entry) {
        const placeholder = new Mesh(new BoxGeometry(0.5, 0.5, 0.5), new MeshStandardMaterial({ color: 0x9aa0aa, roughness: 0.9 }));
        placeholder.position.y = 0.25;
        placeholder.castShadow = true;
        const holder = new Group();
        holder.name = piece.id;
        holder.add(placeholder);
        this.scene.add(holder);
        entry = { holder, url: undefined as unknown as string | null, token: 0, placeholder };
        this.entries.set(piece.id, entry);
      }
      this.place(entry.holder, piece.transform);
      if (entry.url !== piece.url) {
        entry.url = piece.url;
        void this.load(piece.id, entry, piece.url);
      }
    }
    this.attach();
    this.dirty = true;
  }

  select(id: string | null): void {
    this.selected = id && this.entries.has(id) ? id : null;
    this.attach();
    this.dirty = true;
  }

  setMode(mode: GizmoMode): void {
    this.gizmo.setMode(mode);
    this.dirty = true;
  }

  resetView(): void {
    const box = new Box3();
    for (const e of this.entries.values()) box.expandByObject(e.holder);
    const empty = box.isEmpty();
    const centre = empty ? new Vector3(0, 0.5, 0) : box.getCenter(new Vector3());
    const radius = empty ? 3 : Math.max(box.getSize(new Vector3()).length() / 2, 0.5);
    const distance = (radius / Math.sin((this.camera.fov * Math.PI) / 360)) * 1.1;
    this.orbit.target.copy(centre);
    this.camera.position.copy(centre).add(new Vector3(0.6, 0.5, 1).normalize().multiplyScalar(distance));
    this.orbit.maxDistance = Math.max(distance * 4, 60);
    this.orbit.update();
    this.dirty = true;
  }

  onSelect(listener: (id: string | null) => void): void {
    this.onSelectCb = listener;
  }
  onChange(listener: (id: string, t: Transform) => void): void {
    this.onChangeCb = listener;
  }
  onStatus(listener: (id: string, s: PieceStatus) => void): void {
    this.onStatusCb = listener;
  }

  dispose(): void {
    this.disposed = true;
    cancelAnimationFrame(this.frame);
    this.canvas.removeEventListener('pointerdown', this.pointerDown);
    this.canvas.removeEventListener('pointerup', this.pointerUp);
    this.observer.disconnect();
    this.gizmo.detach();
    this.gizmo.dispose();
    this.orbit.dispose();
    this.scene.traverse((node) => {
      const mesh = node as Mesh;
      if (!mesh.isMesh) return;
      mesh.geometry.dispose();
      for (const m of Array.isArray(mesh.material) ? mesh.material : [mesh.material]) m.dispose();
    });
    this.renderer.dispose();
    this.renderer.forceContextLoss();
  }

  private place(holder: Group, t: Transform): void {
    holder.position.set(...t.position);
    holder.rotation.set(t.rotation[0] * DEG, t.rotation[1] * DEG, t.rotation[2] * DEG);
    holder.scale.set(...t.scale);
  }

  private remove(id: string, entry: Entry): void {
    if (this.selected === id) this.selected = null;
    this.gizmo.detach();
    this.scene.remove(entry.holder);
    disposeTree(entry.holder);
    this.entries.delete(id);
  }

  private attach(): void {
    const entry = this.selected ? this.entries.get(this.selected) : undefined;
    if (entry) this.gizmo.attach(entry.holder);
    else this.gizmo.detach();
  }

  /** Loads a piece's file in place of its placeholder; the model's base is set on the holder's origin so y = 0 is the ground. */
  private async load(id: string, entry: Entry, url: string | null): Promise<void> {
    const token = ++entry.token;
    const mark = (s: PieceStatus) => {
      if (!this.disposed) this.onStatusCb(id, s);
    };
    this.swap(entry, null);
    if (!url) return mark('error');
    mark('loading');
    try {
      const gltf = await this.loader.loadAsync(url);
      if (this.disposed || token !== entry.token || !this.entries.has(id)) return disposeTree(gltf.scene);
      const model = gltf.scene;
      const box = new Box3().setFromObject(model);
      const centre = box.getCenter(new Vector3());
      model.position.set(-centre.x, -box.min.y, -centre.z);
      model.traverse((n) => {
        const mesh = n as Mesh;
        if (mesh.isMesh) mesh.castShadow = mesh.receiveShadow = true;
      });
      const wrap = new Group();
      wrap.add(model);
      this.swap(entry, wrap);
      mark('ready');
    } catch {
      if (token !== entry.token) return;
      (entry.placeholder.material as MeshStandardMaterial).color.set(0xc0504d);
      entry.placeholder.visible = true;
      mark('error');
    }
    this.dirty = true;
  }

  private swap(entry: Entry, wrap: Group | null): void {
    for (const child of [...entry.holder.children]) {
      if (child === entry.placeholder) continue;
      entry.holder.remove(child);
      disposeTree(child);
    }
    entry.placeholder.visible = wrap === null;
    if (wrap) entry.holder.add(wrap);
  }

  private report(): void {
    const entry = this.selected ? this.entries.get(this.selected) : undefined;
    if (!entry || !this.selected) return;
    const h = entry.holder;
    this.onChangeCb(this.selected, {
      position: [h.position.x, h.position.y, h.position.z],
      rotation: [h.rotation.x / DEG, h.rotation.y / DEG, h.rotation.z / DEG],
      scale: [h.scale.x, h.scale.y, h.scale.z],
    });
  }

  private readonly pointerDown = (e: PointerEvent): void => {
    this.downAt = { x: e.clientX, y: e.clientY };
  };

  /** A click that did not drag picks the piece under it, or nothing. */
  private readonly pointerUp = (e: PointerEvent): void => {
    const start = this.downAt;
    this.downAt = null;
    if (!start || Math.hypot(e.clientX - start.x, e.clientY - start.y) > 4 || this.gizmo.dragging) return;
    const rect = this.canvas.getBoundingClientRect();
    const ndc = new Vector2(((e.clientX - rect.left) / rect.width) * 2 - 1, -((e.clientY - rect.top) / rect.height) * 2 + 1);
    const ray = new Raycaster();
    ray.setFromCamera(ndc, this.camera);
    const hit = ray.intersectObjects([...this.entries.values()].map((en) => en.holder), true)[0];
    let id: string | null = null;
    for (let node: Object3D | null = hit?.object ?? null; node; node = node.parent) {
      if (this.entries.has(node.name) && this.entries.get(node.name)!.holder === node) {
        id = node.name;
        break;
      }
    }
    if (id === null && this.selected !== null && this.gizmo.axis) return; // a click on the gizmo's own handle
    this.select(id);
    this.onSelectCb(id);
  };

  private resize(): void {
    const width = this.canvas.clientWidth;
    const height = this.canvas.clientHeight;
    if (!width || !height) return;
    this.renderer.setSize(width, height, false);
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    this.dirty = true;
  }

  private tick(): void {
    if (this.disposed) return;
    this.frame = requestAnimationFrame(() => this.tick());
    if (this.dirty) {
      this.dirty = false;
      this.renderer.render(this.scene, this.camera);
    }
  }
}

export const createStageEngine: StageEngineFactory = (canvas) => new Stage(canvas);
