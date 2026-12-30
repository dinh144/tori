import {
  AmbientLight, Box3, DirectionalLight, Group, LoadingManager, PerspectiveCamera, Scene, Vector3, WebGLRenderer,
} from "three";
import { DRACOLoader } from "three/addons/loaders/DRACOLoader.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { handlebarPreviews, lampMounts, lightSlugs, rearMounts } from "./bench-mounts";
import { loseWhenDrawn, modelPath, unlessQuiet } from "./live-model";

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
  const draco = new DRACOLoader(manager).setDecoderPath("/draco/");
  const loader = new GLTFLoader(manager).setDRACOLoader(draco);
  const read = async (slug, signal) => {
    const src = modelPath(slug);
    const response = await fetch(src, { signal });
    if (!response.ok) throw new Error(`Could not load ${slug}`);
    const file = await response.arrayBuffer();
    signal.throwIfAborted();
    const model = (await loader.parseAsync(file, "/models/")).scene;
    if (signal.aborted) free(model);
    signal.throwIfAborted();
    return model;
  };
  const free = (node) => {
    const geometries = new Set(), materials = new Set(), textures = new Set();
    node.traverse((part) => {
      if (!part.isMesh) return;
      geometries.add(part.geometry);
      for (const material of [part.material].flat()) materials.add(material);
    });
    for (const material of materials) {
      for (const value of Object.values(material)) if (value?.isTexture) textures.add(value);
      material.dispose();
    }
    for (const geometry of geometries) geometry.dispose();
    for (const texture of textures) {
      texture.dispose();
      texture.source.data?.close?.();
    }
  };
  const loading = new AbortController();
  const signal = AbortSignal.any([loading.signal, options.signal]);
  let bike, bikePending;
  try {
    bike = await unlessQuiet(() => bikePending = read(options.slug, signal));
    options.signal.throwIfAborted();
  } catch (error) {
    if (bike) free(bike);
    loading.abort();
    void bikePending?.then(() => draco.dispose(), () => draco.dispose());
    renderer.dispose();
    renderer.forceContextLoss();
    throw error;
  }

  const bounds = new Box3().setFromObject(bike, true);
  const dims = bounds.getSize(new Vector3());
  const scale = 2.6 / Math.max(dims.x, dims.y, dims.z);
  const center = bounds.getCenter(new Vector3());
  bike.position.sub(center).multiplyScalar(scale);
  bike.scale.setScalar(scale);
  const corners = [bounds.min.x, bounds.max.x].flatMap((x) => [bounds.min.y, bounds.max.y].flatMap((y) =>
    [bounds.min.z, bounds.max.z].map((z) => new Vector3(x, y, z).sub(center).multiplyScalar(scale))));
  root.add(bike);
  const handlebar = new Map();
  const lights = {};
  for (const [id, data] of [["lamp", lampMounts[options.slug]], ["rear_light", rearMounts[options.slug]]]) {
    if (!data) continue;
    const group = new Group();
    const front = id === "lamp";
    group.scale.setScalar(scale);
    if (front) group.quaternion.setFromUnitVectors(new Vector3(0, 0, 1), new Vector3(data[3], data[4], 1).normalize());
    group.visible = false;
    root.add(group);
    const glow = document.createElement("i");
    glow.className = "bench-light-glow";
    glow.dataset.light = id;
    glow.setAttribute("aria-hidden", "true");
    glow.hidden = true;
    host.append(glow);
    lights[id] = {
      group, glow, mount: new Vector3(...data.slice(0, 3)).sub(center).multiplyScalar(scale),
      turn: front ? -.96 : .96,
      travel: new Vector3(front ? .045 : -.045, .046, .02),
      optic: front ? new Vector3(.04, .031, .007) : new Vector3(-.035, 0, 0),
      entry: 0,
    };
  }

  const start = performance.now();
  const dissolveLength = 270;
  const openingLength = options.startedAt === undefined ? 0 : Math.max(0, Math.min(1500, options.startedAt + 2300 - start));
  const openingEnd = start + Math.max(dissolveLength, openingLength);
  const point = new Vector3();
  const cameraAxis = new Vector3();
  let pending = 0;
  let angle = 0;
  let preview, detail, flight;
  let zoom = 0;
  let disposed = false;
  let viewWidth = 0, viewHeight = 0;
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
    if (state.handlebar && !handlebar.has(state.handlebar)) {
      const slug = state.handlebar;
      const { anchor, axis, rotation, socket } = handlebarPreviews[slug];
      const group = new Group();
      group.position.set(...anchor).sub(center).multiplyScalar(scale);
      group.scale.setScalar(scale);
      group.quaternion.setFromUnitVectors(new Vector3(0, 0, 1), new Vector3(...axis).normalize());
      root.add(group);
      const pending = read(slug, signal).then((model) => {
        if (disposed) { free(model); return; }
        model.rotation.set(...rotation, "ZYX");
        model.position.copy(new Vector3(...socket).applyEuler(model.rotation).negate());
        group.add(model);
        queue();
      }, () => { if (!disposed) options.handlebarUnavailable(slug); });
      handlebar.set(slug, { group, pending });
    }
    for (const [slug, { group }] of handlebar) group.visible = slug === state.handlebar;
    let arriving = false;
    for (const [id, light] of Object.entries(lights)) {
      const showing = state[id];
      if (showing && !light.showing) light.entry = now + (state.preview === id && !zoom ? 650 : 0);
      light.showing = showing;
      if (showing && !light.pending) {
        light.pending = read(lightSlugs[id], signal).then((model) => {
          if (disposed) { free(model); return; }
          if (id === "lamp") {
            model.rotation.y = Math.PI * .75;
            model.position.copy(new Vector3(.0062, -.02465, -.00827).applyEuler(model.rotation).negate());
          } else {
            model.rotation.y = -Math.PI * .75;
            model.position.copy(new Vector3(.002, .005, -.013).applyEuler(model.rotation).negate());
          }
          light.group.add(model);
          light.entry = Math.max(light.entry, performance.now());
          queue();
        }, () => { if (!disposed) options.lampUnavailable(id); });
      }
      const amount = state.reduced ? 0 : 1 - ease((now - light.entry) / 480);
      light.group.visible = showing && amount < 1 && light.group.children.length > 0;
      light.group.position.copy(light.mount).addScaledVector(light.travel, amount);
      arriving ||= showing && amount > 0;
    }
    if (preview !== state.preview) {
      preview = state.preview;
      if (preview) detail = lights[preview];
      flight = { start: now, zoom };
    }
    if (flight) {
      const t = state.reduced ? 1 : ease((now - flight.start) / 900);
      zoom = flight.zoom + ((preview ? 1 : 0) - flight.zoom) * t;
      host.dataset.detail = String(zoom > 0);
      if (t === 1) flight = undefined;
    }
    const age = now - start;
    const sweepLength = Math.max(0, openingLength - dissolveLength);
    const progress = sweepLength && !state.reduced ? Math.max(0, Math.min(1, (age - dissolveLength) / sweepLength)) : 1;
    const dissolve = state.reduced ? 1 : ease(age / dissolveLength);
    const sweep = ease(progress / .36) * ease((1 - progress) / .64);
    host.style.setProperty("--bench-dissolve", String(dissolve));

    const width = host.clientWidth, height = host.clientHeight;
    if (!width || !height) return;
    if (width !== viewWidth || height !== viewHeight) {
      renderer.setSize(width, height, false);
      viewWidth = width;
      viewHeight = height;
    }
    camera.aspect = width / height;
    root.rotation.y = angle + .11 - sweep * .79;
    const pivot = new Vector3(.35 * sweep, .08 - .13 * sweep, 0);
    const base = Math.max(3.35, 5.48 * height / width);
    camera.position.set(pivot.x + .05 + sweep * .94, pivot.y + .43 - sweep * .91, base * (1 - sweep * .22));
    camera.lookAt(pivot);
    const halfHeight = Math.tan(camera.fov * Math.PI / 360) * .94;
    const halfWidth = halfHeight * camera.aspect;
    const viewRotation = camera.quaternion.clone().invert();
    const desiredDistance = cameraAxis.subVectors(camera.position, pivot).length();
    let required = desiredDistance;
    for (const corner of corners) {
      point.copy(corner).applyEuler(root.rotation).sub(pivot).applyQuaternion(viewRotation);
      required = Math.max(required, point.z + Math.max(Math.abs(point.x) / halfWidth, Math.abs(point.y) / halfHeight));
    }
    camera.position.addScaledVector(cameraAxis.normalize(), required - desiredDistance);
    if (zoom && detail) {
      const turn = detail.turn - root.rotation.y;
      root.rotation.y += Math.atan2(Math.sin(turn), Math.cos(turn)) * zoom;
      const target = point.copy(detail.mount).applyEuler(root.rotation);
      const distance = scale * .285;
      target.y += .025 * scale;
      const ratio = distance / base;
      const travel = (1 - ratio ** zoom) / (1 - ratio);
      pivot.lerp(target, travel);
      camera.position.lerp(target, travel);
      camera.position.y += distance * .31 * travel;
      camera.position.z += distance * travel;
      camera.lookAt(pivot);
    }
    camera.updateProjectionMatrix();
    ambient.intensity = 1.87 - 1.25 * sweep;
    key.intensity = 3.83 - 3.43 * sweep;
    key.position.set(2 - 6.4 * sweep, 3.1, 3);
    rim.intensity = 2.7 + 3.5 * sweep;
    renderer.render(scene, camera);
    for (const { group, glow, optic } of Object.values(lights)) {
      glow.hidden = !group.visible || zoom > .02;
      if (!glow.hidden) {
        group.localToWorld(point.copy(optic)).project(camera);
        glow.style.left = `${(1 + point.x) * 50}%`;
        glow.style.top = `${(1 - point.y) * 50}%`;
      }
    }
    if (host.dataset.opening === "true" && (performance.now() >= openingEnd || (dissolve === 1 && progress === 1))) {
      clearTimeout(openingTimer);
      finishOpening();
    }
    if (dissolve < 1 || progress < 1 || arriving || flight) queue();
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
      disposed = true;
      loading.abort();
      cancelAnimationFrame(pending);
      clearTimeout(openingTimer);
      observer.disconnect();
      canvas.removeEventListener("webglcontextlost", lost);
      void Promise.allSettled([...Object.values(lights), ...handlebar.values()].map(({ pending }) => pending)).then(() => draco.dispose());
      for (const { glow } of Object.values(lights)) glow.remove();
      free(scene);
      renderer.dispose();
      loseWhenDrawn(renderer);
      canvas.remove();
      delete host.dataset.detail;
      delete host.dataset.opening;
      host.style.removeProperty("--bench-dissolve");
    },
  };
}
