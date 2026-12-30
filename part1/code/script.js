// XSX Studio Part 1 v2 — cinematic neo-noir detective story.
// Canvas 1080x1920, 63s timeline (DURATION below is the single source).
// Deterministic drawFrame(t): the same code powers the live preview and
// the rendered TikTok video frame-for-frame (see render.mjs).
// 5s text-free opening in the story world, then narration. Voice beats at 5 / 13.5 / 23.2 / 27 / 32.3 / 42.2 / 51.8.
// Browser globals are guarded so Node can require() this file directly:
// it exports { drawFrame, DURATION, scrollAt, setContext, BEAT_START, W, H }.
const W = 1080, H = 1920;
const DURATION = 63;
const BEAT_START = [5, 13.5, 23.2, 27, 32.3, 42.2, 51.8];
// Parallax scroll: 24px/s normally, 74px/s during the chase beat
// (42.2s-51.8s). scrollAt is the analytic integral of that speed, so the
// scroll position is continuous at every beat boundary. The old formula
// t*(beat===5?74:24)+(beat===6?260:0) jumped +2110px at 42.2s and
// -2330px at 51.8s; do not bring it back (tests/test_part1_scroll.py).
const SCROLL_SLOW = 24, SCROLL_FAST = 74;
const SCROLL_FAST_START = BEAT_START[5], SCROLL_FAST_END = BEAT_START[6];
function scrollAt(t) {
  if (t <= SCROLL_FAST_START) return SCROLL_SLOW * t;
  const atFastStart = SCROLL_SLOW * SCROLL_FAST_START;               // 1012.8
  if (t <= SCROLL_FAST_END)
    return atFastStart + SCROLL_FAST * (t - SCROLL_FAST_START);
  const atFastEnd = atFastStart +
    SCROLL_FAST * (SCROLL_FAST_END - SCROLL_FAST_START);             // 1723.2
  return atFastEnd + SCROLL_SLOW * (t - SCROLL_FAST_END);            // 1992 at 63
}
// Drawing context: the page canvas in a browser, or whatever context the
// offline renderer hands to drawFrame(t, context) / setContext(context).
let ctx = null;
function setContext(context) { ctx = context; }
const IS_BROWSER = typeof document !== "undefined" &&
  typeof window !== "undefined";
if (IS_BROWSER) {
  const cv = document.getElementById("scene");
  if (cv) ctx = cv.getContext("2d");
}
const CAPS = [
  ["ဒီမြို့မှာ လူသားတွေ မရှိတော့ဘူး။", "ငါတစ်ယောက်ပဲ ကျန်တယ်။",
   "မိုးက ညတိုင်းရွာတယ်။ ခြေရာတစ်ခု မရှိဘူး။"],
  ["စက်ရုပ်တွေက လူသားအမှတ်တရတွေကို", "တစ်ခုချင်း ဖျက်နေကြတယ်။",
   "တစ်ခါတလေ ငါ့နာမည်ကိုတောင် မေ့သွားတယ်။"],
  ["ဒီည ဒရုန်းတစ်စီးက ငါ့ဆီ", "စာတစ်စောင် လာချသွားတယ်။"],
  ["စာထဲမှာ စကားတစ်ခွန်းပဲ ပါတယ်။", "မင်းအတိတ်ကို မယုံနဲ့။"],
  ["စာကို ဖွင့်လိုက်တာနဲ့", "မြို့တစ်မြို့လုံး မီးပျက်သွားတယ်။",
   "အမှောင်ထဲမှာ မျက်လုံးတွေ ပွင့်လာကြတယ်။"],
  ["သူတို့က ငါ့နာမည်ကို ခေါ်ပြီး", "လိုက်ဖမ်းလာကြတယ်။",
   "ငါ စာကို ရင်ဘတ်ထဲ ထည့်ပြီး ပြေးဝင်သွားတယ်။"],
  ["စာပို့တဲ့သူက ငါ့ကို ကယ်ချင်တာလား။", "ထောင်ချောက်ထဲ ခေါ်ချင်တာလား။"]
];
const clamp = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x));
const lerp = (a, b, t) => a + (b - a) * t;
const ease = t => { t = clamp(t); return t * t * (3 - 2 * t); };
function seeded(s) { let v = s % 2147483647; if (v <= 0) v += 2147483646;
  return () => { v = v * 16807 % 2147483647; return (v - 1) / 2147483646; }; }
function rr(x, y, w, h, r) { ctx.beginPath(); ctx.roundRect(x, y, w, h, r); }
function poly(pts, color) { ctx.fillStyle = color; ctx.beginPath();
  ctx.moveTo(pts[0][0], pts[0][1]); pts.slice(1).forEach(p => ctx.lineTo(p[0], p[1]));
  ctx.closePath(); ctx.fill(); }
function limb(pts, w, color) { ctx.strokeStyle = color; ctx.lineWidth = w;
  ctx.lineCap = "round"; ctx.lineJoin = "round"; ctx.beginPath();
  ctx.moveTo(pts[0][0], pts[0][1]); pts.slice(1).forEach(p => ctx.lineTo(p[0], p[1])); ctx.stroke(); }
function glowDot(x, y, r, color, a) { const g = ctx.createRadialGradient(x, y, 0, x, y, r);
  g.addColorStop(0, color); g.addColorStop(1, "rgba(0,0,0,0)");
  ctx.save(); ctx.globalAlpha = a; ctx.fillStyle = g;
  ctx.beginPath(); ctx.arc(x, y, r, 0, 7); ctx.fill(); ctx.restore(); }

// ---------- sky ----------
function sky(t, black) {
  const g = ctx.createLinearGradient(0, 0, 0, H);
  if (black) { g.addColorStop(0, "#01040a"); g.addColorStop(.6, "#020912"); g.addColorStop(1, "#03141c"); }
  else { g.addColorStop(0, "#04101f"); g.addColorStop(.38, "#08263a");
    g.addColorStop(.72, "#0d3d4a"); g.addColorStop(1, "#0a2e38"); }
  ctx.fillStyle = g; ctx.fillRect(-90, -90, W + 180, H + 180);
  // stars
  const r = seeded(77);
  for (let i = 0; i < 130; i++) { const x = r() * W, y = r() * 900, s = r();
    ctx.fillStyle = `rgba(220,240,255,${black ? .12 : .25 + .5 * Math.abs(Math.sin(t * .7 + i)) * s})`;
    ctx.fillRect(x, y, s > .85 ? 3 : 2, s > .85 ? 3 : 2); }
  // moon + halo + drifting cloud bands
  glowDot(815, 295, 330, "rgba(244,231,195,.55)", black ? .25 : .8);
  const mg = ctx.createRadialGradient(780, 260, 20, 815, 295, 112);
  mg.addColorStop(0, "#fff8e1"); mg.addColorStop(.8, "#f4e7c3"); mg.addColorStop(1, "#d9c491");
  ctx.fillStyle = mg; ctx.beginPath(); ctx.arc(815, 295, 104, 0, 7); ctx.fill();
  ctx.fillStyle = "rgba(190,170,130,.35)";
  for (const [x, y, rad] of [[775, 260, 16], [845, 330, 22], [800, 350, 11], [862, 252, 9]]) {
    ctx.beginPath(); ctx.arc(x, y, rad, 0, 7); ctx.fill(); }
  for (let i = 0; i < 5; i++) { const y = 150 + i * 128, x = ((t * (7 + i * 3) + i * 430) % 1700) - 420;
    const cg = ctx.createLinearGradient(x, y, x + 620, y);
    cg.addColorStop(0, "rgba(10,30,48,0)"); cg.addColorStop(.5, "rgba(12,36,54,.55)");
    cg.addColorStop(1, "rgba(10,30,48,0)");
    ctx.fillStyle = cg; ctx.beginPath(); ctx.ellipse(x + 310, y, 330, 34 + i * 5, 0, 0, 7); ctx.fill(); }
}
// ---------- city layers ----------
function cityLayer(seed, base, minH, maxH, color, winColor, scroll, t, opts = {}) {
  const r = seeded(seed); let x = -160 - (scroll % 220);
  while (x < W + 200) {
    const w = 96 + r() * 128, h = minH + r() * (maxH - minH), y = base - h;
    const bg = ctx.createLinearGradient(x, y, x + w, y);
    bg.addColorStop(0, color); bg.addColorStop(.55, opts.light || color); bg.addColorStop(1, color);
    ctx.fillStyle = bg; ctx.fillRect(x, y, w, h);
    // Art Deco stepped crown + spire + antenna beacon
    ctx.fillRect(x + w * .12, y - h * .055, w * .76, h * .055);
    ctx.fillRect(x + w * .28, y - h * .105, w * .44, h * .055);
    if (r() > .42) { poly([[x + w * .5, y - h * .24], [x + w * .38, y - h * .1], [x + w * .62, y - h * .1]], color); }
    if (r() > .6) { ctx.strokeStyle = color; ctx.lineWidth = 4;
      ctx.beginPath(); ctx.moveTo(x + w * .5, y - h * .12); ctx.lineTo(x + w * .5, y - h * .3); ctx.stroke();
      if (Math.sin(t * 2.4 + x) > .55) glowDot(x + w * .5, y - h * .3, 26, "rgba(239,68,68,.9)", .8); }
    // lit windows, some twinkling
    const cols = Math.max(2, Math.floor(w / 36)), rows = Math.max(4, Math.floor(h / 60));
    for (let c = 0; c < cols; c++) for (let q = 0; q < rows; q++) {
      const v = r(); if (v > .46) continue;
      const tw = .55 + .45 * Math.sin(t * 1.3 + x * .1 + c * 7 + q * 13);
      ctx.fillStyle = winColor; ctx.globalAlpha = (.28 + r() * .6) * tw;
      ctx.fillRect(x + 15 + c * ((w - 28) / cols), y + 26 + q * ((h - 48) / rows), 9, 18);
    }
    ctx.globalAlpha = 1; x += w + 5 + r() * 24;
  }
}
function searchlights(t) {
  for (let i = 0; i < 3; i++) {
    const ox = 150 + i * 390, ang = -Math.PI / 2 + Math.sin(t * .38 + i * 2.2) * .45;
    const g = ctx.createLinearGradient(ox, 1720, ox + Math.cos(ang) * 1400, 1720 + Math.sin(ang) * 1400);
    g.addColorStop(0, "rgba(190,242,255,.13)"); g.addColorStop(1, "rgba(190,242,255,0)");
    ctx.fillStyle = g; ctx.beginPath(); ctx.moveTo(ox, 1720);
    ctx.lineTo(ox + Math.cos(ang - .04) * 1450, 1720 + Math.sin(ang - .04) * 1450);
    ctx.lineTo(ox + Math.cos(ang + .04) * 1450, 1720 + Math.sin(ang + .04) * 1450); ctx.fill();
    glowDot(ox, 1720, 60, "rgba(190,242,255,.8)", .5);
  }
}
function flyingCars(t) {
  for (let i = 0; i < 8; i++) {
    const dir = i % 2 ? -1 : 1, speed = 70 + (i % 3) * 42;
    let x = ((t * speed + i * 360) % 1600) - 260; if (dir < 0) x = W - x;
    const y = 350 + (i % 4) * 148 + Math.sin(t * 1.8 + i * 2) * 7;
    // light trail
    const tg = ctx.createLinearGradient(x - dir * 190, y, x, y);
    tg.addColorStop(0, "rgba(103,232,249,0)"); tg.addColorStop(1, "rgba(103,232,249,.4)");
    ctx.fillStyle = tg; ctx.fillRect(Math.min(x, x - dir * 190), y - 2, 190, 4);
    const bg = ctx.createLinearGradient(x - 52, y - 14, x + 52, y + 14);
    bg.addColorStop(0, "#0b2c40"); bg.addColorStop(.5, "#1b5a78"); bg.addColorStop(1, "#082233");
    ctx.fillStyle = bg; ctx.beginPath(); ctx.ellipse(x, y, 54, 14, 0, 0, 7); ctx.fill();
    ctx.fillStyle = "rgba(165,243,252,.9)";
    ctx.beginPath(); ctx.ellipse(x + dir * 6, y - 9, 27, 12, 0, Math.PI, 7); ctx.fill();
    glowDot(x + dir * 54, y, 34, dir > 0 ? "rgba(254,240,138,.95)" : "rgba(239,68,68,.95)", .8);
  }
}
function train(t) {
  const y = 1064;
  ctx.fillStyle = "#081c2a"; ctx.fillRect(-90, y + 34, W + 180, 9);
  ctx.fillStyle = "rgba(103,232,249,.25)"; ctx.fillRect(-90, y + 34, W + 180, 2);
  for (let x = -((t * 46) % 150); x < W + 90; x += 150) ctx.fillRect(x, y + 43, 10, 92);
  const tx = ((t * 215) % 2300) - 800;
  for (let i = 0; i < 5; i++) {
    const cx = tx + i * 132;
    const cg = ctx.createLinearGradient(cx, y - 30, cx, y + 34);
    cg.addColorStop(0, "#1d5a78"); cg.addColorStop(.5, "#123f57"); cg.addColorStop(1, "#0a283c");
    ctx.fillStyle = cg; rr(cx, y - 30, 122, 64, 18); ctx.fill();
    ctx.strokeStyle = "rgba(165,243,252,.5)"; ctx.lineWidth = 2; ctx.stroke();
    for (let j = 0; j < 4; j++) {
      ctx.fillStyle = (i * 4 + j) % 5 === 3 ? "rgba(254,240,138,.35)" : "#fef08a";
      rr(cx + 13 + j * 28, y - 16, 18, 24, 4); ctx.fill(); }
    glowDot(cx + 61, y + 2, 70, "rgba(254,240,138,.35)", .35);
  }
  glowDot(tx + 668, y + 2, 90, "rgba(254,240,138,.95)", .85);
}
function neon(x, y, text, color, t, size = 46) {
  ctx.save(); ctx.font = `700 ${size}px Arial`; ctx.textAlign = "center";
  const flick = Math.sin(t * 23 + x * 3) > -.94 && Math.sin(t * 3.1 + x) > -.96 ? 1 : .22;
  // backing plate + tube border
  ctx.fillStyle = "rgba(3,10,18,.72)"; rr(x - 42, y - 56, 84, text.length * (size + 9) + 30, 16); ctx.fill();
  ctx.strokeStyle = color; ctx.globalAlpha = .55 * flick; ctx.lineWidth = 3;
  rr(x - 42, y - 56, 84, text.length * (size + 9) + 30, 16); ctx.stroke();
  [...text].forEach((ch, i) => {
    ctx.shadowColor = color; ctx.shadowBlur = 26 * flick;
    ctx.fillStyle = color; ctx.globalAlpha = flick;
    ctx.fillText(ch, x, y + i * (size + 9));
    ctx.shadowBlur = 0; ctx.fillStyle = "rgba(255,255,255,.85)";
    ctx.font = `700 ${size - 14}px Arial`; ctx.fillText(ch, x, y + i * (size + 9));
    ctx.font = `700 ${size}px Arial`;
  });
  ctx.restore();
}

// ---------- wet street + reflections ----------
function street(t, black, scroll) {
  const g = ctx.createLinearGradient(0, 1580, 0, H);
  g.addColorStop(0, black ? "#020a12" : "#0a2c3c"); g.addColorStop(.25, "#061a28"); g.addColorStop(1, "#02070e");
  poly([[-90, H + 90], [-90, 1660], [360, 1618], [680, 1640], [W + 90, 1624], [W + 90, H + 90]], "#04101c");
  ctx.fillStyle = g; ctx.fillRect(-90, 1610, W + 180, H - 1520);
  // neon reflection streaks shimmering on wet stone
  const streaks = [[150, "#ec4899"], [930, "#22d3ee"], [880, "#fbbf24"], [120, "#a78bfa"], [540, "#67e8f9"]];
  if (!black) for (const [x, c] of streaks) for (let i = 0; i < 26; i++) {
    const y = 1646 + i * 11, wob = Math.sin(t * 3.2 + i * 1.7 + x) * (4 + i * .8);
    const wdt = 26 + i * 2.6 + Math.sin(t * 5 + i) * 8;
    ctx.fillStyle = c; ctx.globalAlpha = .20 * (1 - i / 30);
    ctx.fillRect(x - wdt / 2 + wob - (scroll % 40) * .2, y, wdt, 4);
  }
  ctx.globalAlpha = 1;
  // puddle ellipses + rain ripples
  const r = seeded(31);
  for (let i = 0; i < 22; i++) { const x = r() * W, y = 1660 + r() * 230, rad = 26 + r() * 90;
    ctx.strokeStyle = "rgba(165,243,252,.16)"; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.ellipse(x, y, rad, rad * .16, 0, 0, 7); ctx.stroke(); }
  for (let i = 0; i < 46; i++) { const ph = (t * .9 + i * .37) % 1;
    const x = (i * 173) % W, y = 1650 + ((i * 97) % 240);
    ctx.strokeStyle = `rgba(186,230,253,${.34 * (1 - ph)})`; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.ellipse(x, y, 6 + ph * 30, (6 + ph * 30) * .22, 0, 0, 7); ctx.stroke(); }
  // curb line glow
  ctx.fillStyle = "rgba(103,232,249,.28)"; ctx.fillRect(-90, 1636, W + 180, 3);
}
// ---------- detective (human-like, cinematic) ----------
function detective(cx, gy, s, t, pose, face = 1) {
  ctx.save(); ctx.translate(cx, gy); ctx.scale(face * s, s);
  const P = (x, y) => [x, -y];
  const walk = pose === "walk" || pose === "run";
  const sp = pose === "run" ? 2.5 : 1.45, ph = t * sp * Math.PI;
  const bob = walk ? Math.abs(Math.sin(ph)) * (pose === "run" ? 11 : 6) : Math.sin(t * 1.5) * 3;
  const lean = pose === "run" ? 20 : pose === "walk" ? 8 : 2;
  const hip = 302 + bob, sh = 502 + bob, head = 588 + bob;
  // soft contact shadow + wet reflection smear
  ctx.fillStyle = "rgba(0,0,0,.5)"; ctx.beginPath(); ctx.ellipse(0, 6, 120, 16, 0, 0, 7); ctx.fill();
  const rg = ctx.createLinearGradient(0, 0, 0, 150);
  rg.addColorStop(0, "rgba(20,50,74,.4)"); rg.addColorStop(1, "rgba(20,50,74,0)");
  ctx.fillStyle = rg; ctx.beginPath(); ctx.ellipse(6, 66, 74, 72, 0, 0, 7); ctx.fill();
  // legs with weighted stride
  for (const [off, col] of [[0, "#0a1424"], [Math.PI, "#050b16"]]) {
    let foot, knee;
    if (walk) { const sw = Math.sin(ph + off) * (pose === "run" ? 92 : 60);
      const lift = Math.max(0, Math.cos(ph + off)) * (pose === "run" ? 74 : 36);
      foot = [sw, lift]; knee = [sw * .45 + 36, 152 + lift * .45]; }
    else { const side = off === 0 ? 1 : -1; foot = [36 * side, 0]; knee = [26 * side + 10, 154]; }
    limb([P(6, hip), P(...knee)], 47, col);
    limb([P(...knee), P(foot[0], foot[1] + 16)], 37, col);
    poly([P(foot[0] - 17, foot[1] + 19), P(foot[0] + 32, foot[1] + 15),
          P(foot[0] + 48, foot[1] + 2), P(foot[0] - 15, foot[1])], "#02060c");
  }
  // coat back panel flowing
  const w1 = Math.sin(t * 4.2) * 13, w2 = Math.sin(t * 4.2 + 1.4) * 18;
  const coatG = ctx.createLinearGradient(-120, -sh, 90, -210);
  coatG.addColorStop(0, "#060e1a"); coatG.addColorStop(.6, "#12283e"); coatG.addColorStop(1, "#1b3a56");
  poly([P(-54, sh - 4), P(-100 - w1, 362 + bob), P(-134 - w2, 192 + bob),
        P(-60, 212 + bob), P(-28, 332 + bob)], "#050c16");
  poly([P(-60, sh), P(60 + lean, sh + 5), P(50 + lean, 394 + bob), P(78, 234 + bob),
        P(18, 220 + bob), P(-10, 358 + bob), P(-54, 230 + bob), P(-72, 394 + bob)], coatG);
  // coat folds + rim light
  limb([P(-30, 470 + bob), P(-44, 300 + bob)], 5, "rgba(0,0,0,.45)");
  limb([P(6, 452 + bob), P(2, 286 + bob)], 5, "rgba(0,0,0,.4)");
  limb([P(60 + lean, sh), P(50 + lean, 394 + bob), P(78, 234 + bob)], 5, "rgba(103,232,249,.85)");
  limb([P(-60, sh), P(-72, 394 + bob), P(-54, 230 + bob)], 4, "rgba(249,168,212,.4)");
  // shirt + tie (hidden when letter pressed to chest)
  if (pose !== "chest") {
    poly([P(18 + lean, sh - 2), P(48 + lean, sh), P(31 + lean, 400 + bob)], "#e8edf5");
    poly([P(25 + lean, sh - 4), P(41 + lean, sh - 2), P(32 + lean, 452 + bob)], "#8c1d2c");
  }
  limb([P(-54, 384 + bob), P(54 + lean, 388 + bob)], 16, "#02060c"); // belt
  ctx.fillStyle = "#c9a24d"; ctx.fillRect(-8, -(394 + bob), 20, 14);
  // far arm
  let a = pose === "reach" ? [[-36, sh - 16], [-60, 414 + bob], [-42, 318 + bob]]
    : pose === "letter" ? [[-36, sh - 16], [4, 406 + bob], [56, 384 + bob]]
    : pose === "chest" ? [[-36, sh - 16], [-6, 420 + bob], [30, 452 + bob]]
    : walk ? [[-40, sh - 14], [-46 + Math.sin(ph + Math.PI) * 22, 404 + bob], [-32 + Math.sin(ph + Math.PI) * 44, 318 + bob]]
    : [[-40, sh - 14], [-64, 406 + bob], [-36, 320 + bob]];
  limb(a.map(p => P(...p)), 37, "#0a1626");
  ctx.fillStyle = "#b08060"; ctx.beginPath(); ctx.ellipse(a[2][0], -a[2][1], 15, 17, 0, 0, 7); ctx.fill();
  // neck + profile head with jaw, nose, lips, ear, eye, brow
  poly([P(2 + lean, sh + 2), P(36 + lean, sh + 6), P(34 + lean, 550 + bob), P(6 + lean, 548 + bob)], "#96684c");
  const hx = 17 + lean + (pose === "idle" ? Math.sin(t * .6) * 4 : 0);
  const skin = ctx.createLinearGradient(hx - 40, 0, hx + 55, 0);
  skin.addColorStop(0, "#8a5f45"); skin.addColorStop(.55, "#c08d68"); skin.addColorStop(1, "#d9a87c");
  poly([[hx - 35, head + 53], [hx + 9, head + 67], [hx + 35, head + 49], [hx + 39, head + 29],
        [hx + 54, head + 9], [hx + 41, head - 2], [hx + 46, head - 12], [hx + 37, head - 25],
        [hx + 41, head - 39], [hx + 25, head - 57], [hx - 7, head - 63], [hx - 31, head - 45],
        [hx - 39, head - 6]].map(p => P(...p)), skin);
  poly([[hx - 35, head + 53], [hx - 2, head + 63], [hx - 7, head - 61], [hx - 31, head - 45],
        [hx - 39, head - 6]].map(p => P(...p)), "rgba(92,62,46,.7)");
  limb([[hx + 39, head + 29], [hx + 54, head + 9], [hx + 41, head - 2], [hx + 46, head - 12],
        [hx + 37, head - 25], [hx + 25, head - 57]].map(p => P(...p)), 5, "rgba(251,191,36,.9)");
  ctx.fillStyle = "#a06e50"; ctx.beginPath(); ctx.ellipse(hx - 7, -(head + 5), 9, 14, 0, 0, 7); ctx.fill();
  ctx.fillStyle = "#0a0a0e"; ctx.beginPath(); ctx.ellipse(hx + 26, -(head + 23), 5, 5, 0, 0, 7); ctx.fill();
  limb([P(hx + 14, head + 37), P(hx + 37, head + 34)], 6, "#18100c");
  poly([P(hx - 37, head + 55), P(hx + 31, head + 59), P(hx + 25, head + 39), P(hx - 29, head + 35)], "#1c1410");
  // fedora with band + brim sheen
  const hatG = ctx.createLinearGradient(hx - 40, 0, hx + 40, 0);
  hatG.addColorStop(0, "#040910"); hatG.addColorStop(.6, "#122338"); hatG.addColorStop(1, "#060c14");
  poly([P(hx - 39, head + 53), P(hx - 31, head + 106), P(hx - 2, head + 93),
        P(hx + 23, head + 106), P(hx + 39, head + 53)], hatG);
  poly([P(hx - 39, head + 68), P(hx + 39, head + 68), P(hx + 39, head + 51), P(hx - 39, head + 51)], "#8c1d2c");
  ctx.fillStyle = "#040910"; ctx.beginPath(); ctx.ellipse(hx, -(head + 51), 86, 13, 0, 0, 7); ctx.fill();
  ctx.strokeStyle = "rgba(165,243,252,.55)"; ctx.lineWidth = 3;
  ctx.beginPath(); ctx.ellipse(hx, -(head + 51), 86, 13, 0, -.4, 1.1); ctx.stroke();
  // red scarf: wrap + long flowing ribbon
  ctx.fillStyle = "#b91c1c"; ctx.beginPath(); ctx.ellipse(13 + lean, -(sh + 13), 49, 22, 0, 0, 7); ctx.fill();
  ctx.fillStyle = "#dc2626"; ctx.beginPath(); ctx.ellipse(20 + lean, -(sh + 18), 34, 13, 0, 0, 7); ctx.fill();
  let prev = [-32 + lean, sh + 9];
  const flow = pose === "run" ? 1.5 : 1;
  for (let i = 1; i < 8; i++) {
    const p = [-32 + lean - i * 31 * flow, sh + 9 + Math.sin(t * 5.4 - i * .9) * 17 - i * 4];
    limb([P(...prev), P(...p)], 31 - i * 3, i % 2 ? "#991b1b" : "#dc2626"); prev = p;
  }
  // near arm + cuff + hand with fingers
  a = pose === "reach" ? [[48 + lean, sh - 12], [108, 454 + bob], [154, 542 + bob]]
    : pose === "letter" ? [[48 + lean, sh - 12], [94, 404 + bob], [114, 392 + bob]]
    : pose === "chest" ? [[48 + lean, sh - 12], [84, 420 + bob], [40, 456 + bob]]
    : walk ? [[48 + lean, sh - 12], [60 + Math.sin(ph) * 26, 402 + bob], [46 + Math.sin(ph) * 52, 314 + bob]]
    : [[48 + lean, sh - 12], [78, 404 + bob], [54, 318 + bob]];
  limb([P(...a[0]), P(...a[1])], 45, "#0d1a2a");
  limb([P(...a[1]), P(...a[2])], 35, "#12243a");
  const cuff = [a[1][0] + (a[2][0] - a[1][0]) * .84, a[1][1] + (a[2][1] - a[1][1]) * .84];
  limb([P(...cuff), P(...a[2])], 31, "#d7dee9");
  ctx.fillStyle = "#c6926c"; ctx.beginPath(); ctx.ellipse(a[2][0], -a[2][1], 16, 18, 0, 0, 7); ctx.fill();
  for (let i = 0; i < 3; i++)
    limb([P(a[2][0] + 8, a[2][1] - 8 + i * 8), P(a[2][0] + 25, a[2][1] - 12 + i * 9)], 6, "#c6926c");
  // letter pressed to chest
  if (pose === "chest") {
    ctx.save(); ctx.translate(16 + lean, -(448 + bob)); ctx.rotate(-.12);
    ctx.fillStyle = "#f4e7c3"; rr(-52, -36, 104, 72, 6); ctx.fill();
    ctx.strokeStyle = "#b48c5a"; ctx.lineWidth = 4; ctx.stroke();
    limb([[-52, -36], [0, 10], [52, -36]], 4, "#b48c5a"); ctx.restore();
  }
  ctx.restore();
}
// ---------- robots ----------
function robot(cx, gy, s, t, phase, police, eyesOnly = 0) {
  ctx.save(); ctx.translate(cx, gy); ctx.scale(s, s);
  const P = (x, y) => [x, -y];
  const ph = t * 2.3 * Math.PI + phase, bob = Math.abs(Math.sin(ph)) * 8;
  ctx.fillStyle = "rgba(0,0,0,.5)"; ctx.beginPath(); ctx.ellipse(0, 6, 104, 15, 0, 0, 7); ctx.fill();
  for (const off of [0, Math.PI]) {
    const sw = Math.sin(ph + off) * 66, lift = Math.max(0, Math.cos(ph + off)) * 48;
    limb([P(20, 272 + bob), P(sw * .5, 142 + lift * .4)], 43, "#1e293b");
    limb([P(sw * .5, 142 + lift * .4), P(sw, lift + 14)], 35, "#334155");
    poly([P(sw - 19, lift + 17), P(sw + 40, lift + 13), P(sw + 49, lift), P(sw - 17, lift)], "#0f172a");
  }
  const bodyG = ctx.createLinearGradient(-80, 0, 80, 0);
  bodyG.addColorStop(0, "#1c2a3a"); bodyG.addColorStop(.5, "#3d546e"); bodyG.addColorStop(1, "#16222f");
  poly([P(-80, 472 + bob), P(80, 472 + bob), P(59, 270 + bob), P(-59, 270 + bob)], bodyG);
  ctx.strokeStyle = "rgba(148,197,255,.35)"; ctx.lineWidth = 3;
  ctx.beginPath(); ctx.moveTo(-80, -(472 + bob)); ctx.lineTo(80, -(472 + bob)); ctx.stroke();
  glowDot(0, -(408 + bob), 58, police ? "rgba(239,68,68,.8)" : "rgba(34,211,238,.8)", .8);
  ctx.fillStyle = police ? "#ef4444" : "#22d3ee";
  ctx.beginPath(); ctx.ellipse(0, -(408 + bob), 23, 23, 0, 0, 7); ctx.fill();
  ctx.fillStyle = "rgba(255,255,255,.85)";
  ctx.beginPath(); ctx.ellipse(-6, -(416 + bob), 7, 7, 0, 0, 7); ctx.fill();
  for (const [side, off] of [[1, 0], [-1, Math.PI]]) {
    const sw = Math.sin(ph + off) * 54;
    limb([P(74 * side, 454 + bob), P(98 * side + sw * .4, 352 + bob)], 39, "#2c3e52");
    limb([P(98 * side + sw * .4, 352 + bob), P(84 * side + sw, 260 + bob)], 31, "#475569");
    ctx.fillStyle = "#64748b"; ctx.beginPath(); ctx.ellipse(84 * side + sw, -(260 + bob), 17, 17, 0, 0, 7); ctx.fill();
  }
  const headG = ctx.createRadialGradient(-18, -(580 + bob), 8, 0, -(556 + bob), 62);
  headG.addColorStop(0, "#93a9bf"); headG.addColorStop(1, "#3c5068");
  ctx.fillStyle = headG; ctx.beginPath(); ctx.ellipse(0, -(556 + bob), 59, 59, 0, 0, 7); ctx.fill();
  ctx.fillStyle = "#02060c"; rr(-47, -(568 + bob), 94, 41, 19); ctx.fill();
  const eyeA = clamp(eyesOnly, 0, 1);
  glowDot(0, -(548 + bob), 52, police ? "rgba(239,68,68,.95)" : "rgba(34,211,238,.95)", .55 + .45 * eyeA);
  ctx.fillStyle = police ? "#ff5a5a" : "#67e8f9";
  ctx.beginPath(); ctx.ellipse(0, -(548 + bob), 8 + 7 * eyeA, 8 + 7 * eyeA, 0, 0, 7); ctx.fill();
  if (police) {
    poly([P(-64, 594 + bob), P(64, 594 + bob), P(45, 631 + bob), P(-45, 631 + bob)], "#0f172a");
    const f = Math.floor(t * 5) % 2 === 0;
    glowDot(-22, -(640 + bob), 62, "rgba(239,68,68,.9)", f ? .9 : .25);
    glowDot(22, -(640 + bob), 62, "rgba(59,130,246,.9)", f ? .25 : .9);
    ctx.fillStyle = f ? "#ef4444" : "#7f1d1d"; ctx.fillRect(-45, -(649 + bob), 45, 18);
    ctx.fillStyle = f ? "#1e3a8a" : "#3b82f6"; ctx.fillRect(0, -(649 + bob), 45, 18);
  }
  ctx.restore();
}

// ---------- foreground pillars + swinging lanterns ----------
function foreground(t, scroll, black) {
  const off = scroll * 1.35;
  for (let i = -1; i < 3; i++) {
    const x = i * 1180 - 54 - (off % 1180);
    const pg = ctx.createLinearGradient(x, 0, x + 92, 0);
    pg.addColorStop(0, "#01050b"); pg.addColorStop(.5, "#0a1c2c"); pg.addColorStop(1, "#01050b");
    ctx.fillStyle = pg; ctx.fillRect(x, -90, 68, H + 180);
    ctx.fillStyle = "rgba(103,232,249,.18)"; ctx.fillRect(x + 65, -90, 3, H + 180);
    ctx.fillStyle = "#0d2438"; ctx.fillRect(x - 12, 210, 92, 24); ctx.fillRect(x - 12, 1450, 92, 24);
    // lantern on a swinging arm
    const sway = Math.sin(t * 1.35 + i * 1.9) * .16;
    const ax = x + 68, ay = 300, lx = ax + Math.sin(sway) * 190 + 104, ly = ay + Math.cos(sway) * 190;
    ctx.strokeStyle = "#0d2438"; ctx.lineWidth = 9;
    ctx.beginPath(); ctx.moveTo(ax, ay - 60); ctx.quadraticCurveTo(ax + 130, ay - 84, lx, ly - 66); ctx.stroke();
    ctx.lineWidth = 4; ctx.beginPath(); ctx.moveTo(lx, ly - 66); ctx.lineTo(lx, ly - 34); ctx.stroke();
    if (!black) glowDot(lx, ly, 150, "rgba(251,191,36,.75)", .75);
    const lg = ctx.createRadialGradient(lx - 8, ly - 10, 4, lx, ly, 42);
    lg.addColorStop(0, black ? "#3a3a34" : "#fff3c4"); lg.addColorStop(1, black ? "#14161a" : "#d97706");
    ctx.fillStyle = lg; ctx.beginPath(); ctx.ellipse(lx, ly, 34, 42, sway * .6, 0, 7); ctx.fill();
    ctx.strokeStyle = "rgba(20,12,4,.65)"; ctx.lineWidth = 3;
    for (const k of [-20, 0, 20]) { ctx.beginPath();
      ctx.ellipse(lx + k * .7, ly, 12, 42, sway * .6, 0, 7); ctx.stroke(); }
    ctx.fillStyle = "#0d2438"; ctx.fillRect(lx - 20, ly - 52, 40, 12); ctx.fillRect(lx - 20, ly + 40, 40, 12);
    // wet reflection of lantern
    if (!black) for (let q = 0; q < 12; q++) {
      ctx.fillStyle = "#fbbf24"; ctx.globalAlpha = .13 * (1 - q / 12);
      const wdt = 30 + q * 7 + Math.sin(t * 4 + q * 2 + i) * 9;
      ctx.fillRect(lx - wdt / 2, 1660 + q * 17, wdt, 5);
    }
    ctx.globalAlpha = 1;
  }
}
// ---------- rain + lightning ----------
function rain(t, heavy = 1) {
  for (const [n, sp, len, alpha, wd] of [[150, 780, 30, .30, 2], [90, 1150, 46, .42, 3]]) {
    ctx.strokeStyle = `rgba(186,230,253,${alpha * heavy})`; ctx.lineWidth = wd;
    ctx.beginPath();
    for (let i = 0; i < n; i++) {
      const x = (i * 97 + t * sp * .34) % (W + 160) - 80;
      const y = (i * 61 + t * sp) % (H + 160) - 80;
      ctx.moveTo(x, y); ctx.lineTo(x - len * .3, y + len);
    }
    ctx.stroke();
  }
}
function lightning(t) {
  const cyc = t % 9.7;
  if (cyc > .16) return 0;
  const a = 1 - cyc / .16;
  ctx.fillStyle = `rgba(220,240,255,${.34 * a})`; ctx.fillRect(-90, -90, W + 180, H + 180);
  const r = seeded(Math.floor(t / 9.7) * 31 + 7);
  let x = 240 + r() * 620, y = -20;
  ctx.strokeStyle = `rgba(240,249,255,${.95 * a})`; ctx.lineWidth = 6;
  ctx.shadowColor = "#a5f3fc"; ctx.shadowBlur = 28;
  ctx.beginPath(); ctx.moveTo(x, y);
  while (y < 760) { x += (r() - .5) * 130; y += 70 + r() * 80; ctx.lineTo(x, y); }
  ctx.stroke(); ctx.shadowBlur = 0;
  return a;
}
// ---------- story props ----------
function memoryHologram(t, cx, cy) {
  // a face made of dissolving pixels: memories being erased one by one
  glowDot(cx, cy, 300, "rgba(103,232,249,.5)", .55);
  ctx.strokeStyle = "rgba(103,232,249,.55)"; ctx.lineWidth = 4;
  ctx.beginPath(); ctx.ellipse(cx, cy - 60, 112, 112, 0, 0, 7); ctx.stroke();
  ctx.beginPath(); ctx.ellipse(cx, cy + 190, 170, 120, 0, Math.PI, 7); ctx.stroke();
  for (let i = 0; i < 170; i++) {
    const r = seeded(i * 17 + 3);
    const ang = r() * Math.PI * 2, rad = Math.sqrt(r());
    const x = cx + Math.cos(ang) * rad * 150, y = cy + Math.sin(ang) * rad * 230;
    const drift = (t * 26 + i * 11) % 150;
    const a = .75 * (1 - drift / 150);
    ctx.fillStyle = `rgba(125,230,252,${a})`;
    const s = 5 + r() * 7;
    ctx.fillRect(x + drift * .8, y - drift * .45, s, s);
  }
  // scan lines
  ctx.fillStyle = "rgba(103,232,249,.10)";
  for (let y = cy - 240; y < cy + 260; y += 26) ctx.fillRect(cx - 190, y + (t * 30 % 26), 380, 3);
}
function drone(t, x, y, s = 1) {
  ctx.save(); ctx.translate(x, y); ctx.scale(s, s);
  glowDot(0, 30, 150, "rgba(103,232,249,.5)", .5);
  ctx.strokeStyle = "rgba(165,243,252,.85)"; ctx.lineWidth = 5;
  for (const sx of [-98, 98]) {
    const blur = Math.abs(Math.sin(t * 40 + sx)) * 14;
    ctx.beginPath(); ctx.ellipse(sx, -34, 62 + blur, 8, 0, 0, 7); ctx.stroke();
    limb([[0, 0], [sx, -28]], 10, "#5b7186");
    ctx.fillStyle = "#334155"; ctx.beginPath(); ctx.ellipse(sx, -26, 17, 13, 0, 0, 7); ctx.fill();
  }
  const bg = ctx.createLinearGradient(-100, -40, 100, 46);
  bg.addColorStop(0, "#2c4258"); bg.addColorStop(.5, "#16283c"); bg.addColorStop(1, "#0a1826");
  ctx.fillStyle = bg; rr(-102, -40, 204, 86, 30); ctx.fill();
  ctx.strokeStyle = "#67e8f9"; ctx.lineWidth = 3; ctx.stroke();
  glowDot(0, 8, 56, "rgba(239,68,68,.95)", Math.floor(t * 2.4) % 2 === 0 ? .95 : .3);
  ctx.fillStyle = "#ef4444"; ctx.beginPath(); ctx.arc(0, 8, 16, 0, 7); ctx.fill();
  ctx.fillStyle = "rgba(255,255,255,.9)"; ctx.beginPath(); ctx.arc(-5, 2, 5, 0, 7); ctx.fill();
  // search beam down
  const bgm = ctx.createLinearGradient(0, 40, 0, 430);
  bgm.addColorStop(0, "rgba(190,242,255,.20)"); bgm.addColorStop(1, "rgba(190,242,255,0)");
  ctx.fillStyle = bgm; poly([[-26, 42], [26, 42], [150, 430], [-150, 430]], bgm);
  ctx.restore();
}
function envelope(x, y, w, rot = 0) {
  ctx.save(); ctx.translate(x, y); ctx.rotate(rot);
  const h = w * .62;
  ctx.fillStyle = "rgba(0,0,0,.4)"; rr(-w / 2 + 8, -h / 2 + 12, w, h, 10); ctx.fill();
  const g = ctx.createLinearGradient(-w / 2, -h / 2, w / 2, h / 2);
  g.addColorStop(0, "#f8eed2"); g.addColorStop(1, "#e3cd9e");
  ctx.fillStyle = g; rr(-w / 2, -h / 2, w, h, 10); ctx.fill();
  ctx.strokeStyle = "#b48c5a"; ctx.lineWidth = 4; ctx.stroke();
  limb([[-w / 2, -h / 2], [0, h * .14], [w / 2, -h / 2]], 4, "#b48c5a");
  ctx.fillStyle = "#8c1d2c"; ctx.beginPath(); ctx.arc(0, h * .12, w * .075, 0, 7); ctx.fill();
  ctx.restore();
}
function letterCloseup(t) {
  const k = ease(clamp((t - BEAT_START[3]) / 2.2));
  const w = lerp(500, 648, k), x = 588, y = lerp(900, 855, k);
  glowDot(x, y, 520, "rgba(244,231,195,.4)", .6);
  ctx.save(); ctx.translate(x, y); ctx.rotate(-.015);
  const g = ctx.createLinearGradient(-w / 2, -260, w / 2, 260);
  g.addColorStop(0, "#faf0d6"); g.addColorStop(1, "#e7d3a6");
  ctx.fillStyle = g; rr(-w / 2, -262, w, 524, 24); ctx.fill();
  ctx.strokeStyle = "#b48c5a"; ctx.lineWidth = 5; ctx.stroke();
  limb([[-w / 2, -262], [0, -40], [w / 2, -262]], 5, "#b48c5a");
  ctx.textAlign = "center";
  ctx.fillStyle = "#3c1e14"; ctx.font = "700 58px 'Noto Sans Myanmar',sans-serif";
  ctx.fillText("မင်းအတိတ်ကို", 0, 92);
  ctx.fillStyle = "#991b1b"; ctx.font = "700 76px 'Noto Sans Myanmar',sans-serif";
  ctx.fillText("မယုံနဲ့။", 0, 190);
  // tracker dot blinking on the seal: why the police found him
  const blink = Math.floor(t * 2.2) % 2 === 0;
  glowDot(w / 2 - 52, 212, 52, "rgba(239,68,68,.95)", blink ? .95 : .25);
  ctx.fillStyle = "#ef4444"; ctx.beginPath(); ctx.arc(w / 2 - 52, 212, 15, 0, 7); ctx.fill();
  ctx.restore();
}
// ---------- captions + titles ----------
function caption(i, alpha) {
  if (alpha <= 0) return;
  const lines = CAPS[i];
  ctx.save(); ctx.globalAlpha = alpha;
  ctx.font = "700 42px 'Noto Sans Myanmar',sans-serif";
  const bw = Math.min(940, Math.max(...lines.map(l => ctx.measureText(l).width)) + 72);
  const bh = lines.length * 64 + 44, x = (W - bw) / 2, y = 226;
  ctx.fillStyle = "rgba(2,8,16,.84)"; rr(x, y, bw, bh, 28); ctx.fill();
  ctx.strokeStyle = "rgba(103,232,249,.45)"; ctx.lineWidth = 2; ctx.stroke();
  ctx.fillStyle = "#ffffff"; ctx.textAlign = "center";
  lines.forEach((l, j) => ctx.fillText(l, W / 2, y + 58 + j * 64));
  ctx.restore();
}
function vignetteGrain(t) {
  const g = ctx.createRadialGradient(W / 2, H * .46, H * .28, W / 2, H * .52, H * .78);
  g.addColorStop(0, "rgba(0,0,0,0)"); g.addColorStop(1, "rgba(0,0,0,.52)");
  ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
  const r = seeded(Math.floor(t * 24) * 13 + 5);
  ctx.fillStyle = "rgba(255,255,255,.05)";
  for (let i = 0; i < 260; i++) ctx.fillRect(r() * W, r() * H, 2, 2);
}

// ---------- main timeline ----------
function drawFrame(t, context) {
  if (context) ctx = context;
  if (!ctx) throw new Error("drawFrame: no drawing context " +
    "(no #scene canvas in page, and none passed to drawFrame/setContext)");
  t = ((t % DURATION) + DURATION) % DURATION;
  let beat = -1;
  for (let i = 0; i < BEAT_START.length; i++) if (t >= BEAT_START[i]) beat = i;
  const local = beat >= 0 ? t - BEAT_START[beat] : t;
  const blackout = t >= 35.8 && t < 38.0;               // city dies before eyes open
  const eyesPhase = t >= 38.0 && t < BEAT_START[5];      // eyes open one by one
  const black = blackout || eyesPhase;
  // slow cinematic camera: gentle push-in per beat + drift
  const camK = beat < 0 ? ease(t / 5) : ease(clamp(local / 7));
  const scale = 1.015 + camK * .045 + (beat === 5 ? ease(clamp(local / 6)) * .03 : 0);
  const panX = Math.sin(t * .11) * 16 - camK * 12, panY = -camK * 18;
  ctx.save();
  ctx.translate(W / 2 + panX, H / 2 + panY); ctx.scale(scale, scale); ctx.translate(-W / 2, -H / 2);
  sky(t, black);
  const scroll = scrollAt(t);
  cityLayer(1939, 1570, 540, 1120, "#0e3348", "#fde68a", scroll * .30, t, { light: "#15506e" });
  if (!black) searchlights(t);
  cityLayer(1946, 1650, 380, 860, "#082334", "#fef3c7", scroll * .55, t, { light: "#0e3a52" });
  if (!black) { flyingCars(t); train(t); }
  if (!black) {
    neon(150, 452, "HOTEL", "#ec4899", t);
    neon(932, 540, "BAR", "#22d3ee", t);
    neon(888, 918, "JAZZ", "#fbbf24", t);
    neon(122, 918, "NOIR", "#a78bfa", t);
  }
  cityLayer(2026, 1770, 250, 580, "#03111d", "#a5f3fc", scroll * .95, t, { light: "#07263c" });
  street(t, black, scroll);
  const gy = 1752;
  // ---- story beats ----
  if (beat <= 0) {
    // lone detective walks a city with no footprints but his own
    detective(492, gy, 1.24, t, "walk");
  } else if (beat === 1) {
    memoryHologram(t, 706, 812);
    robot(178, gy, .9, t, 0, false); robot(902, gy, .9, t, 2.1, false);
    detective(492, gy, 1.2, t, "idle");
    // his name glitching on a wall sign: sometimes he forgets it
    if (Math.sin(t * 7.3) > -.2) {
      ctx.save(); ctx.globalAlpha = .5 + .5 * Math.abs(Math.sin(t * 3.1));
      ctx.fillStyle = "#a5f3fc"; ctx.font = "700 40px Arial"; ctx.textAlign = "center";
      ctx.shadowColor = "#22d3ee"; ctx.shadowBlur = 18;
      ctx.fillText("D E T E C T I V E", 540, 1330); ctx.restore();
    }
  } else if (beat === 2) {
    const k = ease(clamp(local / 3.4));
    const dx = lerp(920, 618, k), dy = lerp(300, 742, k) + Math.sin(t * 3.4) * 9;
    detective(404, gy, 1.22, t, local > 2.4 ? "reach" : "idle");
    drone(t, dx, dy, 1.05);
    if (local > 2.6) {
      const lk = ease(clamp((local - 2.6) / 1.0));
      envelope(lerp(dx, 578, lk), lerp(dy + 66, 1066, lk), 158, Math.sin(t * 4) * .16 * (1 - lk));
    }
  } else if (beat === 3) {
    detective(300, gy, 1.08, t, "letter");
    letterCloseup(t);
  } else if (beat === 4) {
    if (blackout) {
      detective(500, gy, 1.22, t, "idle");
      ctx.fillStyle = `rgba(0,0,6,${.55 * ease(clamp((t - 35.8) / 1.6))})`;
      ctx.fillRect(-90, -90, W + 180, H + 180);
    } else {
      // robot police eyes open one by one in the darkness
      detective(430, gy, 1.2, t, "idle");
      const spots = [[150, .8], [872, .86], [688, .66], [268, .6]];
      spots.forEach(([x, s], i) => {
        const open = clamp((t - 38.0 - i * 1.0) / .9);
        if (open > 0) robot(x, gy, s, t, i * 1.7, true, open);
      });
      ctx.fillStyle = "rgba(0,0,6,.38)"; ctx.fillRect(-90, -90, W + 180, H + 180);
    }
  } else if (beat === 5) {
    // they call his name; letter to his chest; run into the rain
    detective(664, gy, 1.26, t, "run");
    // chest letter overlay while running
    envelope(664 + 26, gy - 566, 96, -.1);
    robot(318, gy, 1.0, t, 0, true, 1); robot(128, gy, .9, t, 1.7, true, 1);
    speedLines(t);
  } else {
    // cliffhanger: look back at the city, rain, question hangs
    detective(462, gy, 1.22, t, "idle", -1);
    envelope(462 - 26, gy - 560, 92, .1);
    robot(896, gy, .84, t, 2.2, true, 1);
    // tasteful code-world foreshadowing on the wall
    const fk = Math.sin(t * 9.1) > .55 ? .8 : .14;
    ctx.save(); ctx.globalAlpha = fk;
    ctx.fillStyle = "#7dd3fc"; ctx.font = "700 34px 'Courier New',monospace"; ctx.textAlign = "left";
    ctx.shadowColor = "#38bdf8"; ctx.shadowBlur = 14;
    ctx.fillText("delete(girl);", 648, 1318); ctx.restore();
  }
  foreground(t, scroll, black);
  rain(t, beat === 5 || beat === 6 ? 1.25 : 1);
  if (!black) lightning(t);
  ctx.restore();
  // ---- titles / captions (screen space) ----
  if (beat >= 0 && t < 59.5) {
    const next = beat + 1 < BEAT_START.length ? BEAT_START[beat + 1] : 59.5;
    const a = ease(clamp(local / .7)) * (1 - ease(clamp((t - (next - .8)) / .8)));
    caption(beat, a);
  }
  if (t > 59.5) {
    const a = ease(clamp((t - 59.5) / 1.2));
    ctx.fillStyle = `rgba(2,6,12,${.94 * a})`; ctx.fillRect(0, 0, W, H);
    ctx.textAlign = "center";
    ctx.fillStyle = `rgba(244,231,195,${a})`; ctx.font = "700 76px Arial";
    ctx.shadowColor = "rgba(103,232,249,.8)"; ctx.shadowBlur = 26 * a;
    ctx.fillText("XSX STUDIO", W / 2, 930); ctx.shadowBlur = 0;
    ctx.fillStyle = `rgba(103,232,249,${a})`; ctx.font = "36px Arial";
    ctx.fillText("Experiment. Study. Execute.", W / 2, 1002);
    ctx.fillStyle = `rgba(249,168,212,${a})`; ctx.font = "32px Arial";
    ctx.fillText("@xsxstudioxsx", W / 2, 1072);
  }
  vignetteGrain(t);
}
function speedLines(t) {
  ctx.save(); ctx.strokeStyle = "rgba(186,230,253,.35)"; ctx.lineWidth = 4;
  ctx.beginPath();
  for (let i = 0; i < 26; i++) {
    const y = 620 + ((i * 89) % 980), x = W - ((t * 1500 + i * 211) % (W + 420)) + 210;
    ctx.moveTo(x, y); ctx.lineTo(x + 130 + (i % 4) * 46, y);
  }
  ctx.stroke(); ctx.restore();
}
// Live preview loop (browser only); the offline renderer instead calls
// drawFrame(t, context) directly per frame. Set window.__XSX_RENDER__
// before loading to suppress the loop for browser-based frame capture.
if (IS_BROWSER) {
  window.drawFrame = drawFrame;
  window.scrollAt = scrollAt;
  window.XSX_DURATION = DURATION;
  window.XSX_DUR = DURATION; // legacy alias
  if (ctx && !window.__XSX_RENDER__) {
    const t0 = performance.now();
    (function loop(now) { drawFrame((now - t0) / 1000); requestAnimationFrame(loop); })(t0);
  }
}
if (typeof module !== "undefined" && module.exports) {
  module.exports = { drawFrame, DURATION, scrollAt, setContext,
                     BEAT_START, W, H };
}
