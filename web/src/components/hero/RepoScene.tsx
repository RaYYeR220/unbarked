"use client";

import { useEffect, useRef } from "react";
import * as THREE from "three";
import { EffectComposer } from "three/addons/postprocessing/EffectComposer.js";
import { RenderPass } from "three/addons/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/addons/postprocessing/UnrealBloomPass.js";
import { fmt, forkLabel, hero } from "./scene/data";
import { buildGhostPoints, buildLayout, buildPoints, centroid, subsetByFiles, VOL, type PointBuffers } from "./scene/layout";
import { haloFragment, haloVertex, pointFragment, pointVertex } from "./scene/shaders";
import {
  LOOP,
  T,
  clamp01,
  easeInOut,
  forkOut,
  phaseAt,
  ramp,
  refuteProgress,
  window01,
  type Phase,
} from "./scene/timeline";
import s from "./RepoScene.module.css";

type Props = {
  /** Element whose box the main volume is fitted into (desktop). Falls back to the scene's own box. */
  slotId?: string;
  className?: string;
};

const FORKS = hero.forks.length;
const FIND_FORK = hero.findingFork;
const REDUCED_T = 9.7;

const CAPTIONS: Record<Phase, string | null> = {
  read: `${hero.repo.split("/")[1]} · ${fmt(hero.totalTokens)} tokens · 1 request`,
  scout: `Scout maps ${hero.routeCount} routes and the guards in front of them`,
  fork: `${FORKS} forks · each inherits the whole cached repo`,
  find: null,
  refute: null,
  fold: null,
};

function geometryFrom(b: PointBuffers) {
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(b.position, 3));
  g.setAttribute("aColor", new THREE.BufferAttribute(b.color, 3));
  g.setAttribute("aOrder", new THREE.BufferAttribute(b.order, 1));
  g.setAttribute("aRand", new THREE.BufferAttribute(b.rand, 1));
  g.setAttribute("aGuard", new THREE.BufferAttribute(b.guard, 1));
  g.setAttribute("aFile", new THREE.BufferAttribute(b.file, 1));
  g.boundingSphere = new THREE.Sphere(new THREE.Vector3(), 2.4);
  return g;
}

function pointUniforms() {
  return {
    uAssemble: { value: 1.25 },
    uRead: { value: -1 },
    uScan: { value: -99 },
    uScanAmp: { value: 0 },
    uGuardAmp: { value: 0 },
    uGuardKeep: { value: 0 },
    uBatchLo: { value: -9 },
    uBatchHi: { value: -9 },
    uBatchAmp: { value: 0 },
    uFind: { value: -9 },
    uFindAmp: { value: 0 },
    uFind2: { value: -9 },
    uFind2Amp: { value: 0 },
    uPulse: { value: 0 },
    uRef: { value: new THREE.Vector4(-9, -9, -9, -9) },
    uRefAmp: { value: new THREE.Vector4() },
    uOpacity: { value: 1 },
    uGain: { value: 1 },
    uSize: { value: 0.0155 },
    uScale: { value: 1 },
    uFogNear: { value: 9.2 },
    uFogFar: { value: 36 },
    uLight: { value: new THREE.Vector3(-0.55, 0.7, 0.45).normalize() },
  };
}
type PointUniforms = ReturnType<typeof pointUniforms>;

function pointMaterial(u: PointUniforms) {
  return new THREE.ShaderMaterial({
    uniforms: u,
    vertexShader: pointVertex,
    fragmentShader: pointFragment,
    transparent: true,
    depthWrite: false,
    depthTest: false,
    blending: THREE.AdditiveBlending,
  });
}

function planeLoop(color: number) {
  const { h, d } = VOL;
  const m = 0.05;
  const g = new THREE.BufferGeometry().setFromPoints([
    new THREE.Vector3(0, h / 2 + m, d / 2 + m),
    new THREE.Vector3(0, h / 2 + m, -d / 2 - m),
    new THREE.Vector3(0, -h / 2 - m, -d / 2 - m),
    new THREE.Vector3(0, -h / 2 - m, d / 2 + m),
  ]);
  const mat = new THREE.LineBasicMaterial({
    color,
    transparent: true,
    opacity: 0,
    depthWrite: false,
    depthTest: false,
    blending: THREE.AdditiveBlending,
  });
  return new THREE.LineLoop(g, mat);
}

/** Where fork k sits once it has separated, in camera space: a stack receding into depth. */
type Trail = { x0: number; y0: number; step: number; right: number; up: number; pull: number; shift: number; fan: number };
const TRAIL: Trail = { x0: 1.75, y0: 0.22, step: 1.25, right: 0.42, up: 0.1, pull: 0.14, shift: 0.03, fan: 0 };
const CAM_POS = new THREE.Vector3(-4.5, 2.55, 8.9);
const CAM_LOOK = new THREE.Vector3(0, -0.06, 0);
const camF = CAM_LOOK.clone().sub(CAM_POS).normalize();
const camR = camF.clone().cross(new THREE.Vector3(0, 1, 0)).normalize();
const camU = camR.clone().cross(camF).normalize();
const HINGE = new THREE.Vector3(VOL.w / 2, 0, -VOL.d / 2);
const Y_AXIS = new THREE.Vector3(0, 1, 0);
const fanRel = new THREE.Vector3();
function trailPose(k: number, out: THREE.Vector3, tr: Trail) {
  if (tr.fan > 0) {
    // every fork swings out from one shared edge: they all branch from the same response
    const th = ((k + 1) / FORKS) * tr.fan;
    const rel = new THREE.Vector3(-HINGE.x, 0, -HINGE.z).applyAxisAngle(new THREE.Vector3(0, 1, 0), th);
    return out.copy(HINGE).add(rel);
  }
  const s = (k + 1) * tr.step;
  out.set(0, 0, 0)
    .addScaledVector(camR, tr.x0 + tr.right * s)
    .addScaledVector(camU, tr.y0 + tr.up * s)
    .addScaledVector(camF, s);
  return out;
}
const trailYaw = (k: number, tr: Trail) => (tr.fan > 0 ? ((k + 1) / FORKS) * tr.fan : -0.05 - 0.1 * ((k + 1) / FORKS));

export default function RepoScene({ slotId, className }: Props) {
  const wrapRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const captionRef = useRef<HTMLDivElement>(null);
  const cardRef = useRef<HTMLDivElement>(null);
  const stampRef = useRef<HTMLDivElement>(null);
  const tipRef = useRef<HTMLDivElement>(null);
  const svgRef = useRef<SVGSVGElement>(null);
  const leaderRef = useRef<SVGPathElement>(null);
  const ringRef = useRef<SVGCircleElement>(null);
  const traceRef = useRef<SVGPathElement>(null);
  const headRef = useRef<SVGCircleElement>(null);
  const placeRingRefs = useRef<(SVGCircleElement | null)[]>([]);
  const placeIdxRefs = useRef<(SVGTextElement | null)[]>([]);
  const refuteRowRefs = useRef<(HTMLLIElement | null)[]>([]);

  useEffect(() => {
    const wrap = wrapRef.current!;
    const canvas = canvasRef.current!;
    const caption = captionRef.current!;
    const card = cardRef.current!;
    const stamp = stampRef.current!;
    const tip = tipRef.current!;
    const svg = svgRef.current!;
    const leader = leaderRef.current!;
    const ring = ringRef.current!;
    const trace = traceRef.current!;
    const head = headRef.current!;
    const placeRings = placeRingRefs.current;
    const placeIdx = placeIdxRefs.current;
    const refuteRows = refuteRowRefs.current;

    const mqMobile = window.matchMedia("(max-width: 1023px)");
    const mqReduced = window.matchMedia("(prefers-reduced-motion: reduce)");
    const isMobile = mqMobile.matches;
    const reduced = mqReduced.matches;
    const params = new URLSearchParams(window.location.search);
    const tParam = params.get("t");
    const fixedT = tParam !== null && !Number.isNaN(parseFloat(tParam)) ? parseFloat(tParam) % LOOP : null;
    const isStatic = reduced || fixedT !== null;
    if (params.has("bare")) wrap.dataset.bare = "true";
    const tr: Trail = { ...TRAIL };
    const trParam = params.get("trail");
    if (trParam) {
      const keys: (keyof Trail)[] = ["x0", "y0", "step", "right", "up", "pull", "shift", "fan"];
      trParam.split(",").forEach((v, i) => {
        const n = parseFloat(v);
        if (keys[i] && !Number.isNaN(n)) tr[keys[i]] = n;
      });
    }

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ canvas, antialias: false, alpha: true, powerPreference: "high-performance" });
    } catch {
      wrap.dataset.fallback = "true";
      return;
    }
    // colours are authored in display space: no conversion on the way out
    renderer.outputColorSpace = THREE.LinearSRGBColorSpace;
    renderer.setClearColor(new THREE.Color().setRGB(10 / 255, 11 / 255, 13 / 255, THREE.LinearSRGBColorSpace), 1);
    const pr = Math.min(window.devicePixelRatio || 1, 2);
    renderer.setPixelRatio(pr);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(24, 1, 0.1, 120);
    const CAM = CAM_POS;
    const LOOK = CAM_LOOK;
    camera.position.copy(CAM);
    camera.lookAt(LOOK);

    const world = new THREE.Group();
    scene.add(world);

    const composer = new EffectComposer(renderer);
    composer.addPass(new RenderPass(scene, camera));
    const bloom = new UnrealBloomPass(new THREE.Vector2(256, 256), 0.55, 0.5, 0.42);
    composer.addPass(bloom);

    const layout = buildLayout();
    const tpp = isMobile ? 22 : 8;
    const stride = isMobile ? 40 : 28;
    const mainBuf = buildPoints(layout, tpp);
    const routerStratum = hero.strata.find((st) => st.key === "routers")!;
    const isRouter = (fi: number) => fi >= routerStratum.first && fi <= routerStratum.last;
    const ghostBuf = buildGhostPoints(layout, mainBuf, 1 / stride, hero.finding.file, isRouter);
    const mainGeo = geometryFrom(mainBuf);
    const ghostGeo = geometryFrom(ghostBuf);

    const mainU = pointUniforms();
    mainU.uRef.value.set(hero.refute[0].file, hero.refute[1].file, hero.refute[2].file, hero.refute[3].file);
    const mainMat = pointMaterial(mainU);
    const main = new THREE.Points(mainGeo, mainMat);
    main.frustumCulled = false;
    world.add(main);

    const mainPlane = planeLoop(0xdbe6ff);
    world.add(mainPlane);

    type Ghost = {
      group: THREE.Group;
      u: PointUniforms;
      mat: THREE.ShaderMaterial;
      plane: THREE.LineLoop;
      pose: THREE.Vector3;
      yaw: number;
    };
    const ghosts: Ghost[] = [];
    const batchGeos: THREE.BufferGeometry[] = [];
    for (let k = 0; k < FORKS; k++) {
      const u = pointUniforms();
      u.uBatchLo.value = hero.forks[k].lo;
      u.uBatchHi.value = hero.forks[k].hi;
      u.uSize.value = 0.0175;
      if (k === FIND_FORK) {
        u.uFind.value = hero.finding.file;
        u.uFind2.value = hero.finding.routerFile;
      }
      const mat = pointMaterial(u);
      const pts = new THREE.Points(ghostGeo, mat);
      pts.frustumCulled = false;
      const batchGeo = geometryFrom(subsetByFiles(mainBuf, hero.forks[k].lo, hero.forks[k].hi));
      batchGeos.push(batchGeo);
      const batchPts = new THREE.Points(batchGeo, mat);
      batchPts.frustumCulled = false;
      const group = new THREE.Group();
      group.add(pts, batchPts);
      const plane = planeLoop(0xc9d6f2);
      group.add(plane);
      group.visible = false;
      world.add(group);
      ghosts.push({ group, u, mat, plane, pose: trailPose(k, new THREE.Vector3(), tr), yaw: trailYaw(k, tr) });
    }

    // the ember glow around the finding, inside the finding fork
    const findLocal = new THREE.Vector3(...centroid(layout.cells[hero.finding.file]));
    const haloU = {
      uSize: { value: 0.55 },
      uScale: { value: 1 },
      uColor: { value: new THREE.Color(1.0, 0.45, 0.17) },
      uAmp: { value: 0 },
    };
    const halo = new THREE.Points(
      new THREE.BufferGeometry().setAttribute("position", new THREE.BufferAttribute(new Float32Array(findLocal.toArray()), 3)),
      new THREE.ShaderMaterial({
        uniforms: haloU,
        vertexShader: haloVertex,
        fragmentShader: haloFragment,
        transparent: true,
        depthWrite: false,
        depthTest: false,
        blending: THREE.AdditiveBlending,
      }),
    );
    halo.frustumCulled = false;
    ghosts[FIND_FORK].group.add(halo);

    const placeLocal = hero.refute.map((p) => new THREE.Vector3(...centroid(layout.cells[p.file])));
    const captionAnchor = new THREE.Vector3(-VOL.w / 2, -VOL.h / 2, VOL.d / 2);
    const corner = new THREE.Vector3();
    const volBox = new THREE.Box3(
      new THREE.Vector3(-VOL.w / 2, -VOL.h / 2, -VOL.d / 2),
      new THREE.Vector3(VOL.w / 2, VOL.h / 2, VOL.d / 2),
    );

    // ---------------------------------------------------------------- sizing
    let W = 1;
    let H = 1;
    let slot = { x: 0, y: 0, w: 1, h: 1 };
    let copyRight = 0;
    let baseZoom = 1;
    let offX = 0;
    let offY = 0;
    const v = new THREE.Vector3();

    const projectTo = (p: THREE.Vector3, obj: THREE.Object3D, out: { x: number; y: number }) => {
      v.copy(p).applyMatrix4(obj.matrixWorld).project(camera);
      out.x = (v.x * 0.5 + 0.5) * W;
      out.y = (-v.y * 0.5 + 0.5) * H;
      return out;
    };

    const fit = () => {
      const r = wrap.getBoundingClientRect();
      W = Math.max(1, r.width);
      H = Math.max(1, r.height);
      renderer.setSize(W, H, false);
      composer.setPixelRatio(pr);
      composer.setSize(W, H);
      bloom.resolution.set(W / 2, H / 2);
      const el = slotId ? document.getElementById(slotId) : null;
      const sr = el && el.offsetParent !== null ? el.getBoundingClientRect() : null;
      slot = sr && sr.width > 0
        ? { x: sr.left - r.left, y: sr.top - r.top, w: sr.width, h: sr.height }
        : { x: 0, y: 0, w: W, h: H };
      const copyEl = document.querySelector<HTMLElement>("[data-hero-copy]");
      copyRight = copyEl && !isMobile ? copyEl.getBoundingClientRect().right - r.left : 0;

      camera.aspect = W / H;
      camera.zoom = 1;
      camera.clearViewOffset();
      camera.position.copy(CAM);
      camera.lookAt(LOOK);
      camera.updateProjectionMatrix();
      world.rotation.set(0, 0, 0);
      world.updateMatrixWorld(true);

      // measure the main volume's projected box at zoom 1
      let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
      const pt = { x: 0, y: 0 };
      for (let i = 0; i < 8; i++) {
        const c = new THREE.Vector3(i & 1 ? VOL.w / 2 : -VOL.w / 2, i & 2 ? VOL.h / 2 : -VOL.h / 2, i & 4 ? VOL.d / 2 : -VOL.d / 2);
        projectTo(c, world, pt);
        minX = Math.min(minX, pt.x); maxX = Math.max(maxX, pt.x);
        minY = Math.min(minY, pt.y); maxY = Math.max(maxY, pt.y);
      }
      // on wide screens the object may use part of the margin beyond the container
      const reach = isMobile ? 0 : Math.min(Math.max(0, W - (slot.x + slot.w)) * 0.55, 260);
      const effW = slot.w + reach;
      const targetH = isMobile ? slot.h * 0.56 : Math.min(slot.h * 0.7, effW * 0.7);
      baseZoom = targetH / (maxY - minY);
      camera.zoom = baseZoom;
      camera.updateProjectionMatrix();
      const c0 = projectTo(new THREE.Vector3(0, 0, 0), world, { x: 0, y: 0 });
      const tx = isMobile ? W * 0.38 : slot.x + effW * 0.31;
      const ty = isMobile ? H * 0.42 : slot.y + slot.h * 0.56;
      offX = c0.x - tx;
      offY = c0.y - ty;
      applyCamera(0);
      svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    };

    /** Zoom and frame; `pull` 0..1 backs the camera off while the forks are out. */
    const applyCamera = (pull: number) => {
      const z = baseZoom * (1 - tr.pull * pull);
      camera.zoom = z;
      // shift so the pull-back opens space on the right for the forks
      const sx = (isMobile ? W * 0.08 : slot.w * tr.shift) * pull;
      camera.setViewOffset(W, H, offX + sx, offY - H * 0.02 * pull, W, H);
      camera.updateProjectionMatrix();
      const scale = camera.projectionMatrix.elements[5] * (H * pr) * 0.5;
      mainU.uScale.value = scale;
      haloU.uScale.value = scale;
      for (const g of ghosts) g.u.uScale.value = scale;
    };

    // ---------------------------------------------------------------- interaction
    let clock = 0; // seconds of animation actually played
    const pointer = { x: 0, y: 0, px: 0, py: 0, inside: false };
    const orbit = { yaw: 0, pitch: 0, vYaw: 0, dragging: false, lastX: 0, lastY: 0, releasedAt: -1 };
    let hovered = -1;
    const ray = new THREE.Raycaster();
    const ndc = new THREE.Vector2();
    const hitBox = new THREE.Box3();
    const hitPoint = new THREE.Vector3();

    const canInteract = !isMobile && !isStatic;
    const inObjectZone = (x: number) => x > Math.max(copyRight + 24, slot.x - 40);

    const onMove = (e: PointerEvent) => {
      const r = wrap.getBoundingClientRect();
      pointer.x = e.clientX - r.left;
      pointer.y = e.clientY - r.top;
      pointer.px = (pointer.x / W) * 2 - 1;
      pointer.py = (pointer.y / H) * 2 - 1;
      pointer.inside = true;
      if (orbit.dragging) {
        orbit.vYaw = (e.clientX - orbit.lastX) * 0.0042;
        orbit.yaw = THREE.MathUtils.clamp(orbit.yaw + orbit.vYaw, -0.55, 0.55);
        orbit.pitch = THREE.MathUtils.clamp(orbit.pitch + (e.clientY - orbit.lastY) * 0.0024, -0.22, 0.22);
        orbit.lastX = e.clientX;
        orbit.lastY = e.clientY;
      }
    };
    const onLeave = () => {
      pointer.inside = false;
      pointer.px = 0;
      pointer.py = 0;
    };
    const onDown = (e: PointerEvent) => {
      if (!inObjectZone(e.clientX - wrap.getBoundingClientRect().left)) return;
      orbit.dragging = true;
      orbit.lastX = e.clientX;
      orbit.lastY = e.clientY;
      wrap.setPointerCapture(e.pointerId);
      wrap.dataset.dragging = "true";
    };
    const onUp = (e: PointerEvent) => {
      if (!orbit.dragging) return;
      orbit.dragging = false;
      orbit.releasedAt = clock;
      if (wrap.hasPointerCapture(e.pointerId)) wrap.releasePointerCapture(e.pointerId);
      delete wrap.dataset.dragging;
    };
    if (canInteract) {
      wrap.addEventListener("pointermove", onMove);
      wrap.addEventListener("pointerleave", onLeave);
      wrap.addEventListener("pointerdown", onDown);
      wrap.addEventListener("pointerup", onUp);
      wrap.addEventListener("pointercancel", onUp);
    }

    // ---------------------------------------------------------------- caption crossfade
    let captionShown: string | null = "";
    let captionWant: string | null = null;
    let captionSwapAt = -1;
    const setCaption = (want: string | null, now: number) => {
      if (want === captionWant) {
        if (captionSwapAt > 0 && now >= captionSwapAt) {
          captionSwapAt = -1;
          captionShown = want;
          if (want) caption.textContent = want;
          caption.style.opacity = want ? "1" : "0";
        }
        return;
      }
      captionWant = want;
      if (isStatic) {
        captionShown = want;
        if (want) caption.textContent = want;
        caption.style.opacity = want ? "1" : "0";
        return;
      }
      caption.style.opacity = "0";
      captionSwapAt = now + (captionShown ? 0.22 : 0.01);
    };

    // ---------------------------------------------------------------- frame
    let raf = 0;
    let running = false;
    let last = 0;
    const pA = { x: 0, y: 0 };
    const pB = { x: 0, y: 0 };
    const pts: { x: number; y: number }[] = Array.from({ length: hero.refute.length + 1 }, () => ({ x: 0, y: 0 }));
    const parallax = { x: 0, y: 0 };

    const render = (time: number) => {
      const first = !isStatic && time < LOOP;
      const t = fixedT ?? (reduced ? REDUCED_T : time % LOOP);
      const phase = phaseAt(t);

      // camera: drift, pointer parallax, orbit
      parallax.x += (pointer.px * 0.32 - parallax.x) * 0.045;
      parallax.y += (pointer.py * 0.18 - parallax.y) * 0.045;
      if (!orbit.dragging) {
        const since = orbit.releasedAt < 0 ? 99 : time - orbit.releasedAt;
        const k = since < 0.4 ? 0.02 : 0.035;
        orbit.yaw += -orbit.yaw * k;
        orbit.pitch += -orbit.pitch * k;
      }
      const drift = isStatic ? 0 : Math.sin(time * 0.11) * 0.07;
      world.rotation.set(orbit.pitch, drift + orbit.yaw, 0);
      camera.position.set(CAM.x + parallax.x, CAM.y - parallax.y + (isStatic ? 0 : Math.sin(time * 0.17) * 0.05), CAM.z);
      camera.lookAt(LOOK);

      // read once
      mainU.uAssemble.value = first ? clamp01(time / 1.45) * 1.25 : 1.25;
      mainU.uRead.value = !first && t < T.readEnd ? ramp(t, 0.15, 2.05) * 1.12 - 0.06 : -1;

      // scout
      const sweep = easeInOut(ramp(t, T.scan0, T.scan1));
      const scanX = -VOL.w / 2 - 0.06 + sweep * (VOL.w + 0.12);
      const scanAmp = window01(t, T.scan0, T.scan1 + 0.05, 0.22);
      mainU.uScan.value = scanX;
      mainU.uScanAmp.value = scanAmp;
      mainU.uGuardAmp.value = t >= T.scan0 ? 1 - ramp(t, T.scan1, T.scan1 + 0.7) : 0;
      mainU.uGuardKeep.value = 0.3 * ramp(t, T.scan0 + 0.4, T.scan1 + 0.4) * (1 - ramp(t, T.fold0, T.fold0 + 0.8));
      mainPlane.position.x = scanX;
      (mainPlane.material as THREE.LineBasicMaterial).opacity = scanAmp * 0.6;
      mainPlane.visible = scanAmp > 0.001;

      // forks
      const forkPhase = clamp01(ramp(t, T.forkOut0, T.forkOut0 + 1) * (1 - ramp(t, T.fold0 + 0.4, T.fold0 + T.foldDur)));
      const pull = easeInOut(ramp(t, T.forkOut0 - 0.3, T.forkOut0 + 1.4)) * (1 - easeInOut(ramp(t, T.fold0 + 0.1, T.fold0 + T.foldDur + 0.2)));
      applyCamera(pull);
      mainU.uGain.value = 1 + 0.12 * forkPhase;
      const findAmp = ramp(t, T.find0, T.find0 + 0.45) * (1 - ramp(t, T.fold0 - 0.1, T.fold0 + 0.35));
      const pulse = 0.5 + 0.5 * Math.sin(time * 4.2);
      const ghostScan = window01(t, T.ghostScan0, T.fold0 + 0.4, 0.5);
      for (let k = 0; k < FORKS; k++) {
        const g = ghosts[k];
        const o = forkOut(t, k, FORKS);
        g.group.visible = o > 0.002;
        if (!g.group.visible) continue;
        if (tr.fan > 0) {
          const th = g.yaw * o;
          fanRel.set(-HINGE.x, 0, -HINGE.z).applyAxisAngle(Y_AXIS, th);
          g.group.position.copy(HINGE).add(fanRel);
          g.group.rotation.set(0, th, 0);
        } else {
          g.group.position.copy(g.pose).multiplyScalar(o);
          g.group.rotation.set(0, g.yaw * o, 0);
        }
        const depth = k / (FORKS - 1);
        const hov = hovered === k ? 1 : 0;
        const focus = k === FIND_FORK ? 1 + 0.6 * findAmp : 1 - 0.35 * findAmp;
        g.u.uOpacity.value = o * (0.95 - 0.35 * depth) * focus * (1 + hov * 0.9);
        const span = layout.forkSpan[k];
        const mid = (span.x0 + span.x1) / 2;
        const half = Math.max(0.03, (span.x1 - span.x0) / 2);
        const sx = mid + half * Math.sin(time * 0.9 + k * 1.7);
        g.u.uScan.value = sx;
        g.u.uScanAmp.value = ghostScan * o * 0.85;
        g.u.uBatchAmp.value = ghostScan * o * (1.25 + hov * 1.2);
        g.plane.position.x = sx;
        (g.plane.material as THREE.LineBasicMaterial).opacity = ghostScan * o * hov * 0.45;
        g.plane.visible = ghostScan > 0.001;
        if (k === FIND_FORK) {
          g.u.uFindAmp.value = findAmp;
          g.u.uFind2Amp.value = findAmp * 0.65;
          g.u.uPulse.value = pulse;
          haloU.uAmp.value = findAmp * (0.35 + 0.15 * pulse);
          haloU.uSize.value = 0.3 + 0.05 * pulse;
        }
      }

      // refute
      const places = hero.refute.length;
      const prog = refuteProgress(t, places);
      const refuteOn = t >= T.refute0 && t < T.fold0 + 0.3;
      const amps = [0, 0, 0, 0];
      for (let i = 0; i < places; i++) {
        const at = T.refute0 + (i + 1) * T.refuteSeg;
        amps[i] = t >= at ? Math.exp(-(t - at) * 3.2) : 0;
      }
      mainU.uRefAmp.value.set(amps[0], amps[1], amps[2], amps[3]);

      world.updateMatrixWorld(true);
      composer.render();

      // ------------------------------------------------ overlays
      // caption under the main volume
      setCaption(CAPTIONS[phase], time);
      projectTo(captionAnchor, world, pA);
      caption.style.transform = `translate3d(${Math.round(Math.max(pA.x, (isMobile ? 16 : copyRight + 32)))}px, ${Math.round(pA.y + 26)}px, 0)`;

      // finding: ring, leader, card
      const gf = ghosts[FIND_FORK].group;
      projectTo(findLocal, gf, pA);
      const cardW = card.offsetWidth;
      const cardH = card.offsetHeight;
      let cx: number;
      let cy: number;
      if (isMobile) {
        cx = (W - cardW) / 2;
        cy = H - cardH - 8;
      } else {
        // keep clear of the main volume: right of it if there is room, else below it
        let mx0 = Infinity, mx1 = -Infinity, my1 = -Infinity;
        for (let i = 0; i < 8; i++) {
          corner.set(i & 1 ? VOL.w / 2 : -VOL.w / 2, i & 2 ? VOL.h / 2 : -VOL.h / 2, i & 4 ? VOL.d / 2 : -VOL.d / 2);
          projectTo(corner, world, pB);
          mx0 = Math.min(mx0, pB.x); mx1 = Math.max(mx1, pB.x); my1 = Math.max(my1, pB.y);
        }
        if (mx1 + 28 + cardW <= W - 20) {
          cx = mx1 + 28;
          cy = Math.min(Math.max(pA.y + 48, 96), H - cardH - 28);
        } else {
          cx = Math.min(Math.max(pA.x - cardW * 0.35, copyRight + 24, mx0), W - cardW - 20);
          cy = Math.min(my1 + 20, H - cardH - 24);
        }
      }
      const cardOp = ramp(t, T.card0, T.card0 + 0.35) * (1 - ramp(t, T.cardOut, T.cardOut + 0.35));
      card.style.opacity = String(cardOp);
      card.style.transform = `translate3d(${Math.round(cx)}px, ${Math.round(cy + (1 - cardOp) * 8)}px, 0)`;
      card.style.visibility = cardOp > 0.001 ? "visible" : "hidden";
      stamp.dataset.on = t >= T.stamp && t < T.cardOut + 0.4 ? "true" : "false";

      ring.setAttribute("cx", pA.x.toFixed(1));
      ring.setAttribute("cy", pA.y.toFixed(1));
      ring.setAttribute("r", (9 + 2 * pulse * findAmp).toFixed(1));
      ring.style.opacity = String(findAmp);

      // leader: from the ring to the card's nearest top corner
      // drop onto the card's top edge, as close under the finding as the card allows
      pB.x = Math.min(Math.max(pA.x, cx + 28), cx + cardW - 28);
      pB.y = cy;
      const lp = ramp(t, T.leader0, T.leader1) * (1 - ramp(t, T.cardOut, T.cardOut + 0.35));
      const dx = pB.x - pA.x;
      const dy = pB.y - pA.y;
      const len = Math.hypot(dx, dy) || 1;
      const sx0 = pA.x + (dx / len) * 12;
      const sy0 = pA.y + (dy / len) * 12;
      leader.setAttribute("d", `M${sx0.toFixed(1)} ${sy0.toFixed(1)} L${(sx0 + (pB.x - sx0) * lp).toFixed(1)} ${(sy0 + (pB.y - sy0) * lp).toFixed(1)}`);
      leader.style.opacity = lp > 0 ? "1" : "0";

      // refute trace: finding → each place a guard could hide
      pts[0].x = pA.x;
      pts[0].y = pA.y;
      for (let i = 0; i < places; i++) projectTo(placeLocal[i], world, pts[i + 1]);
      if (refuteOn) {
        let d = `M${pts[0].x.toFixed(1)} ${pts[0].y.toFixed(1)}`;
        const whole = Math.floor(prog);
        for (let i = 1; i <= whole && i <= places; i++) d += ` L${pts[i].x.toFixed(1)} ${pts[i].y.toFixed(1)}`;
        let hx = pts[Math.min(whole, places)].x;
        let hy = pts[Math.min(whole, places)].y;
        if (whole < places) {
          const f = prog - whole;
          const a = pts[whole];
          const b = pts[whole + 1];
          hx = a.x + (b.x - a.x) * f;
          hy = a.y + (b.y - a.y) * f;
          d += ` L${hx.toFixed(1)} ${hy.toFixed(1)}`;
        }
        trace.setAttribute("d", d);
        const fade = 1 - ramp(t, T.fold0 - 0.1, T.fold0 + 0.3);
        trace.style.opacity = String((prog >= places ? 0.5 : 0.9) * fade);
        head.setAttribute("cx", hx.toFixed(1));
        head.setAttribute("cy", hy.toFixed(1));
        head.style.opacity = String(prog < places && prog > 0 ? 1 : 0);
      } else {
        trace.style.opacity = "0";
        head.style.opacity = "0";
      }
      for (let i = 0; i < places; i++) {
        const reached = refuteOn && prog >= i + 1;
        const age = t - (T.refute0 + (i + 1) * T.refuteSeg);
        const fade = 1 - ramp(t, T.fold0 - 0.1, T.fold0 + 0.3);
        const op = reached ? (age < 0.9 ? 1 : 0.5) * fade : 0;
        const rr = placeRings[i];
        if (rr) {
          rr.setAttribute("cx", pts[i + 1].x.toFixed(1));
          rr.setAttribute("cy", pts[i + 1].y.toFixed(1));
          rr.setAttribute("r", (reached ? 4 + 5 * clamp01(age / 0.35) : 3).toFixed(1));
          rr.style.opacity = String(op);
        }
        const ix = placeIdx[i];
        if (ix) {
          ix.setAttribute("x", (pts[i + 1].x + 9).toFixed(1));
          ix.setAttribute("y", (pts[i + 1].y - 7).toFixed(1));
          ix.style.opacity = String(reached ? Math.max(op, 0.7 * fade) : 0);
        }
        const row = refuteRows[i];
        if (row) row.dataset.on = reached && t < T.cardOut + 0.4 ? "true" : "false";
      }
      card.dataset.mode = t >= T.refute0 - 0.1 && t < T.cardOut + 0.5 ? "refute" : "evidence";

      // hover: which fork is under the pointer
      hovered = -1;
      if (canInteract && pointer.inside && !orbit.dragging && forkPhase > 0.6 && inObjectZone(pointer.x)) {
        ndc.set((pointer.x / W) * 2 - 1, -(pointer.y / H) * 2 + 1);
        ray.setFromCamera(ndc, camera);
        let best = Infinity;
        hitBox.copy(volBox).applyMatrix4(world.matrixWorld);
        const mainHit = ray.ray.intersectBox(hitBox, hitPoint);
        const mainDist = mainHit ? ray.ray.origin.distanceTo(hitPoint) : Infinity;
        for (let k = 0; k < FORKS; k++) {
          const g = ghosts[k];
          if (!g.group.visible) continue;
          hitBox.copy(volBox).applyMatrix4(g.group.matrixWorld);
          if (ray.ray.intersectBox(hitBox, hitPoint)) {
            const dist = ray.ray.origin.distanceTo(hitPoint);
            if (dist < best && dist < mainDist - 0.2) {
              best = dist;
              hovered = k;
            }
          }
        }
      }
      if (hovered >= 0) {
        const f = hero.forks[hovered];
        const text = `Fork ${forkLabel(hovered)} · ${f.families.join(", ")} · ${f.routes} routes`;
        if (tip.textContent !== text) tip.textContent = text;
        tip.style.opacity = "1";
        const tw = tip.offsetWidth;
        const tx = pointer.x + 16 + tw > W - 12 ? pointer.x - 16 - tw : pointer.x + 16;
        tip.style.transform = `translate3d(${Math.round(tx)}px, ${Math.round(pointer.y + 18)}px, 0)`;
      } else {
        tip.style.opacity = "0";
      }
      wrap.dataset.grab = canInteract && pointer.inside && inObjectZone(pointer.x) ? "true" : "false";
    };

    const loop = (now: number) => {
      if (!running) return;
      const dt = last ? Math.min(0.05, (now - last) / 1000) : 0;
      last = now;
      clock += dt;
      render(clock);
      raf = requestAnimationFrame(loop);
    };
    const start = () => {
      if (running || isStatic) return;
      running = true;
      last = 0;
      raf = requestAnimationFrame(loop);
    };
    const stop = () => {
      running = false;
      cancelAnimationFrame(raf);
    };

    let visible = true;
    const sync = () => {
      if (visible && document.visibilityState === "visible") start();
      else stop();
    };
    const io = new IntersectionObserver(
      (entries) => {
        visible = entries[0]?.isIntersecting ?? true;
        sync();
      },
      { rootMargin: "80px" },
    );
    io.observe(wrap);
    document.addEventListener("visibilitychange", sync);

    const ro = new ResizeObserver(() => {
      fit();
      render(clock);
    });
    ro.observe(wrap);
    fit();
    render(isStatic ? LOOP + 1 : 0);
    wrap.dataset.ready = "true";
    sync();

    return () => {
      stop();
      io.disconnect();
      ro.disconnect();
      document.removeEventListener("visibilitychange", sync);
      if (canInteract) {
        wrap.removeEventListener("pointermove", onMove);
        wrap.removeEventListener("pointerleave", onLeave);
        wrap.removeEventListener("pointerdown", onDown);
        wrap.removeEventListener("pointerup", onUp);
        wrap.removeEventListener("pointercancel", onUp);
      }
      mainGeo.dispose();
      ghostGeo.dispose();
      for (const bg of batchGeos) bg.dispose();
      mainMat.dispose();
      halo.geometry.dispose();
      (halo.material as THREE.Material).dispose();
      mainPlane.geometry.dispose();
      (mainPlane.material as THREE.Material).dispose();
      for (const g of ghosts) {
        g.mat.dispose();
        g.plane.geometry.dispose();
        (g.plane.material as THREE.Material).dispose();
      }
      bloom.dispose();
      composer.dispose();
      renderer.dispose();
      delete wrap.dataset.ready;
    };
  }, [slotId]);

  const f = hero.finding;
  const [method, path] = f.route.split(" ");
  const indent = Math.min(...f.lines.filter(([, l]) => l.trim()).map(([, l]) => l.length - l.trimStart().length));
  const shown = f.lines.filter(([n]) => n >= 69);

  return (
    <div ref={wrapRef} className={`${s.wrap} ${className ?? ""}`} aria-hidden="true">
      <canvas ref={canvasRef} className={s.canvas} />
      <svg ref={svgRef} className={s.svg} preserveAspectRatio="none">
        <path ref={traceRef} className={s.trace} d="" />
        <circle ref={headRef} className={s.head} r="2.5" cx="-10" cy="-10" />
        {hero.refute.map((p, i) => (
          <circle
            key={p.path}
            ref={(el) => {
              placeRingRefs.current[i] = el;
            }}
            className={s.placeRing}
            r="3"
            cx="-10"
            cy="-10"
          />
        ))}
        {hero.refute.map((p, i) => (
          <text
            key={p.path}
            ref={(el) => {
              placeIdxRefs.current[i] = el;
            }}
            className={s.placeIdx}
            x="-10"
            y="-10"
          >
            {i + 1}
          </text>
        ))}
        <path ref={leaderRef} className={s.leader} d="" />
        <circle ref={ringRef} className={s.ring} r="9" cx="-10" cy="-10" />
      </svg>

      <div ref={captionRef} className={s.caption} />

      <div ref={cardRef} className={s.card}>
        <div className={s.cardHead}>
          <span className={s.dot} />
          <span>Finding</span>
          <span className={s.cardFork}>fork {forkLabel(hero.findingFork)}</span>
        </div>
        <p className={s.cardTitle}>
          <span className="mono">
            <span className={s.method}>{method}</span> {path}
          </span>{" "}
          and {f.siblings} sibling routes
        </p>
        <p className={s.cardWhy}>Weaker than siblings: any shared chat grants access</p>
        <div className={s.swap}>
        <pre className={s.code}>
          {shown.map(([n, line]) => (
            <span key={n} className={n === f.line ? s.codeHit : s.codeLine}>
              <span className={s.ln}>{n}</span>
              {line
                .slice(indent)
                .split("(")
                .flatMap((part, i) => (i === 0 ? [part] : [<span key={i}>(<wbr /></span>, part]))}
              {"\n"}
            </span>
          ))}
        </pre>
        <div className={s.refute}>
          <p className={s.refuteHead}>Refute: does any check elsewhere block it?</p>
          <ol className={s.refuteList}>
            {hero.refute.map((p, i) => (
              <li
                key={p.path}
                ref={(el) => {
                  refuteRowRefs.current[i] = el;
                }}
                data-on="false"
              >
                <span className={s.rIdx}>{i + 1}</span>
                <span className="mono">{p.path}</span>
                <span className={s.rRole}>{p.role}</span>
              </li>
            ))}
          </ol>
        </div>
        </div>
        <div className={s.cardFoot}>
          <span>
            <span className="mono">files.py:{f.line}</span> <span className={s.sep}>·</span> quote verified
          </span>
          <span className={`${s.prob} mono`}>p = —</span>
        </div>
        <div ref={stampRef} className={s.stamp} data-on="false">
          Survives refute
        </div>
      </div>

      <div ref={tipRef} className={s.tip} />
    </div>
  );
}
