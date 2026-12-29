import { Component, useEffect, useImperativeHandle, useMemo, useRef, useState, type ComponentType, type KeyboardEvent, type PointerEvent, type ReactNode, type Ref } from "react";
import { Canvas, extend, invalidate, useFrame, type RootState } from "@react-three/fiber";
import { BoxGeometry, DirectionalLight, DoubleSide, Group, LoaderUtils, LoadingManager, Mesh, MeshBasicMaterial, NeutralToneMapping, Object3D, PlaneGeometry, PMREMGenerator, ShadowMaterial, Vector3, type Material, type PerspectiveCamera, type Texture } from "three";
import { DRACOLoader } from "three/addons/loaders/DRACOLoader.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { useLocation } from "react-router";
import { useCart } from "./cart";
import { askedModel, loseWhenDrawn, unlessQuiet } from "./live-model";
import { frame, nearestTurn, parseOrbit, settle, type Framing, type Orbit } from "./model-camera";

// The elements of this file, src/ar.tsx and the AR library: the production build has no others, see vite.config.ts.
extend({ BoxGeometry, DirectionalLight, Group, Mesh, MeshBasicMaterial, PlaneGeometry, ShadowMaterial });

export type ModelSceneHandle = { turn: (orbit: string) => void };

function ownLightingLookup(...roots: (Object3D | undefined)[]) {
  let lookup: Texture | undefined;
  const materials = new Set(roots.flatMap((root) => {
    const found: Material[] = [];
    root?.traverse((part) => {
      if (part instanceof Mesh) found.push(...(Array.isArray(part.material) ? part.material : [part.material]));
    });
    return found;
  }));
  const restore = [...materials].map((material) => {
    const compile = material.onBeforeCompile;
    material.onBeforeCompile = (shader, renderer) => {
      compile.call(material, shader, renderer);
      const uniform = shader.uniforms.dfgLUT;
      if (!uniform) return;
      Object.defineProperty(uniform, "value", {
        get: () => lookup,
        set: (shared: Texture) => { lookup ??= shared.clone(); },
      });
    };
    return () => { material.onBeforeCompile = compile; };
  });
  return () => { lookup?.dispose(); restore.forEach((reset) => reset()); };
}

/** Reads one glTF file. The decoder is served from this host because the CSP blocks the default CDN. */
async function readModel(src: string, manager: LoadingManager) {
  const draco = new DRACOLoader(manager).setDecoderPath("/draco/");
  try {
    const loader = new GLTFLoader(manager).setDRACOLoader(draco);
    const { signal } = manager.abortController;
    const { scene, parser } = await unlessQuiet(async (heard) => {
      const file = await askedModel(src, heard, signal);
      signal.throwIfAborted();
      return file ? loader.parseAsync(file, LoaderUtils.extractUrlBase(src)) : loader.loadAsync(src, heard);
    });
    // Words on a tyre or a tube are seen at a flat angle.
    for (const texture of await parser.getDependencies("texture") as Texture[]) texture.anisotropy = 8;
    scene.traverse((part) => {
      if (!(part instanceof Mesh)) return;
      part.castShadow = true;
      // The shadow light stands inside the product and sees some parts from their back.
      part.material.shadowSide = DoubleSide;
    });
    return scene;
  } finally {
    // A request that hangs would also hold the next try: three.js asks for a file once at a time.
    manager.abort();
    draco.dispose();
  }
}

/** React Three Fiber throws in render when the browser gives it no WebGL. */
class Guard extends Component<{ onError: () => void; children: ReactNode }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidCatch() {
    this.props.onError();
  }
  render() {
    return this.state.failed ? null : this.props.children;
  }
}

const point = new Vector3();

/** Moves the camera towards its goal, and the hotspots with it. */
function Rig({ goal, now, framing, fov, fill, decay, hotspots, onRest }: {
  goal: { current: Orbit }; now: { current: Orbit }; framing: Framing; fov: number; fill?: number; decay: number; hotspots: { current: HTMLElement | null };
  onRest: () => void;
}) {
  const speed = useRef({ theta: 0, phi: 0 });
  const moving = useRef(false);
  // The parts of a bike arrive on their own time and need a frame to find their place.
  useEffect(() => invalidate());
  useFrame(({ camera, gl, size }, delta) => {
    if (gl.xr.isPresenting) return;
    const lens = camera as PerspectiveCamera;
    // After a rest the clock counts the whole rest as one step. A long step is real: a slow device needs fewer frames, not more time.
    const step = moving.current ? delta : 1 / 60;
    moving.current = false;
    for (const angle of ["theta", "phi"] as const) {
      [now.current[angle], speed.current[angle]] = settle(now.current[angle], goal.current[angle], speed.current[angle], step, decay);
      moving.current ||= now.current[angle] !== goal.current[angle];
    }
    const distance = now.current.distance ?? framing.distance;
    lens.position.setFromSphericalCoords(distance, now.current.phi, now.current.theta).add(framing.centre);
    lens.lookAt(framing.centre);
    // A stage narrower than the model needs a wider look.
    const bounds = framing.orbitBounds;
    const halfHeight = fill && bounds ? Math.max(bounds.width * size.height / size.width, bounds.height) / fill
      : Math.tan(fov * Math.PI / 360) * Math.max(1, framing.aspect * size.height / size.width);
    lens.fov = 2 * Math.atan(halfHeight) * 180 / Math.PI;
    lens.near = distance / 100;
    lens.far = distance * 10;
    lens.updateProjectionMatrix();
    lens.updateMatrixWorld();
    for (const spot of hotspots.current?.querySelectorAll<HTMLElement>("[data-position]") ?? []) {
      const [x, y, z] = spot.dataset.position!.split(" ").map(Number);
      point.set(x, y, z).project(lens);
      spot.style.transform = `translate(-50%, -50%) translate(${(point.x + 1) / 2 * size.width}px, ${(1 - point.y) / 2 * size.height}px)`;
    }
    if (moving.current) invalidate(); else onRest();
  });
  return null;
}

/**
 * One product in 3D. `orbit` is where the camera stands: two angles and a distance in metres or "auto", see `models`.
 * With `label` the visitor can turn it, by drag or arrow keys; without it, it is decoration.
 * After a turn `nameSide` tells a screen reader what is in view.
 * Children with data-position="x y z", in metres, stay at that point of the model.
 */
export function ModelScene({ src, label, nameSide, orbit, fov = 30, fill, pitchRange, decay, shadow, className, ar, asked, onLoad, onError, ref, children }: {
  src: string; label?: string; nameSide?: (theta: number, phi: number) => string; orbit: string; fov?: number; fill?: number; pitchRange?: readonly [number, number]; /** Milliseconds; 0 jumps. */ decay: number; shadow?: boolean; className: string;
  /** The part that shows the model on the visitor's floor, and the words of its way out. */
  ar?: { Ar: ComponentType<{ foot: Vector3; leave: string; children: ReactNode }>; leave: string };
  /** The visitor asked for 3D, so it does not wait for a cart change. */
  asked?: boolean;
  onLoad: () => void; onError: () => void; ref?: Ref<ModelSceneHandle>; children?: ReactNode;
}) {
  const host = useRef<HTMLDivElement>(null);
  const hotspots = useRef<HTMLDivElement>(null);
  const goal = useRef<Orbit>(null!);
  goal.current ??= parseOrbit(orbit);
  const now = useRef<Orbit>(null!);
  now.current ??= parseOrbit(orbit);
  const [model, setModel] = useState<Object3D>();
  const { busy } = useCart();
  const [late, setLate] = useState(false);
  const location = useLocation();
  const [started, setStarted] = useState(false);
  const [created, setCreated] = useState(false);
  const [drawing, setDrawing] = useState(false);
  const framing = useMemo(() => model && frame(model, fov, pitchRange), [model, fov, pitchRange]);
  const [ground] = useState(() => new Object3D());
  const drag = useRef<[x: number, y: number] | null>(null);
  const side = () => nameSide?.(goal.current.theta, goal.current.phi);
  const seen = useRef<string>(undefined);
  seen.current ??= side();
  const [news, setNews] = useState<string>();

  function turn(next: string) {
    goal.current = parseOrbit(next);
    // After a drag of several turns it goes back the short way.
    now.current.theta = nearestTurn(now.current.theta, goal.current.theta);
    if (host.current) host.current.dataset.orbit = next;
    invalidate();
  }
  useImperativeHandle(ref, () => ({ turn }), []);
  useEffect(() => turn(orbit), [orbit]);

  useEffect(() => {
    let current = true;
    const manager = new LoadingManager();
    readModel(src, manager).then((scene) => { if (current) setModel(scene); }, () => { if (current) onError(); });
    // A page that is left does not go on to unpack its model.
    return () => { current = false; manager.abort(); };
  }, [src]);

  // A cart change that hangs holds the 3D for eight seconds at most.
  useEffect(() => {
    if (!busy) return setLate(false);
    const timer = setTimeout(() => setLate(true), 8000);
    return () => clearTimeout(timer);
  }, [busy]);
  const held = busy && !late && !asked;

  // Without a graphics card the canvas and then its first drawing each block the page for seconds. Before each of them a running
  // cart change gets its answer on the screen, and a clicked link its page: the address changes at the click, and this page stays
  // until the code of the next one is here.
  useEffect(() => {
    if (!model || drawing || held || started && !created) return;
    const go = () => { if (window.location.pathname === location.pathname) (created ? setDrawing : setStarted)(true); };
    let painted: number | undefined;
    const next = requestAnimationFrame(() => { painted = window.setTimeout(go); });
    // The way back before the next page is here: the router does not draw this page again.
    window.addEventListener("popstate", go);
    return () => { cancelAnimationFrame(next); clearTimeout(painted); window.removeEventListener("popstate", go); };
  }, [model, held, started, created, drawing, location]);

  function push(theta: number, phi: number) {
    goal.current.theta += theta;
    goal.current.phi = Math.min(Math.PI * 7 / 8, Math.max(.01, goal.current.phi + phi));
    invalidate();
  }
  function onKeyDown(event: KeyboardEvent) {
    const [theta, phi] = { ArrowLeft: [1, 0], ArrowRight: [-1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] }[event.key] ?? [];
    if (theta === undefined || phi === undefined) return;
    event.preventDefault();
    push(theta * Math.PI / 8, phi * Math.PI / 8);
  }
  function onPointerDown(event: PointerEvent) {
    if (!event.isPrimary || event.button) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    drag.current = [event.clientX, event.clientY];
  }
  function onPointerMove(event: PointerEvent) {
    if (!drag.current || !event.isPrimary) return;
    const scale = 2 * Math.PI / event.currentTarget.clientHeight;
    push((drag.current[0] - event.clientX) * scale, (drag.current[1] - event.clientY) * scale);
    drag.current = [event.clientX, event.clientY];
  }
  /** Names the side once the turn is over, and only when it is another side. */
  function rest() {
    if (drag.current || side() === seen.current) return;
    seen.current = side();
    setNews(seen.current);
  }
  const drop = () => { drag.current = null; rest(); };

  function onCreated({ gl, scene }: RootState) {
    const room = new RoomEnvironment();
    const releaseLookup = ownLightingLookup(room, model);
    const light = new PMREMGenerator(gl);
    let environment: ReturnType<PMREMGenerator["fromScene"]> | undefined;
    const lose = gl.forceContextLoss;
    gl.forceContextLoss = () => {
      gl.forceContextLoss = lose;
      loseWhenDrawn(gl, () => {
        releaseLookup();
        environment?.dispose();
        lose();
      });
    };
    try {
      // At the default size of 256 a computer without a graphics card stands still for seconds; the products look the same.
      environment = light.fromScene(room, .04, .1, 100, { size: 128 });
      scene.environment = environment.texture;
    } finally {
      light.dispose();
      room.dispose();
    }
    setCreated(true);
    // Leaving the page also loses the context, after the element is gone.
    gl.domElement.addEventListener("webglcontextlost", () => { if (host.current) onError(); }, { once: true });
    scene.onAfterRender = () => {
      scene.onAfterRender = () => {};
      if (!host.current) return;
      host.current.dataset.triangles = String(gl.info.render.triangles);
      onLoad();
    };
  }

  const space = model && framing && <>
    <primitive object={model} />
    {shadow && <>
      <primitive object={ground} position={framing.foot} />
      {/* It adds no light, only a soft shadow of the lower half of the product: what is higher is too far from the ground. */}
      <directionalLight castShadow intensity={0} position={framing.centre} target={ground}
        shadow-mapSize={[256, 256]} shadow-radius={10} shadow-blurSamples={16} shadow-bias={-.002} shadow-camera-left={-framing.reach * 1.5} shadow-camera-right={framing.reach * 1.5} shadow-camera-top={framing.reach * 1.5} shadow-camera-bottom={-framing.reach * 1.5}
        shadow-camera-near={0} shadow-camera-far={framing.reach * 2} />
      <mesh receiveShadow rotation-x={-Math.PI / 2} position={framing.foot} scale={framing.reach * 3}><planeGeometry /><shadowMaterial opacity={.3} /></mesh>
    </>}
  </>;
  return <div ref={host} className={className} data-orbit={orbit} aria-hidden={!label || undefined}>
    <div className="model-canvas" {...label && { role: "application", "aria-label": label, tabIndex: 0, onKeyDown, onPointerDown, onPointerMove, onPointerUp: drop, onPointerCancel: drop }}>
      {space && started && <Guard onError={onError}>
        <Canvas frameloop={drawing ? "demand" : "never"} dpr={[1, 2]} shadows={shadow && "variance"} resize={{ scroll: false }} gl={{ toneMapping: NeutralToneMapping }} onCreated={onCreated}>
          {ar ? <ar.Ar foot={framing.foot} leave={ar.leave}>{space}</ar.Ar> : space}
          <Rig goal={goal} now={now} framing={framing} fov={fov} fill={fill} decay={decay} hotspots={hotspots} onRest={rest} />
        </Canvas>
      </Guard>}
    </div>
    {children && <div ref={hotspots} className="model-hotspots">{children}</div>}
    {nameSide && <p className="sr-only" aria-live="polite">{news}</p>}
  </div>;
}
