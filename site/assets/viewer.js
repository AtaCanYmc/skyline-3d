// Draws the generated models with plain WebGL2 and "prints" them layer by layer.
const root = document.querySelector("[data-viewer]");
const canvas = root.querySelector("canvas");
const slider = root.querySelector("[data-layer]");
const layerText = root.querySelector("[data-layer-text]");
const assets = root.dataset.models;
const WIDTH = 160;
const LAYER_MM = 0.2;
const COLORS = {
  base: [0.8, 0.83, 0.82],
  water: [0.07, 0.38, 0.47],
  roads: [0.29, 0.34, 0.36],
  parks: [0.5, 0.64, 0.49],
  buildings: [0.97, 0.97, 0.95],
};
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;

const VERTEX = `#version 300 es
in vec3 position;
uniform mat4 camera;
uniform float unit;
out vec3 world;
void main() { world = position * unit; gl_Position = camera * vec4(world, 1.0); }`;

// The model is 2.5D, so one top-down height map is enough for shadows and ambient light.
const HEIGHT_FRAGMENT = `#version 300 es
precision highp float;
in vec3 world;
out vec4 color;
void main() {
  float h = clamp(world.z / 40.0, 0.0, 0.9999) * 255.0;
  color = vec4(floor(h) / 255.0, fract(h), 0.0, 1.0);
}`;

const FRAGMENT = `#version 300 es
precision highp float;
in vec3 world;
uniform vec3 tint;
uniform float cut;
uniform sampler2D heights;
out vec4 color;
float heightAt(vec2 p) {
  vec2 s = texture(heights, p / ${WIDTH}.0).rg;
  return min((s.r * 255.0 + s.g) / 255.0 * 40.0, cut);
}
void main() {
  if (world.z > cut + 0.001) discard;
  vec3 light = normalize(vec3(-0.18, -0.72, 0.62));
  if (!gl_FrontFacing) { color = vec4(tint * 0.9, 1.0); return; }
  vec3 n = normalize(cross(dFdx(world), dFdy(world)));
  float shade = max(dot(n, light), 0.0);
  vec3 p = world + n * 0.15;
  float lit = 1.0;
  for (int i = 1; i <= 40; i++) {
    vec3 q = p + light * float(i) * 0.45;
    if (q.x < 0.0 || q.y < 0.0 || q.x > ${WIDTH}.0 || q.y > ${WIDTH}.0) break;
    lit = min(lit, 1.0 - smoothstep(0.0, 0.25, heightAt(q.xy) - q.z));
  }
  float open = 0.0;
  for (int i = 0; i < 8; i++) {
    float a = float(i) * 0.785;
    open += clamp((heightAt(p.xy + vec2(cos(a), sin(a)) * 1.6) - p.z) / 3.0, 0.0, 1.0);
  }
  float line = abs(fract(world.z / ${LAYER_MM.toFixed(1)}) - 0.5) * 2.0;
  float visible = (1.0 - abs(n.z)) * clamp(1.0 - fwidth(world.z) * 8.0, 0.0, 1.0);
  float value = (0.5 + 0.12 * n.z) * (1.0 - 0.055 * open) + 0.52 * shade * lit;
  color = vec4(tint * value * (1.0 - 0.14 * line * visible), 1.0);
}`;

const gl = canvas.getContext("webgl2", { antialias: true, alpha: true });
const state = { yaw: -0.62, cut: 0, single: false, city: null, frame: 0 };
const cities = {};

function program(vertex, fragment) {
  const result = gl.createProgram();
  for (const [type, source] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]]) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(shader));
    gl.attachShader(result, shader);
  }
  gl.bindAttribLocation(result, 0, "position");
  gl.linkProgram(result);
  const uniforms = {};
  for (const name of ["camera", "unit", "tint", "cut", "heights"]) {
    uniforms[name] = gl.getUniformLocation(result, name);
  }
  return { handle: result, uniforms };
}

function multiply(a, b) {
  const out = new Float32Array(16);
  for (let c = 0; c < 4; c++)
    for (let r = 0; r < 4; r++)
      for (let k = 0; k < 4; k++) out[c * 4 + r] += a[k * 4 + r] * b[c * 4 + k];
  return out;
}

function cameraMatrix(aspect) {
  const pitch = 0.62;
  const fov = 2.9;
  const distance = Math.max(292, 385 / aspect);
  const [cy, sy, cp, sp] = [Math.cos(state.yaw), Math.sin(state.yaw), Math.cos(pitch), Math.sin(pitch)];
  const center = new Float32Array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, -WIDTH / 2, -WIDTH / 2, -4, 1]);
  const view = new Float32Array([
    cy, sy * sp, -sy * cp, 0,
    -sy, cy * sp, -cy * cp, 0,
    0, cp, sp, 0,
    0, 14, -distance, 1,
  ]);
  const [near, far] = [50, 900];
  const lens = new Float32Array([
    fov / aspect, 0, 0, 0, 0, fov, 0, 0,
    0, 0, (far + near) / (near - far), -1, 0, 0, (2 * far * near) / (near - far), 0,
  ]);
  return multiply(lens, multiply(view, center));
}

function drawLayers(city, shader, skip) {
  for (const layer of city.layers) {
    if (skip.includes(layer.name)) continue;
    if (shader.uniforms.tint) {
      gl.uniform3fv(shader.uniforms.tint, state.single ? COLORS.buildings : COLORS[layer.name]);
    }
    gl.bindVertexArray(layer.vao);
    gl.drawElements(gl.TRIANGLES, layer.indices, gl.UNSIGNED_INT, 0);
  }
}

// STL output carves water and roads as recesses, so their inlays are left out in that mode.
const hiddenLayers = () => (state.single ? ["water", "roads"] : []);

function drawHeights(city) {
  gl.bindFramebuffer(gl.FRAMEBUFFER, city.target);
  gl.viewport(0, 0, 2048, 2048);
  gl.clearColor(0, 0, 0, 1);
  gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
  gl.useProgram(heightProgram.handle);
  const s = 2 / WIDTH;
  gl.uniformMatrix4fv(heightProgram.uniforms.camera, false, [
    s, 0, 0, 0, 0, s, 0, 0, 0, 0, -0.02, 0, -1, -1, 0.5, 1,
  ]);
  gl.uniform1f(heightProgram.uniforms.unit, city.step);
  drawLayers(city, heightProgram, hiddenLayers());
  gl.bindFramebuffer(gl.FRAMEBUFFER, null);
}

function draw() {
  state.frame = 0;
  const city = state.city;
  if (!city) return;
  const ratio = Math.min(devicePixelRatio || 1, 2);
  const [w, h] = [Math.round(canvas.clientWidth * ratio), Math.round(canvas.clientHeight * ratio)];
  if (canvas.width !== w || canvas.height !== h) Object.assign(canvas, { width: w, height: h });
  gl.viewport(0, 0, w, h);
  gl.clearColor(0, 0, 0, 0);
  gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
  gl.useProgram(mainProgram.handle);
  gl.uniformMatrix4fv(mainProgram.uniforms.camera, false, cameraMatrix(w / h));
  gl.uniform1f(mainProgram.uniforms.unit, city.step);
  gl.uniform1f(mainProgram.uniforms.cut, state.cut);
  gl.uniform1i(mainProgram.uniforms.heights, 0);
  gl.bindTexture(gl.TEXTURE_2D, city.texture);
  drawLayers(city, mainProgram, hiddenLayers());
}

function requestDraw() {
  if (!state.frame) state.frame = requestAnimationFrame(draw);
}

function setLayer(value) {
  const total = Number(slider.max);
  const layer = Math.min(Math.max(Math.round(value), 1), total);
  slider.value = layer;
  slider.style.setProperty("--done", `${(100 * (layer - 1)) / Math.max(total - 1, 1)}%`);
  state.cut = layer * LAYER_MM;
  const text = root.dataset.layerTemplate
    .replace("{layer}", layer)
    .replace("{total}", total)
    .replace("{mm}", state.cut.toLocaleString(document.documentElement.lang, { minimumFractionDigits: 1, maximumFractionDigits: 1 }));
  layerText.textContent = text;
  slider.setAttribute("aria-valuetext", text);
  requestDraw();
}

function upload(info, buffer) {
  const city = { ...info, layers: [] };
  for (const layer of info.layers) {
    const vao = gl.createVertexArray();
    gl.bindVertexArray(vao);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Uint16Array(buffer, layer.positionOffset, layer.vertices * 3), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 3, gl.UNSIGNED_SHORT, false, 6, 0);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, new Uint32Array(buffer, layer.indexOffset, layer.indices), gl.STATIC_DRAW);
    city.layers.push({ ...layer, vao });
  }
  gl.bindVertexArray(null);
  city.texture = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, city.texture);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, 2048, 2048, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
  for (const [key, value] of [
    [gl.TEXTURE_MIN_FILTER, gl.NEAREST], [gl.TEXTURE_MAG_FILTER, gl.NEAREST],
    [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE],
  ]) gl.texParameteri(gl.TEXTURE_2D, key, value);
  city.target = gl.createFramebuffer();
  gl.bindFramebuffer(gl.FRAMEBUFFER, city.target);
  gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, city.texture, 0);
  const depth = gl.createRenderbuffer();
  gl.bindRenderbuffer(gl.RENDERBUFFER, depth);
  gl.renderbufferStorage(gl.RENDERBUFFER, gl.DEPTH_COMPONENT16, 2048, 2048);
  gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, depth);
  gl.bindFramebuffer(gl.FRAMEBUFFER, null);
  return city;
}

let printing = 0;
function stopPrinting() {
  cancelAnimationFrame(printing);
  printing = 0;
}

function print() {
  stopPrinting();
  const total = Number(slider.max);
  const start = performance.now();
  const tick = (now) => {
    const t = Math.min((now - start) / 2600, 1);
    setLayer(1 + (total - 1) * t);
    printing = t < 1 ? requestAnimationFrame(tick) : 0;
  };
  printing = requestAnimationFrame(tick);
}

let wanted = "";
async function show(name, animate) {
  wanted = name;
  if (!cities[name]) {
    const response = await fetch(`${assets}/${name}.bin`);
    if (!response.ok) throw new Error(`Model request failed: ${response.status}`);
    cities[name] = upload(index[name], await response.arrayBuffer());
  }
  if (wanted !== name) return;
  state.city = cities[name];
  drawHeights(state.city);
  slider.max = Math.ceil(state.city.height / LAYER_MM);
  slider.disabled = false;
  root.dataset.ready = "true";
  if (animate && !reducedMotion) print();
  else setLayer(Number(slider.max));
  for (const el of document.querySelectorAll("[data-city]")) el.hidden = el.dataset.city !== name;
}

let index = {};
let heightProgram;
let mainProgram;

async function start() {
  if (!gl) throw new Error("WebGL2 is not available");
  heightProgram = program(VERTEX, HEIGHT_FRAGMENT);
  mainProgram = program(VERTEX, FRAGMENT);
  gl.enable(gl.DEPTH_TEST);
  index = await (await fetch(`${assets}/index.json`)).json();
  const query = new URLSearchParams(location.search);
  await show(root.querySelector("[name=city]:checked").value, !query.has("still"));

  slider.addEventListener("input", () => { stopPrinting(); setLayer(Number(slider.value)); });
  root.addEventListener("change", (event) => {
    if (event.target.name === "city") show(event.target.value, true).catch(fail);
    if (event.target.name === "format") {
      state.single = event.target.value === "stl";
      drawHeights(state.city);
      requestDraw();
    }
  });
  let last = null;
  canvas.addEventListener("pointerdown", (event) => { last = event.clientX; canvas.setPointerCapture(event.pointerId); });
  canvas.addEventListener("pointermove", (event) => {
    if (last === null) return;
    state.yaw += (event.clientX - last) * 0.007;
    last = event.clientX;
    requestDraw();
  });
  for (const type of ["pointerup", "pointercancel"]) canvas.addEventListener(type, () => { last = null; });
  canvas.addEventListener("keydown", (event) => {
    const turn = { ArrowLeft: -0.12, ArrowRight: 0.12 }[event.key];
    if (!turn) return;
    event.preventDefault();
    state.yaw += turn;
    requestDraw();
  });
  new ResizeObserver(requestDraw).observe(canvas);
}

// The poster image stays visible when the model cannot be drawn.
function fail(error) {
  console.warn(error);
  root.dataset.ready = "false";
}

for (const button of document.querySelectorAll("[data-copy]")) {
  button.addEventListener("click", async () => {
    const original = button.textContent;
    try {
      await navigator.clipboard.writeText(document.getElementById(button.dataset.copy).textContent.trim());
      button.textContent = button.dataset.done;
    } catch {
      button.textContent = button.dataset.failed;
    }
    setTimeout(() => { button.textContent = original; }, 1800);
  });
}

start().catch(fail);
