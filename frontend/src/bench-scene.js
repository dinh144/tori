import {
  AmbientLight, Box3, BoxGeometry, CapsuleGeometry, CylinderGeometry, DirectionalLight, Group, LoadingManager, Mesh,
  MeshStandardMaterial, PerspectiveCamera, Scene, TorusGeometry, Vector3, WebGLRenderer,
} from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { loseWhenDrawn, unlessQuiet } from "./live-model";

export async function openScene(host, options) {
  let canvas = document.createElement("canvas");
  let context = canvas.getContext("webgl2", {
    alpha: true,
    antialias: true,
    failIfMajorPerformanceCaveat: true,
  });
  const debug = context?.getExtension("WEBGL_debug_renderer_info");
  const reduced = !context || /SwiftShader|llvmpipe|softpipe/i.test(
    context.getParameter(debug?.UNMASKED_RENDERER_WEBGL ?? context.RENDERER));
  if (reduced) {
    context?.getExtension("WEBGL_lose_context")?.loseContext();
    if (!options.manual) return;
    canvas = document.createElement("canvas");
    context = canvas.getContext("webgl2", { alpha: true, antialias: false, failIfMajorPerformanceCaveat: false });
    if (!context) throw new Error("WebGL 2 is unavailable");
  }
  const renderer = new WebGLRenderer({ canvas, context });
  renderer.setPixelRatio(reduced ? 1 : Math.min(devicePixelRatio, 1.5));
  canvas.setAttribute("aria-hidden", "true");
  const scene = new Scene();
  const camera = new PerspectiveCamera(31, 1, .01, 30);
  const root = new Group();
  const ambient = new AmbientLight(0xffffff, 1.65);
  const key = new DirectionalLight(0xffeed8, 3.4);
  const rim = new DirectionalLight(0xdeefff, 3.6);
  rim.position.set(-2, 1.6, -3);
  scene.add(root, ambient, key, rim);
  const manager = new LoadingManager();
  const loader = new GLTFLoader(manager);
  let bike, lamp;
  try {
    [bike, lamp] = await unlessQuiet((heard) => Promise.all(["city", "lamp"].map(async (id) =>
      (await loader.loadAsync("/bench/" + id + ".glb", heard)).scene)));
  } catch (error) {
    manager.abort();
    renderer.dispose();
    renderer.forceContextLoss();
    throw error;
  }

  const fitSize = (model, length) => {
    const box = new Box3().setFromObject(model);
    const dims = box.getSize(new Vector3());
    const scale = length / Math.max(dims.x, dims.y, dims.z);
    model.position.copy(box.getCenter(new Vector3()).multiplyScalar(-scale));
    model.scale.setScalar(scale);
    const group = new Group();
    if (dims.z > dims.x) group.rotation.y = Math.PI / 2;
    group.add(model);
    return group;
  };
  const frame = fitSize(bike, 2.6);
  const { min, max } = new Box3().setFromObject(frame);
  // Local bounds avoid treating the wide handlebars as wide tire edges.
  const sections = Array.from({ length: 32 }, () => new Box3());
  const vertex = new Vector3();
  frame.traverse((node) => {
    if (!node.isMesh) return;
    const positions = node.geometry.attributes.position;
    for (let i = 0; i < positions.count; i++) {
      vertex.fromBufferAttribute(positions, i).applyMatrix4(node.matrixWorld);
      const x = Math.min(7, Math.floor(8 * (vertex.x - min.x) / (max.x - min.x)));
      const y = Math.min(3, Math.floor(4 * (vertex.y - min.y) / (max.y - min.y)));
      sections[8 * y + x].expandByPoint(vertex);
    }
  });
  const frameCorners = sections.filter((section) => !section.isEmpty()).flatMap(({ min, max }) =>
    [min.x, max.x].flatMap((x) => [min.y, max.y].flatMap((y) =>
      [min.z, max.z].map((z) => new Vector3(x, y, z)))));
  // The bike and lamp are both authored in metres.
  lamp.scale.setScalar(bike.scale.x);
  const mesh = (geometry, color, metalness = .35) =>
    new Mesh(geometry, new MeshStandardMaterial({ color, metalness, roughness: .36 }));

  const scale = bike.scale.x;
  const bottle = new Group();
  const body = mesh(new CapsuleGeometry(.039, .096, 6, 16), 0xc8dc68, .05);
  const cap = mesh(new CylinderGeometry(.028, .028, .022, 16), 0x2b3235);
  const cage = mesh(new TorusGeometry(.041, .005, 8, 16), 0x333e40);

  const at = (x, y, z) => new Vector3(x, y, z).multiplyScalar(bike.scale.x)
    .add(bike.position).applyEuler(frame.rotation);
  // Inside surface of the City down tube, in authored mesh metres.
  // The 64 mm spacing describes the demo geometry.
  const lower = at(.648103, .492032, 0);
  const upper = at(.691296, .539261, 0);
  const bottleMount = lower.clone().lerp(upper, .5);
  const axis = upper.clone().sub(lower).normalize();
  const normal = new Vector3(-axis.y, axis.x, 0);
  const up = new Vector3(0, 1, 0);
  for (const center of [lower, upper]) {
    const boss = mesh(new CylinderGeometry(.006 * scale, .007 * scale, .007 * scale, 12), 0x687276);
    boss.position.copy(center).addScaledVector(normal, .001 * scale);
    boss.quaternion.setFromUnitVectors(up, normal);
    root.add(boss);
  }
  const rail = mesh(new CapsuleGeometry(.006, .064, 4, 8), 0x333e40);
  rail.position.x = -.006;
  body.position.x = cap.position.x = cage.position.x = -.052;
  cap.position.y = .091;
  cage.position.y = -.025;
  cage.rotation.x = Math.PI / 2;
  bottle.add(body, cap, cage, rail);
  bottle.quaternion.setFromUnitVectors(up, axis);
  bottle.scale.setScalar(scale);

  // Generic shapes for the catalogue mounts, in the City's authored metres around each mount point.
  // Rear axle at (0, .35), front axle at (1.099, .35), wheel radius .35, ground at y 0.
  const part = (...pieces) => {
    const group = new Group();
    group.add(...pieces);
    group.scale.setScalar(scale);
    return group;
  };
  const rod = (from, to, radius = .006, color = 0x2b3235) => {
    const start = new Vector3(...from), end = new Vector3(...to);
    const piece = mesh(new CylinderGeometry(radius, radius, start.distanceTo(end), 8), color);
    piece.position.copy(start).lerp(end, .5);
    piece.quaternion.setFromUnitVectors(up, end.sub(start).normalize());
    return piece;
  };
  const block = (width, height, depth, [x, y, z], color = 0x2b3235) => {
    const piece = mesh(new BoxGeometry(width, height, depth), color, .1);
    piece.position.set(x, y, z);
    return piece;
  };
  const sides = (build) => [-1, 1].map(build);
  const rack = part(
    ...sides((side) => rod([-.22, 0, .065 * side], [.2, 0, .065 * side])),
    ...[-.22, 0, .2].map((x) => rod([x, 0, -.065], [x, 0, .065])),
    ...sides((side) => rod([-.2, 0, .065 * side], [.05, -.43, .07 * side])),
    ...sides((side) => rod([.2, 0, .065 * side], [.3, -.08, .03 * side])),
  );
  const kickstand = part(
    block(.05, .03, .05, [0, 0, .03]),
    rod([0, 0, .04], [.06, -.32, .1], .009),
    block(.05, .01, .03, [.06, -.325, .1]),
  );
  const seat = part(
    block(.24, .04, .24, [0, 0, 0], 0x46525a),
    block(.04, .3, .24, [-.12, .15, 0], 0x46525a),
    ...sides((side) => block(.04, .14, .02, [0, .07, .12 * side], 0x46525a)),
    ...sides((side) => rod([.1, -.03, .05 * side], [.36, -.1, .02 * side], .008)),
  );
  const arc = mesh(new TorusGeometry(.385, .012, 6, 28, Math.PI * .7), 0x2b3235, .2);
  arc.position.y = -.385;
  arc.rotation.z = Math.PI * .15;
  const fender = part(arc);
  const holder = part(block(.075, .012, .14, [0, 0, 0], 0x1f2629), rod([0, -.02, 0], [0, -.05, .05], .007));
  holder.rotation.z = -.35;

  const mounts = [
    ["handlebar", holder, at(.81, 1.07, -.11), new Vector3(.72, .21, -.65)],
    ["lamp", lamp, at(.879, 1.018, .055), new Vector3(.85, .24, .25)],
    ["bottle", bottle, bottleMount, new Vector3(-.28, .32, .95)],
    ["rack", rack, at(-.05, .78, 0), new Vector3(-.6, .3, .6)],
    ["kickstand", kickstand, at(.2, .33, 0), new Vector3(0, -.3, .8)],
    ["child_seat", seat, at(-.06, .99, 0), new Vector3(-.5, .6, .4)],
    ["fender", fender, at(1.099, .735, 0), new Vector3(.4, .4, .6)],
  ];
  root.add(frame, ...mounts.map(([, model]) => model));

  const start = performance.now();
  const dissolveLength = 270;
  const openingLength = options.startedAt === undefined ? 0 : Math.max(0, Math.min(1500, options.startedAt + 2300 - start));
  const openingEnd = start + Math.max(dissolveLength, openingLength);
  const point = new Vector3();
  const cameraAxis = new Vector3();
  let pending = 0;
  let angle = 0;
  let lastMounted = new Set();
  let focus;
  let lastFocus;
  let viewWidth = 0, viewHeight = 0;
  const entries = new Map();
  const ease = (t) => {
    const progress = Math.max(0, Math.min(1, t));
    return progress * progress * (3 - 2 * progress);
  };
  const queue = () => { if (!pending) pending = requestAnimationFrame(draw); };
  function finishOpening() {
    host.dataset.opening = "false";
    host.style.setProperty("--bench-dissolve", "1");
  }
  function draw() {
    pending = 0;
    const now = performance.now();
    const state = options.current();
    const age = now - start;
    const sweepLength = Math.max(0, openingLength - dissolveLength);
    const progress = sweepLength && !state.reduced ? Math.max(0, Math.min(1, (age - dissolveLength) / sweepLength)) : 1;
    const dissolve = state.reduced ? 1 : ease(age / dissolveLength);
    const sweep = ease(progress / .36) * ease((1 - progress) / .64);
    host.style.setProperty("--bench-dissolve", String(dissolve));
    if (state.focus !== lastFocus) {
      focus = state.focus ? { id: state.focus, start: now } : undefined;
      lastFocus = state.focus;
    }
    const focusAge = now - (focus?.start ?? -2000);
    const target = mounts.find(([id]) => id === focus?.id)?.[2];
    const close = !state.reduced && target ? ease(focusAge / 300) * ease((1250 - focusAge) / 520) : 0;

    const width = host.clientWidth, height = host.clientHeight;
    if (!width || !height) return;
    if (width !== viewWidth || height !== viewHeight) {
      renderer.setSize(width, height, false);
      viewWidth = width;
      viewHeight = height;
    }
    camera.aspect = width / height;
    root.rotation.y = angle + .11 - sweep * .79 + close * .16;
    const pivot = new Vector3(.35 * sweep, .08 - .13 * sweep, 0);
    if (close) {
      point.copy(target).applyEuler(root.rotation);
      point.y = pivot.y;
      pivot.lerp(point, .32 * close);
    }
    const base = Math.max(3.35, 5.48 / camera.aspect);
    camera.position.set(pivot.x + .05 + sweep * .94, pivot.y + .43 - sweep * .91,
      base * (1 - sweep * .22 - close * .18));
    camera.lookAt(pivot);
    if (close) {
      // Bound the 3D bicycle in the camera's view throughout the item reveal.
      const halfHeight = Math.tan(camera.fov * Math.PI / 360) * .94;
      const halfWidth = halfHeight * camera.aspect;
      const viewRotation = camera.quaternion.clone().invert();
      const desiredDistance = cameraAxis.subVectors(camera.position, pivot).length();
      let distance = desiredDistance;
      for (const corner of frameCorners) {
        point.copy(corner).applyEuler(root.rotation).sub(pivot).applyQuaternion(viewRotation);
        distance = Math.max(distance, point.z + Math.max(Math.abs(point.x) / halfWidth, Math.abs(point.y) / halfHeight));
      }
      camera.position.addScaledVector(cameraAxis.normalize(), distance - desiredDistance);
    }
    camera.updateProjectionMatrix();
    ambient.intensity = 1.87 - 1.25 * sweep;
    key.intensity = 3.83 - 3.43 * sweep;
    key.position.set(2 - 6.4 * sweep, 3.1, 3);
    rim.intensity = 2.7 + 3.5 * sweep;
    for (const [id, model, origin, entry] of mounts) {
      model.visible = state.mounted.has(id);
      if (!model.visible) entries.delete(id);
      if (model.visible && !lastMounted.has(id) && !state.reduced) entries.set(id, now);
      const entryTime = entries.get(id);
      const amount = state.reduced || entryTime === undefined ? 0 : 1 - ease((now - entryTime) / 480);
      if (amount === 0) entries.delete(id);
      model.position.copy(origin).addScaledVector(entry, amount);
    }
    renderer.render(scene, camera);
    for (const [id, , origin] of mounts) {
      point.copy(origin).applyEuler(root.rotation).project(camera);
      options.anchor(id, (point.x + 1) * 50, (1 - point.y) * 50);
    }
    if (host.dataset.opening === "true" && (performance.now() >= openingEnd || (dissolve === 1 && progress === 1))) {
      clearTimeout(openingTimer);
      finishOpening();
    }
    lastMounted = state.mounted;
    if (dissolve < 1 || progress < 1 || entries.size || focusAge < 1250) queue();
  }

  host.append(canvas);
  const observer = new ResizeObserver(queue);
  observer.observe(host);
  const lost = (event) => { event.preventDefault(); options.lost(); };
  canvas.addEventListener("webglcontextlost", lost);
  canvas.addEventListener("pointerdown", (event) => {
    const startX = event.clientX, startAngle = angle;
    canvas.setPointerCapture(event.pointerId);
    canvas.onpointermove = (move) => { angle = startAngle + (move.clientX - startX) * .012; queue(); };
  });
  canvas.onlostpointercapture = () => { canvas.onpointermove = null; };
  const opening = options.startedAt !== undefined && !options.current().reduced;
  host.dataset.opening = String(opening);
  const openingTimer = opening ? window.setTimeout(finishOpening, Math.ceil(openingEnd - performance.now())) : undefined;
  draw();
  return {
    update: queue,
    rotate() { angle += Math.PI / 6; queue(); },
    dispose() {
      cancelAnimationFrame(pending);
      clearTimeout(openingTimer);
      observer.disconnect();
      canvas.removeEventListener("webglcontextlost", lost);
      scene.traverse((node) => {
        if (!node.isMesh) return;
        node.geometry.dispose();
        const materials = Array.isArray(node.material) ? node.material : [node.material];
        for (const material of materials) {
          for (const value of Object.values(material)) if (value?.isTexture) value.dispose();
          material.dispose();
        }
      });
      renderer.dispose();
      loseWhenDrawn(renderer);
      canvas.remove();
      delete host.dataset.opening;
      host.style.removeProperty("--bench-dissolve");
    },
  };
}
