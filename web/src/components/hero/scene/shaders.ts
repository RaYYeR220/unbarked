export const pointVertex = /* glsl */ `
uniform float uAssemble;   // 0..1.25 while the request streams in; pack order sets when each point lands
uniform float uRead;       // -1, or 0..1: a re-read wavefront in pack order
uniform float uScan;       // x of the scan plane (local space)
uniform float uScanAmp;
uniform float uGuardAmp;   // guard call sites glint as the plane passes them
uniform float uGuardKeep;  // and stay faintly marked afterwards
uniform float uBatchLo;
uniform float uBatchHi;
uniform float uBatchAmp;
uniform float uFind;
uniform float uFindAmp;
uniform float uFind2;
uniform float uFind2Amp;
uniform float uPulse;
uniform vec4 uRef;
uniform vec4 uRefAmp;
uniform float uOpacity;
uniform float uGain;
uniform float uSize;       // world-space point diameter
uniform float uScale;      // projection scale: device pixels per world unit at distance 1
uniform float uFogNear;
uniform float uFogFar;
uniform vec3 uLight;

attribute vec3 aColor;
attribute float aOrder;
attribute float aRand;
attribute float aGuard;
attribute float aFile;

varying vec3 vColor;
varying float vAlpha;

float isFile(float f) { return 1.0 - step(0.5, abs(aFile - f)); }

void main() {
  vec3 p = position;

  float land = clamp((uAssemble - aOrder) * 4.5, 0.0, 1.0);
  float e = 1.0 - pow(1.0 - land, 3.0);
  p.y += (1.0 - e) * 0.16;
  float frontier = exp(-pow((uAssemble - aOrder) * 16.0, 2.0)) * step(aOrder, uAssemble + 0.05);

  vec3 hot = vec3(0.86, 0.92, 1.0);
  vec3 ember = vec3(1.0, 0.46, 0.18);

  vec3 col = aColor;

  float rd = uRead < 0.0 ? 0.0 : exp(-pow((aOrder - uRead) * 22.0, 2.0));

  float dx = p.x - uScan;
  // outline points (aFile < 0) belong to no file: the scan only lights code
  float plane = uScanAmp * exp(-dx * dx / 0.0012) * step(-0.5, aFile);
  float site = step(0.99, aGuard);
  float passed = dx < 0.0 ? exp(dx * 4.0) : 0.0;
  float glint = uGuardAmp * aGuard * passed;
  float keep = uGuardKeep * site;

  float inBatch = step(uBatchLo - 0.5, aFile) * step(aFile, uBatchHi + 0.5);

  col += hot * (plane * 0.9 + rd * 0.28 + frontier * 0.6);
  col += hot * glint * (site > 0.5 ? 2.6 : 0.7);
  col += hot * keep * 0.9;
  col += hot * inBatch * uBatchAmp * 0.42;

  float f1 = isFile(uFind) * uFindAmp;
  float f2 = isFile(uFind2) * uFind2Amp;
  col = mix(col, ember * (1.05 + 0.45 * uPulse), f1);
  col = mix(col, mix(col, ember * 0.9, 0.55), f2);

  float r0 = isFile(uRef.x) * uRefAmp.x;
  float r1 = isFile(uRef.y) * uRefAmp.y;
  float r2 = isFile(uRef.z) * uRefAmp.z;
  float r3 = isFile(uRef.w) * uRefAmp.w;
  float ref = r0 + r1 + r2 + r3;
  col += hot * ref * 0.55;

  vec4 mv = modelViewMatrix * vec4(p, 1.0);
  gl_Position = projectionMatrix * mv;

  float grow = 1.0 + glint * (site > 0.5 ? 2.2 : 0.3) + keep * 0.8 + f1 * 1.3 + plane * 0.5 + ref * 0.25;
  float px = uSize * (0.9 + aRand * 0.2) * grow * uScale / -mv.z;
  float minPx = 1.35;
  float fade = px < minPx ? (px / minPx) * (px / minPx) : 1.0;
  gl_PointSize = max(px, minPx);

  float fog = smoothstep(uFogFar, uFogNear, -mv.z);
  float near = 1.18 - 0.42 * smoothstep(uFogNear, uFogNear + 3.2, -mv.z);
  vAlpha = uOpacity * e * fade * fog * near * (1.0 + f1 * 1.2);
  vColor = col * uGain;
}
`;

export const pointFragment = /* glsl */ `
varying vec3 vColor;
varying float vAlpha;

void main() {
  vec2 c = gl_PointCoord - 0.5;
  float r = length(c) * 2.0;
  if (r > 1.0) discard;
  float a = pow(1.0 - r, 1.6);
  gl_FragColor = vec4(vColor, a * vAlpha);
}
`;

/** A single soft sprite: the ember glow around the finding. */
export const haloVertex = /* glsl */ `
uniform float uSize;
uniform float uScale;
void main() {
  vec4 mv = modelViewMatrix * vec4(position, 1.0);
  gl_Position = projectionMatrix * mv;
  gl_PointSize = uSize * uScale / -mv.z;
}
`;

export const haloFragment = /* glsl */ `
uniform vec3 uColor;
uniform float uAmp;
void main() {
  vec2 c = gl_PointCoord - 0.5;
  float r = length(c) * 2.0;
  if (r > 1.0) discard;
  float a = exp(-r * r * 9.0) * 0.9 + exp(-r * r * 60.0) * 0.6;
  gl_FragColor = vec4(uColor, a * uAmp);
}
`;
