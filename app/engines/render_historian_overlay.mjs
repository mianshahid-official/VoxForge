/**
 * Renders a transparent alpha (yuva420p .webm) `scholar_historian` narrator overlay
 * synced to `speech.json` word timings.
 *
 * Usage:
 *   node render_historian_overlay.mjs <speech.json> <output.webm> [duration_sec] [fps] [start_sec]
 */
import { spawn } from 'node:child_process';
import { readFile, mkdir } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { chromium } from './mapcast/node_modules/playwright/index.mjs';
import { resolveChromiumExecutable } from './chrome_finder.mjs';

const speechPath = process.argv[2];
const outWebm = resolve(process.argv[3]);
const dur = Math.max(0.5, Number(process.argv[4] || 60.0));
const fps = Math.max(12, Number(process.argv[5] || 24));
const startSec = Math.max(0.0, Number(process.argv[6] || 0.0));
const W = 320;
const H = 380;

let words = [];
if (speechPath && speechPath !== '-') {
  const speech = JSON.parse(await readFile(speechPath, 'utf8'));
  words = (speech.words || [])
    .filter((w) => Number(w.end) >= startSec && Number(w.start) <= startSec + dur + 0.5)
    .map((w) => ({
      start: Math.max(0, Number(w.start) - startSec),
      end: Math.max(0, Number(w.end) - startSec),
    }));
}

const html = `<!doctype html>
<html>
<head>
<meta charset="utf-8" />
<style>
  html, body { margin: 0; padding: 0; width: ${W}px; height: ${H}px; overflow: hidden; background: transparent !important; }
  svg { display: block; width: ${W}px; height: ${H}px; }
</style>
</head>
<body>
<svg id="host" viewBox="-120 -210 240 310" xmlns="http://www.w3.org/2000/svg">
  <g id="root">
    <g id="farArm">
      <path id="farArmPath" d="M -22 -48 L -46 -6 L -60 -18" fill="none" stroke="#16263d" stroke-width="15" stroke-linecap="round" stroke-linejoin="round"/>
      <g id="scrollGroup" transform="translate(-60, -18) rotate(-14)">
        <rect x="-11" y="-24" width="16" height="40" rx="5" fill="#efe3c6" stroke="#8b6f47" stroke-width="1.8"/>
        <ellipse cx="-3" cy="-24" rx="8" ry="3.2" fill="#d7c39a" stroke="#8b6f47" stroke-width="1.4"/>
        <rect x="-11" y="-6" width="16" height="5" fill="#9e2634"/>
      </g>
    </g>
    <path d="M -10 18 L -14 54 L -18 82" fill="none" stroke="#11151d" stroke-width="15" stroke-linecap="round"/>
    <rect x="-24" y="78" width="24" height="10" rx="5" fill="#11151d"/>
    <path d="M 10 18 L 14 54 L 18 82" fill="none" stroke="#0d1017" stroke-width="16" stroke-linecap="round"/>
    <rect x="12" y="78" width="26" height="11" rx="5.5" fill="#0d1017"/>
    <g id="torso">
      <path d="M -28 -52 Q -34 -12 -32 24 L 32 24 Q 34 -12 28 -52 Q 0 -64 -28 -52 Z" fill="#223b5c" stroke="#16263d" stroke-width="2.5"/>
      <polygon points="-9,-54 9,-54 11,22 -11,22" fill="#f0e6d2" opacity="0.96"/>
      <g fill="#c99b2e"><circle cx="0" cy="-30" r="3"/><circle cx="0" cy="-12" r="3"/><circle cx="0" cy="6" r="3"/></g>
      <path d="M -24 -54 Q 0 -42 24 -54 L 22 -42 Q 0 -30 -22 -42 Z" fill="#9e2634"/>
      <path id="scarfTail" d="M 8 -46 Q 14 -18 18 8 L 7 10 Q 5 -14 -2 -44 Z" fill="#9e2634"/>
    </g>
    <g id="nearArm">
      <path id="nearArmPath" d="M 24 -48 L 52 -24 L 68 -52" fill="none" stroke="#0d1017" stroke-width="15" stroke-linecap="round" stroke-linejoin="round"/>
      <g id="quillGroup" transform="translate(68, -52) rotate(-28)">
        <path d="M 0 2 Q 7 -20 26 -48 Q 18 -15 0 2 Z" fill="#f7f4ec" stroke="#c8bfa8" stroke-width="1.3"/>
        <line x1="-4" y1="8" x2="23" y2="-43" stroke="#6b563b" stroke-width="2" stroke-linecap="round"/>
      </g>
    </g>
    <g id="head">
      <circle cx="0" cy="-98" r="38" fill="#0d1017"/>
      <circle cx="2" cy="-96" r="32" fill="#f2d5b8" opacity="0.96"/>
      <path d="M -35 -102 Q -38 -142 2 -140 Q 40 -142 35 -102 Q 16 -124 -4 -116 Q -20 -122 -35 -102 Z" fill="#5a3b26"/>
      <g id="eyes"><circle cx="-10" cy="-96" r="3.4" fill="#18120e"/><circle cx="14" cy="-96" r="3.4" fill="#18120e"/></g>
      <g stroke="#c99b2e" stroke-width="2.6" fill="rgba(255,248,225,0.18)">
        <circle cx="-10" cy="-96" r="9.5"/><circle cx="14" cy="-96" r="9.5"/>
        <line x1="-0.5" y1="-96" x2="4.5" y2="-96"/><line x1="-19.5" y1="-96" x2="-30" y2="-99"/>
      </g>
      <g stroke="#4a2f1d" stroke-width="2.4" stroke-linecap="round">
        <line x1="-17" y1="-109" x2="-4" y2="-108"/><line x1="7" y1="-108" x2="20" y2="-109"/>
      </g>
      <ellipse id="mouthOpen" cx="2" cy="-78" rx="6.5" ry="1.5" fill="#4a1818"/>
    </g>
  </g>
</svg>
<script>
const WORDS = ${JSON.stringify(words)};
function isSpeaking(t) {
  if (!WORDS.length) return (Math.sin(t * 2.1) > -0.2);
  for (let i = 0; i < WORDS.length; i++) {
    if (t >= WORDS[i].start && t <= WORDS[i].end) return true;
  }
  return false;
}
window.__seek = function(t) {
  const breathe = Math.sin(t * 2.4) * 2.5;
  document.getElementById('root').setAttribute('transform', 'translate(0,' + breathe.toFixed(2) + ')');
  const speaking = isSpeaking(t);
  const headNod = speaking ? Math.sin(t * 7.5) * 3.0 : Math.sin(t * 1.4) * 1.2;
  document.getElementById('head').setAttribute('transform', 'rotate(' + headNod.toFixed(2) + ' 0 -64)');
  const blinkPhase = t % 3.4;
  document.getElementById('eyes').setAttribute('transform', blinkPhase > 3.24 ? 'translate(0,-96) scale(1,0.12) translate(0,96)' : '');
  const mouth = document.getElementById('mouthOpen');
  if (speaking) {
    mouth.setAttribute('rx', (5.5 + Math.abs(Math.cos(t * 11.0)) * 2.2).toFixed(2));
    mouth.setAttribute('ry', (2.8 + Math.abs(Math.sin(t * 17.0)) * 5.2).toFixed(2));
  } else {
    mouth.setAttribute('rx', '6.0');
    mouth.setAttribute('ry', '1.4');
  }
  const sway = Math.sin(t * 3.2) * 8.0;
  document.getElementById('scarfTail').setAttribute(
    'd',
    'M 8 -46 Q ' + (14 + sway * 0.5).toFixed(1) + ' -18 ' + (18 + sway).toFixed(1) + ' 8 L ' + (7 + sway * 0.85).toFixed(1) + ' 10 Q ' + (5 + sway * 0.4).toFixed(1) + ' -14 -2 -44 Z'
  );
  const armWave = Math.sin(t * (speaking ? 4.2 : 1.8)) * (speaking ? 9 : 4);
  const hx = 68 + Math.sin(t * 2.5) * 4;
  const hy = -52 + armWave;
  document.getElementById('nearArmPath').setAttribute('d', 'M 24 -48 L 52 ' + (-24 + armWave * 0.45).toFixed(1) + ' L ' + hx.toFixed(1) + ' ' + hy.toFixed(1));
  const quillRot = -28 + Math.sin(t * 2.8) * 7 + (speaking ? Math.sin(t * 6.0) * 5 : 0);
  document.getElementById('quillGroup').setAttribute('transform', 'translate(' + hx.toFixed(1) + ',' + hy.toFixed(1) + ') rotate(' + quillRot.toFixed(1) + ')');
  document.getElementById('scrollGroup').setAttribute('transform', 'translate(-60,-18) rotate(' + (-14 + Math.sin(t * 2.1) * 4).toFixed(1) + ')');
};
window.__seek(0);
</script>
</body>
</html>`;

await mkdir(dirname(outWebm), { recursive: true });
const launchOpts = { headless: true };
const exe = resolveChromiumExecutable(chromium);
if (exe) launchOpts.executablePath = exe;
const browser = await chromium.launch(launchOpts);
try {
  const page = await browser.newPage({ viewport: { width: W, height: H } });
  await page.setContent(html, { waitUntil: 'domcontentloaded' });
  const ff = spawn('ffmpeg', [
    '-y', '-loglevel', 'error', '-f', 'image2pipe', '-vcodec', 'png', '-framerate', String(fps), '-i', '-',
    '-c:v', 'libvpx-vp9', '-pix_fmt', 'yuva420p', '-b:v', '1200k', '-auto-alt-ref', '0', outWebm,
  ], { stdio: ['pipe', 'ignore', 'pipe'] });
  let errText = '';
  ff.stderr.on('data', (d) => { errText += d.toString(); });
  const donePromise = new Promise((res, rej) => {
    ff.on('error', rej);
    ff.on('close', (code) => (code === 0 ? res() : rej(new Error(`ffmpeg exit ${code}: ${errText}`))));
  });
  const totalFrames = Math.max(1, Math.ceil(dur * fps));
  for (let f = 0; f < totalFrames; f++) {
    await page.evaluate((sec) => window.__seek(sec), f / fps);
    const buf = await page.screenshot({ type: 'png', omitBackground: true });
    if (!ff.stdin.write(buf)) await new Promise((r) => ff.stdin.once('drain', r));
  }
  ff.stdin.end();
  await donePromise;
  console.log(JSON.stringify({ status: 'ok', path: outWebm, duration: dur }));
} finally {
  await browser.close();
}
