import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { EffectComposer } from 'three/examples/jsm/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/examples/jsm/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/examples/jsm/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/examples/jsm/postprocessing/OutputPass.js';
import { ShaderPass } from 'three/examples/jsm/postprocessing/ShaderPass.js';
import { b2t } from './cameras.js';
import { buildColliders, WalkControls } from './controls.js';
import { DoorManager } from './doors.js';
import { detectTouchMode, HudUI } from './ui.js';

const params = new URLSearchParams(window.location.search);
const initialShot = Math.max(0, Math.min(6, parseInt(params.get('shot') || '0', 10) || 0));
const initialMood = ['day', 'dusk', 'night'].includes(params.get('mood')) ? params.get('mood') : 'day';
const showHud = params.get('hud') !== '0';
const isTouch = detectTouchMode();

const wrap = document.getElementById('canvas-wrap');
const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance', preserveDrawingBuffer: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, isTouch ? 1.5 : 2));
renderer.setSize(window.innerWidth, window.innerHeight);
renderer.outputColorSpace = THREE.SRGBColorSpace;
// D5-style AgX filmic tone mapping (silky highlights, natural architectural saturation!)
renderer.toneMapping = THREE.AgXToneMapping;
renderer.toneMappingExposure = 1.0;
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
wrap.appendChild(renderer.domElement);

const scene = new THREE.Scene();
scene.background = new THREE.Color(0x9bc4e8);
scene.fog = new THREE.FogExp2(0xcde2f5, 0.0010);

const camera = new THREE.PerspectiveCamera(50, window.innerWidth / window.innerHeight, 0.08, 950);

// Sky dome shader for crisp Day / fiery Dusk / deep indigo Night
const skyUniforms = {
  uTop: { value: new THREE.Color(0x4182c4) },
  uHorizon: { value: new THREE.Color(0xd7e8f8) },
  uBottom: { value: new THREE.Color(0x88997c) },
};
const skyMat = new THREE.ShaderMaterial({
  side: THREE.BackSide,
  depthWrite: false,
  uniforms: skyUniforms,
  vertexShader: `varying vec3 vDir; void main() { vDir = normalize(position); gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
  fragmentShader: `
    uniform vec3 uTop, uHorizon, uBottom;
    varying vec3 vDir;
    void main() {
      float y = clamp(vDir.y, -1.0, 1.0);
      vec3 col = y >= 0.0 ? mix(uHorizon, uTop, pow(y, 0.50)) : mix(uHorizon, uBottom, pow(-y, 0.45));
      gl_FragColor = vec4(col, 1.0);
    }`,
});
scene.add(new THREE.Mesh(new THREE.SphereGeometry(750, 32, 16), skyMat));

// Real-time directional sun strictly for live moving Door_* shadows (static unit shadows come from Cycles GI!)
const sunLight = new THREE.DirectionalLight(0xfff4e0, 0.45);
sunLight.position.set(14, 18, 22);
sunLight.target.position.set(7.0, 1.2, -5.5);
sunLight.castShadow = true;
const shadowSize = isTouch ? 1024 : 2048;
sunLight.shadow.mapSize.set(shadowSize, shadowSize);
sunLight.shadow.camera.left = -10;
sunLight.shadow.camera.right = 10;
sunLight.shadow.camera.top = 10;
sunLight.shadow.camera.bottom = -10;
sunLight.shadow.camera.near = 2;
sunLight.shadow.camera.far = 55;
sunLight.shadow.bias = -0.0005;
sunLight.shadow.normalBias = 0.025;
scene.add(sunLight);
scene.add(sunLight.target);

// Minimal hemisphere bounce ONLY so dynamic prop undersides aren't pitch black (keeps GI contrast deep!)
const hemiLight = new THREE.HemisphereLight(0xd4e6ff, 0x7c6f5e, 0.12);
scene.add(hemiLight);

// Subtle warm D5 post-processing pipeline: RenderPass -> UnrealBloomPass -> OutputPass (AgX) -> D5GradePass
const supportsHalfFloatRT = renderer.capabilities.isWebGL2
  && (renderer.extensions.has('EXT_color_buffer_half_float') || renderer.extensions.has('EXT_color_buffer_float'));
const renderTarget = new THREE.WebGLRenderTarget(
  window.innerWidth * renderer.getPixelRatio(),
  window.innerHeight * renderer.getPixelRatio(),
  supportsHalfFloatRT ? { type: THREE.HalfFloatType } : {},
);
const composer = new EffectComposer(renderer, renderTarget);
composer.addPass(new RenderPass(scene, camera));
const bloomPass = new UnrealBloomPass(new THREE.Vector2(window.innerWidth, window.innerHeight), 0.14, 0.52, 1.02);
composer.addPass(bloomPass);
composer.addPass(new OutputPass());

const D5GradeShader = {
  uniforms: {
    tDiffuse: { value: null },
    uContrast: { value: 1.05 },
    uSaturation: { value: 1.06 },
    uVignette: { value: 0.12 },
  },
  vertexShader: `varying vec2 vUv; void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
  fragmentShader: `
    uniform sampler2D tDiffuse;
    uniform float uContrast, uSaturation, uVignette;
    varying vec2 vUv;
    void main() {
      vec4 c = texture2D(tDiffuse, vUv);
      vec3 col = c.rgb;
      // Subtle photographic S-curve contrast
      col = (col - 0.5) * uContrast + 0.5;
      // Gentle film saturation
      float luma = dot(col, vec3(0.2126, 0.7152, 0.0722));
      col = mix(vec3(luma), col, uSaturation);
      // Soft architectural lens vignette
      vec2 d = vUv - 0.5;
      float vig = 1.0 - smoothstep(0.38, 0.88, length(d)) * uVignette;
      col *= vig;
      gl_FragColor = vec4(clamp(col, 0.0, 1.0), c.a);
    }`,
};
const gradePass = new ShaderPass(D5GradeShader);
composer.addPass(gradePass);

const texLoader = new THREE.TextureLoader();
const gltfLoader = new GLTFLoader();
const pmrem = new THREE.PMREMGenerator(renderer);
pmrem.compileEquirectangularShader();

function loadLM(url, isAO = false) {
  return new Promise((resolve) => {
    texLoader.load(
      url,
      (t) => {
        t.flipY = false;
        t.colorSpace = isAO ? THREE.NoColorSpace : THREE.SRGBColorSpace;
        t.channel = 1;
        t.generateMipmaps = false;
        t.minFilter = THREE.LinearFilter;
        t.magFilter = THREE.LinearFilter;
        t.needsUpdate = true;
        resolve(t);
      },
      undefined,
      () => resolve(null),
    );
  });
}

function loadEnvPNG(url) {
  return new Promise((resolve) => {
    texLoader.load(
      url,
      (tex) => {
        tex.mapping = THREE.EquirectangularReflectionMapping;
        tex.colorSpace = THREE.SRGBColorSpace;
        const envRT = pmrem.fromEquirectangular(tex);
        tex.dispose();
        resolve(envRT.texture);
      },
      undefined,
      () => resolve(null),
    );
  });
}

function setProgress(pct, msg) {
  const fill = document.getElementById('loading-fill');
  const txt = document.getElementById('loading-status');
  if (fill) fill.style.width = `${pct}%`;
  if (txt && msg) txt.textContent = msg;
}

function upgradeToPhysical(mat, opts = {}) {
  const pm = new THREE.MeshPhysicalMaterial({
    name: mat.name,
    color: mat.color ? mat.color.clone() : new THREE.Color(0xffffff),
    map: mat.map || null,
    normalMap: mat.normalMap || null,
    normalScale: mat.normalScale ? mat.normalScale.clone() : new THREE.Vector2(1, 1),
    roughnessMap: mat.roughnessMap || null,
    roughness: mat.roughness ?? 0.5,
    metalness: mat.metalness ?? 0.0,
    side: mat.side,
    clearcoat: opts.clearcoat ?? 0.0,
    clearcoatRoughness: opts.clearcoatRoughness ?? 0.2,
    sheen: opts.sheen ?? 0.0,
    sheenRoughness: opts.sheenRoughness ?? 0.7,
    sheenColor: opts.sheenColor ?? new THREE.Color(0xfff4ea),
    envMapIntensity: opts.envMapIntensity ?? 0.14,
  });
  return pm;
}

const state = {
  spec: null,
  controls: null,
  doors: null,
  ui: null,
  ultraMode: true,
  baseFov: 50,
  zoomOffset: 0,
  mood: initialMood,
  shot: initialShot,
  shellMainMats: [],
  shellDetailMats: [],
  furnMainMats: [],
  doorOakMats: [],
  doorWhiteMats: [],
  cityMats: [],
  cityCanopyMats: [],
  cityCobogoMats: [],
  filmMat: null,
  bulbMat: null,
  kledMat: null,
  lightmaps: { day: {}, dusk: {}, night: {} },
  envs: { day: null, dusk: null, night: null },
  ao: { shell_main: null, furn_main: null },
};

function applyMood(mood) {
  state.mood = mood;
  if (state.ui) state.ui.setActiveMood(mood);

  const lm = state.lightmaps[mood];
  const useMain = lm.shell_main || state.lightmaps.day.shell_main;
  const useDetail = lm.shell_detail || state.lightmaps.day.shell_detail;
  const useFurn = lm.furn_main || state.lightmaps.day.furn_main;

  if (state.envs[mood]) {
    scene.environment = state.envs[mood];
  }

  if (mood === 'day') {
    skyUniforms.uTop.value.setHex(0x5b9cd8);
    skyUniforms.uHorizon.value.setHex(0xe8f2fc);
    skyUniforms.uBottom.value.setHex(0x9fb08b);
    scene.fog.color.setHex(0xe4effa);
    scene.fog.density = 0.0007;
    sunLight.color.setHex(0xfff5e4);
    sunLight.intensity = 0.55;
    sunLight.position.set(14, 18, 22);
    hemiLight.color.setHex(0xdcebff);
    hemiLight.groundColor.setHex(0x8a7a66);
    hemiLight.intensity = 0.14;
    scene.environmentIntensity = 0.58;
    renderer.toneMappingExposure = 0.96;
    bloomPass.threshold = 1.12;
    bloomPass.strength = 0.08;
    gradePass.uniforms.uContrast.value = 1.12;
    gradePass.uniforms.uSaturation.value = 1.14;
    gradePass.uniforms.uVignette.value = 0.12;
    if (state.filmMat) state.filmMat.emissiveIntensity = 1.35;
    if (state.bulbMat) state.bulbMat.emissiveIntensity = 0.9;
    if (state.kledMat) state.kledMat.emissiveIntensity = 1.8;
    state.doorOakMats.forEach((m) => { m.emissive.setHex(0x462a12); m.emissiveIntensity = 0.24; });
    state.doorWhiteMats.forEach((m) => { m.emissive.setHex(0x524e48); m.emissiveIntensity = 0.16; });
    state.cityCanopyMats.forEach((m) => { m.emissive.setHex(0x465e1e); m.emissiveIntensity = 0.48; });
    state.cityCobogoMats.forEach((m) => { m.emissive.setHex(0x7c5c4b); m.emissiveIntensity = 0.62; });
    state.cityMats.forEach((m) => { m.emissive.setHex(0x44423d); m.emissiveIntensity = 0.36; });
  } else if (mood === 'dusk') {
    skyUniforms.uTop.value.setHex(0x1f2858);
    skyUniforms.uHorizon.value.setHex(0xf2863e);
    skyUniforms.uBottom.value.setHex(0x382420);
    scene.fog.color.setHex(0x90543e);
    scene.fog.density = 0.0014;
    sunLight.color.setHex(0xff8430);
    sunLight.intensity = 0.55;
    sunLight.position.set(-10, 8, -28);
    hemiLight.color.setHex(0x6a6aa0);
    hemiLight.groundColor.setHex(0x422a20);
    hemiLight.intensity = 0.07;
    scene.environmentIntensity = 0.65;
    renderer.toneMappingExposure = 1.24;
    bloomPass.threshold = 0.84;
    bloomPass.strength = 0.20;
    gradePass.uniforms.uContrast.value = 1.09;
    gradePass.uniforms.uSaturation.value = 1.12;
    gradePass.uniforms.uVignette.value = 0.12;
    if (state.filmMat) state.filmMat.emissiveIntensity = 2.0;
    if (state.bulbMat) state.bulbMat.emissiveIntensity = 3.8;
    if (state.kledMat) state.kledMat.emissiveIntensity = 4.2;
    state.doorOakMats.forEach((m) => { m.emissive.setHex(0x361c0c); m.emissiveIntensity = 0.22; });
    state.doorWhiteMats.forEach((m) => { m.emissive.setHex(0x36261a); m.emissiveIntensity = 0.14; });
    state.cityCanopyMats.forEach((m) => { m.emissive.setHex(0x1c1a14); m.emissiveIntensity = 0.24; });
    state.cityCobogoMats.forEach((m) => { m.emissive.setHex(0x8c4224); m.emissiveIntensity = 0.78; });
    state.cityMats.forEach((m) => { m.emissive.setHex(0x281c20); m.emissiveIntensity = 0.20; });
  } else {
    // TRUE MOODY LUXURY D5 NIGHT INTERIOR
    skyUniforms.uTop.value.setHex(0x040712);
    skyUniforms.uHorizon.value.setHex(0x101830);
    skyUniforms.uBottom.value.setHex(0x07090f);
    scene.fog.color.setHex(0x0b1022);
    scene.fog.density = 0.0018;
    sunLight.intensity = 0.0;
    hemiLight.color.setHex(0x1c2640);
    hemiLight.groundColor.setHex(0x140e0a);
    hemiLight.intensity = 0.04;
    scene.environmentIntensity = 0.50;
    renderer.toneMappingExposure = 1.38;
    bloomPass.threshold = 0.72;
    bloomPass.strength = 0.26;
    gradePass.uniforms.uContrast.value = 1.11;
    gradePass.uniforms.uSaturation.value = 1.10;
    gradePass.uniforms.uVignette.value = 0.12;
    if (state.filmMat) state.filmMat.emissiveIntensity = 2.6;
    if (state.bulbMat) state.bulbMat.emissiveIntensity = 5.2;
    if (state.kledMat) state.kledMat.emissiveIntensity = 5.6;
    state.doorOakMats.forEach((m) => { m.emissive.setHex(0x221409); m.emissiveIntensity = 0.20; });
    state.doorWhiteMats.forEach((m) => { m.emissive.setHex(0x201812); m.emissiveIntensity = 0.12; });
    state.cityCanopyMats.forEach((m) => { m.emissive.setHex(0x030504); m.emissiveIntensity = 0.06; });
    state.cityCobogoMats.forEach((m) => { m.emissive.setHex(0x18100c); m.emissiveIntensity = 0.14; });
    state.cityMats.forEach((m) => { m.emissive.setHex(0x0b0e18); m.emissiveIntensity = 0.10; });
  }

  const lmIntensity = mood === 'day' ? 2.65 : (mood === 'dusk' ? 3.2 : 3.6);
  const aoStrength = mood === 'day' ? 0.55 : 0.42;
  for (const m of state.shellMainMats) {
    if (useMain) { m.lightMap = useMain; m.lightMapIntensity = lmIntensity; }
    if (state.ao.shell_main) { m.aoMap = state.ao.shell_main; m.aoMapIntensity = aoStrength; }
    m.needsUpdate = true;
  }
  for (const m of state.shellDetailMats) {
    if (useDetail) { m.lightMap = useDetail; m.lightMapIntensity = lmIntensity; m.needsUpdate = true; }
  }
  for (const m of state.furnMainMats) {
    if (useFurn) { m.lightMap = useFurn; m.lightMapIntensity = lmIntensity; }
    if (state.ao.furn_main) { m.aoMap = state.ao.furn_main; m.aoMapIntensity = aoStrength; }
    m.needsUpdate = true;
  }
}

function renderFrame() {
  if (state.ultraMode) {
    composer.render();
  } else {
    renderer.render(scene, camera);
  }
}

function computeEffectiveFov(baseFov, aspect) {
  if (aspect >= 1.0) return baseFov;
  const targetHfov = THREE.MathUtils.degToRad(62);
  const minVfov = THREE.MathUtils.radToDeg(2 * Math.atan(Math.tan(targetHfov / 2) / Math.max(aspect, 0.45)));
  return Math.min(76, Math.max(baseFov, minVfov));
}

function updateCameraProjection() {
  const aspect = window.innerWidth / Math.max(1, window.innerHeight);
  camera.aspect = aspect;
  camera.fov = THREE.MathUtils.clamp(computeEffectiveFov(state.baseFov, aspect) + state.zoomOffset, 32, 78);
  camera.updateProjectionMatrix();
}

function goToShot(idx) {
  if (!state.spec || !state.controls) return;
  const cam = state.spec.photo_cameras[idx] || state.spec.photo_cameras[0];
  state.shot = idx;
  state.baseFov = cam.fov || 50;
  state.zoomOffset = 0;
  updateCameraProjection();
  state.controls.setPose(b2t(...cam.pos), b2t(...cam.target));
  if (state.ui) state.ui.setActiveShot(idx);
}

async function init() {
  setProgress(12, 'Loading floor plan specification…');
  const spec = await (await fetch('./floorplan_spec.json')).json();
  state.spec = spec;

  setProgress(25, 'Loading 2048px Cycles GI lightmaps, AO & 360° HDRIs…');
  const [aoShell, aoFurn, envDay, envDusk, envNight] = await Promise.all([
    loadLM('./lightmaps/ao_shell_main.png', true),
    loadLM('./lightmaps/ao_furn_main.png', true),
    loadEnvPNG('./lightmaps/env_day.png'),
    loadEnvPNG('./lightmaps/env_dusk.png'),
    loadEnvPNG('./lightmaps/env_night.png'),
  ]);
  state.ao = { shell_main: aoShell, furn_main: aoFurn };
  state.envs = { day: envDay, dusk: envDusk, night: envNight };

  for (const mood of ['day', 'dusk', 'night']) {
    const [shell_main, shell_detail, furn_main] = await Promise.all([
      loadLM(`./lightmaps/${mood}_shell_main.png`),
      loadLM(`./lightmaps/${mood}_shell_detail.png`),
      loadLM(`./lightmaps/${mood}_furn_main.png`),
    ]);
    state.lightmaps[mood] = { shell_main, shell_detail, furn_main };
  }

  setProgress(58, 'Loading D5-detail apartment & SQS 105 Brasília…');
  const [unitGltf, cityGltf] = await Promise.all([
    gltfLoader.loadAsync('./models/varda_unit.glb'),
    gltfLoader.loadAsync('./models/brasilia_city.glb'),
  ]);

  setProgress(86, 'Upgrading PBR shaders (clearcoat, sheen, AgX)…');
  const caches = { main: new Map(), detail: new Map(), furn: new Map() };
  const DETAIL_NAMES = new Set(['Shell_Cobogos', 'Shell_WindowFrames_Tracks']);
  const PHYS_PRESETS = {
    Shell_Floor_Parquet: { clearcoat: 0.48, clearcoatRoughness: 0.18, envMapIntensity: 1.05 },
    Shell_Floor_Porcelain: { clearcoat: 0.38, clearcoatRoughness: 0.16, envMapIntensity: 1.15 },
    Shell_Floor_Hydraulic: { clearcoat: 0.22, clearcoatRoughness: 0.26, envMapIntensity: 0.62 },
    Furn_Marble_Parana: { clearcoat: 0.48, clearcoatRoughness: 0.12, envMapIntensity: 1.10 },
    Furn_Lacquer_White: { clearcoat: 0.18, clearcoatRoughness: 0.24, envMapIntensity: 0.38 },
    Furn_Chairs_BoucleRust: { sheen: 0.80, sheenRoughness: 0.68, envMapIntensity: 0.08 },
    Furn_Fabric_OatLinen: { sheen: 0.70, sheenRoughness: 0.72, envMapIntensity: 0.08 },
    Furn_Rugs_Cream: { sheen: 0.65, sheenRoughness: 0.78, envMapIntensity: 0.06 },
    Furn_Leather_Cognac: { clearcoat: 0.22, clearcoatRoughness: 0.34, envMapIntensity: 0.45 },
    Furn_Wood_Freijo: { clearcoat: 0.12, clearcoatRoughness: 0.38, envMapIntensity: 0.26 },
  };

  unitGltf.scene.traverse((obj) => {
    if (!obj.isMesh || !obj.material) return;
    const n = obj.name;
    const mat = obj.material;

    // Only interactive Doors cast live Three.js shadows onto baked floor/walls!
    obj.castShadow = n.startsWith('Door_');
    obj.receiveShadow = n === 'Shell_Floor_Parquet' || n === 'Shell_Floor_Porcelain' || n === 'Shell_Walls_Plaster';

    if (n.startsWith('Glass_')) {
      mat.transparent = true;
      mat.depthWrite = false;
      mat.side = THREE.DoubleSide;
      mat.envMapIntensity = 1.35;
      if (n.includes('Mirror')) {
        mat.transparent = false;
        mat.depthWrite = true;
        mat.metalness = 0.98;
        mat.roughness = 0.02;
      } else if (n.includes('Shower')) {
        mat.opacity = 0.14;
      }
      return;
    }
    if (n === 'Furn_Steel_Brushed' || n === 'Furn_Steel_Dark' || n === 'Furn_Metal_Black') {
      const c = mat.clone();
      c.envMapIntensity = 1.35;
      if (n === 'Furn_Metal_Black') {
        c.color.setHex(0x282a2e);
        c.roughness = 0.34;
        c.metalness = 0.55;
      }
      obj.material = c;
      return;
    }
    if (n.includes('FilmProjection')) { state.filmMat = mat; return; }
    if (n.includes('TrackBulbs')) { state.bulbMat = mat; return; }
    if (n.includes('KitchenLED')) { state.kledMat = mat; return; }

    if (n.startsWith('Door_')) {
      const c = upgradeToPhysical(mat, { clearcoat: 0.10, clearcoatRoughness: 0.38, envMapIntensity: 0.25 });
      obj.material = c;
      if (n.includes('Muxarabi') || n.includes('Entry') || n.includes('Master')) state.doorOakMats.push(c);
      else if (!n.includes('Laundry')) state.doorWhiteMats.push(c);
      return;
    }

    if (obj.geometry.attributes.uv1) {
      let bucket = null, arr = null;
      if (DETAIL_NAMES.has(n)) { bucket = caches.detail; arr = state.shellDetailMats; }
      else if (n.startsWith('Shell_')) { bucket = caches.main; arr = state.shellMainMats; }
      else if (n.startsWith('Furn_')) { bucket = caches.furn; arr = state.furnMainMats; }

      if (bucket && arr) {
        const key = `${mat.uuid}_${n in PHYS_PRESETS ? n : 'std'}`;
        if (!bucket.has(key)) {
          const pm = upgradeToPhysical(mat, PHYS_PRESETS[n] || { envMapIntensity: 0.12 });
          if (n === 'Shell_Walls_Plaster') {
            pm.polygonOffset = true;
            pm.polygonOffsetFactor = 1;
            pm.polygonOffsetUnits = 1;
          }
          bucket.set(key, pm);
          arr.push(pm);
        }
        obj.material = bucket.get(key);
      }
    } else if (mat) {
      mat.envMapIntensity = 0.32;
    }
  });

  cityGltf.scene.traverse((obj) => {
    if (!obj.isMesh || !obj.material) return;
    const c = obj.material.clone();
    obj.material = c;
    if (obj.name.includes('TreeCanopies') || obj.name.includes('PalmFronds')) {
      c.alphaTest = 0.38;
      c.transparent = false;
      c.side = THREE.DoubleSide;
      state.cityCanopyMats.push(c);
    } else if (obj.name.includes('TreeTrunks')) {
      c.side = THREE.DoubleSide;
    } else if (obj.name.includes('Facing_Cobogo')) {
      state.cityCobogoMats.push(c);
    } else {
      state.cityMats.push(c);
    }
  });

  scene.add(cityGltf.scene);
  scene.add(unitGltf.scene);

  const colliders = buildColliders(spec);
  state.doors = new DoorManager(spec, unitGltf.scene);
  state.controls = new WalkControls(camera, renderer.domElement, colliders, state.doors, {
    onTap: (clientX, clientY) => {
      state.ui?.closeMobileMenu();
      const rect = renderer.domElement.getBoundingClientRect();
      const ndcX = ((clientX - rect.left) / rect.width) * 2 - 1;
      const ndcY = -(((clientY - rect.top) / rect.height) * 2 - 1);
      const tappedDoor = state.doors.pickDoorAtNdc(ndcX, ndcY, camera);
      if (tappedDoor) state.doors.toggle(tappedDoor);
    },
    onPinchZoom: (deltaFov) => {
      state.zoomOffset = THREE.MathUtils.clamp(state.zoomOffset + deltaFov, -20, 22);
      updateCameraProjection();
    },
  });
  state.ui = new HudUI(spec, {
    onSelectShot: (i) => goToShot(i),
    onSelectMood: (m) => applyMood(m),
    onToggleMuxarabi: () => state.doors.toggleMuxarabiAll(),
    onToggleQuality: () => {
      state.ultraMode = !state.ultraMode;
      return state.ultraMode;
    },
    onMoveJoystick: (x, y) => state.controls.setMoveInput(x, y),
    onLookJoystick: (x, y) => state.controls.setLookInput(x, y),
    onInteractDoor: () => {
      if (state.doors.hoveredDoor) state.doors.toggle(state.doors.hoveredDoor);
    },
  });
  state.ui.setVisible(showHud);

  window.addEventListener('keydown', (e) => {
    if (e.code.startsWith('Digit')) {
      const n = parseInt(e.code.replace('Digit', ''), 10);
      if (n >= 1 && n <= spec.photo_cameras.length) goToShot(n - 1);
    } else if (e.code === 'KeyE' && state.doors.hoveredDoor) {
      state.doors.toggle(state.doors.hoveredDoor);
    } else if (e.code === 'KeyM') {
      state.doors.toggleMuxarabiAll();
    }
  });
  renderer.domElement.addEventListener('click', () => {
    if (state.controls.locked && state.doors.hoveredDoor) state.doors.toggle(state.doors.hoveredDoor);
  });
  const handleResize = () => {
    updateCameraProjection();
    renderer.setSize(window.innerWidth, window.innerHeight);
    composer.setSize(window.innerWidth, window.innerHeight);
    bloomPass.resolution.set(window.innerWidth, window.innerHeight);
  };
  window.addEventListener('resize', handleResize);
  window.addEventListener('orientationchange', () => setTimeout(handleResize, 120));

  applyMood(initialMood);
  goToShot(initialShot);
  renderFrame();

  setProgress(100, 'Ready');
  document.getElementById('loading-overlay').classList.add('done');

  window.__VARDA_SET_STATE__ = (shotIdx, mood) => {
    if (mood) applyMood(mood);
    if (typeof shotIdx === 'number') goToShot(shotIdx);
    state.doors.update(0.016, camera);
    state.ui.update(camera, state.doors.hoveredDoor);
    renderFrame();
  };
  window.__VARDA_DEBUG__ = () => ({
    camBlenderXY: [camera.position.x, -camera.position.z],
    fov: Number(camera.fov.toFixed(2)),
    yaw: Number(state.controls.yaw.toFixed(4)),
    pitch: Number(state.controls.pitch.toFixed(4)),
    isTouch: state.ui.isTouch,
    muxarabiYawDeg: state.doors.doors.filter((d) => d.spec.name.startsWith('Door_Muxarabi_')).map((d) => Math.round(THREE.MathUtils.radToDeg(d.obj.rotation.y))),
  });
  window.__VARDA_TEST_WALK__ = (bx0, by0, targetX, targetY, steps = 40) => {
    state.controls.setPose(b2t(bx0, by0, 1.58), b2t(targetX, targetY, 1.58));
    state.controls.keys.add('KeyW');
    for (let i = 0; i < steps; i++) state.controls.update(0.04);
    state.controls.keys.delete('KeyW');
    return [camera.position.x, -camera.position.z];
  };
  window.__VARDA_READY__ = true;

  let prev = performance.now();
  function animate(now) {
    requestAnimationFrame(animate);
    const dt = Math.min(0.05, (now - prev) / 1000);
    prev = now;
    state.controls.update(dt);
    state.doors.update(dt, camera);
    state.ui.update(camera, state.doors.hoveredDoor);
    renderFrame();
  }
  requestAnimationFrame(animate);
}

init().catch((err) => {
  console.error('VARDA INIT ERROR:', err);
  setProgress(100, 'Load error: ' + err.message);
});
