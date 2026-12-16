/**
 * Tier-1 Documentary Motion Graphics Renderer for Script Beanie.
 * Renders HTML/CSS/JS archival motion clips via headless Playwright + FFmpeg:
 *   - document_highlighter (#1 Animated Newspaper & Document Callouts)
 *   - redacted_reveal      (#9 Redacted / Declassified Document Reveal)
 *   - stat_timeline        (#5 Period-Accurate Animated Timelines & Stat Counters)
 *
 * Usage:
 *   node render_motion_scene.mjs --manifest <jobs.json>
 */
import { mkdir, readFile } from 'node:fs/promises';
import { spawn } from 'node:child_process';
import { dirname, resolve } from 'node:path';
import { chromium } from './mapcast/node_modules/playwright/index.mjs';
import { resolveChromiumExecutable } from './chrome_finder.mjs';

function esc(s) {
  return String(s ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function buildDocumentHighlighterHtml(spec, w, h, dur) {
  const headline = esc(spec.headline || 'ARCHIVAL RECORD');
  const source = esc(spec.source || 'HISTORICAL GAZETTE');
  const quote = esc(spec.quote || '');
  const sub = esc(spec.subtext || '');
  const accent = spec.accent || 'rgba(217, 119, 6, 0.36)';
  const transparent = Boolean(spec.transparent);
  const bgCss = transparent
    ? 'background: transparent;'
    : 'background: radial-gradient(circle at 50% 45%, #231c16 0%, #0d0a08 100%);';
  return `<!DOCTYPE html><html><head><meta charset="utf-8"><style>
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      width: ${w}px; height: ${h}px; overflow: hidden;
      ${bgCss}
      display: flex; align-items: center; justify-content: center;
      font-family: Georgia, "Times New Roman", serif;
    }
    .desk-vignette {
      position: absolute; inset: 0;
      box-shadow: inset 0 0 140px rgba(0,0,0,0.85);
      pointer-events: none;
    }
    .paper {
      width: ${Math.round(w * 0.74)}px;
      padding: ${Math.round(h * 0.07)}px ${Math.round(w * 0.06)}px;
      background: linear-gradient(135deg, #efe2c6 0%, #e1cfa9 55%, #d6be90 100%);
      color: #241910;
      border: 2px solid #9c8259;
      box-shadow: 0 28px 65px rgba(0,0,0,0.75), inset 0 0 55px rgba(101,67,33,0.22);
      transform-origin: center center;
      transform: scale(1.0) rotate(-0.8deg);
      animation: paperZoom ${dur.toFixed(2)}s ease-in-out forwards;
      position: relative;
    }
    @keyframes paperZoom {
      0% { transform: scale(0.97) rotate(-1.2deg); }
      100% { transform: scale(1.05) rotate(-0.3deg); }
    }
    .meta {
      display: flex; justify-content: space-between; align-items: center;
      border-bottom: 2px solid #3c2b1c; padding-bottom: 10px; margin-bottom: 18px;
      font-family: "Courier New", monospace; font-size: ${Math.max(14, Math.round(h * 0.022))}px;
      letter-spacing: 2px; text-transform: uppercase; color: #523b26; font-weight: 700;
    }
    .headline {
      font-size: ${Math.max(24, Math.round(h * 0.044))}px; font-weight: 800;
      line-height: 1.18; margin-bottom: 22px; color: #1b120b;
      border-bottom: 1px solid rgba(60,43,28,0.35); padding-bottom: 14px;
    }
    .quote-wrap {
      position: relative;
      font-size: ${Math.max(22, Math.round(h * 0.038))}px;
      line-height: 1.5; font-style: italic; color: #1d140d;
      padding: 10px 14px;
    }
    .hl-mark {
      position: relative; display: inline;
      box-decoration-break: clone;
      -webkit-box-decoration-break: clone;
      background: linear-gradient(90deg, ${accent} 0%, ${accent} 100%);
      background-repeat: no-repeat;
      background-size: 0% 90%;
      background-position: 0 60%;
      animation: sweep ${Math.min(2.2, dur * 0.65).toFixed(2)}s cubic-bezier(0.22, 1, 0.36, 1) 0.45s forwards;
      padding: 2px 4px;
    }
    @keyframes sweep {
      0% { background-size: 0% 90%; }
      100% { background-size: 100% 90%; }
    }
    .sub {
      margin-top: 20px; font-family: "Courier New", monospace;
      font-size: ${Math.max(13, Math.round(h * 0.02))}px; color: #5a432d;
    }
  </style></head><body>
    <div class="paper">
      <div class="meta"><span>${source}</span><span>ARCHIVAL EXHIBIT</span></div>
      <div class="headline">${headline}</div>
      <div class="quote-wrap"><span class="hl-mark">"${quote}"</span></div>
      ${sub ? `<div class="sub">${sub}</div>` : ''}
    </div>
    ${transparent ? '' : '<div class="desk-vignette"></div>'}
  </body></html>`;
}

function buildRedactedRevealHtml(spec, w, h, dur) {
  const headline = esc(spec.headline || 'CLASSIFIED MEMORANDUM');
  const quote = esc(spec.quote || '');
  const stamp = esc(spec.stamp || 'DECLASSIFIED');
  const revealStart = Math.max(0.45, dur * 0.28).toFixed(2);
  const stampStart = Math.max(0.9, dur * 0.56).toFixed(2);
  const transparent = Boolean(spec.transparent);
  const bgCss = transparent
    ? 'background: transparent;'
    : 'background: radial-gradient(circle at 50% 45%, #1d1a18 0%, #090807 100%);';
  return `<!DOCTYPE html><html><head><meta charset="utf-8"><style>
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      width: ${w}px; height: ${h}px; overflow: hidden;
      ${bgCss}
      display: flex; align-items: center; justify-content: center;
      font-family: "Courier New", Courier, monospace;
    }
    .doc {
      width: ${Math.round(w * 0.72)}px;
      padding: ${Math.round(h * 0.07)}px ${Math.round(w * 0.06)}px;
      background: linear-gradient(145deg, #ebe0c8 0%, #d8c6a1 100%);
      color: #1f1710; border: 2px solid #8a7352;
      box-shadow: 0 30px 70px rgba(0,0,0,0.8);
      position: relative;
      animation: zoomDoc ${dur.toFixed(2)}s ease-out forwards;
    }
    @keyframes zoomDoc {
      0% { transform: scale(0.98); }
      100% { transform: scale(1.04); }
    }
    .hdr {
      font-size: ${Math.max(15, Math.round(h * 0.022))}px; font-weight: 800;
      letter-spacing: 3px; color: #5b432b; border-bottom: 2px solid #2b1f14;
      padding-bottom: 10px; margin-bottom: 18px;
    }
    .title {
      font-size: ${Math.max(22, Math.round(h * 0.038))}px; font-weight: 800;
      margin-bottom: 24px; color: #16100a;
    }
    .redacted-box {
      position: relative; display: inline-block;
      font-size: ${Math.max(20, Math.round(h * 0.034))}px; line-height: 1.55;
      padding: 12px 14px; background: rgba(185, 28, 28, 0.08);
    }
    .bar {
      position: absolute; inset: 0; background: #141210;
      transform-origin: right center;
      animation: peel 0.85s cubic-bezier(0.7, 0, 0.3, 1) ${revealStart}s forwards;
    }
    @keyframes peel {
      0% { transform: scaleX(1); }
      100% { transform: scaleX(0); }
    }
    .stamp {
      position: absolute; right: 6%; top: 12%;
      border: 5px solid #b91c1c; color: #b91c1c;
      font-size: ${Math.max(24, Math.round(h * 0.044))}px; font-weight: 900;
      letter-spacing: 4px; padding: 8px 18px; border-radius: 6px;
      opacity: 0; transform: scale(1.6) rotate(-12deg);
      animation: slam 0.25s cubic-bezier(0.2, 0.9, 0.3, 1) ${stampStart}s forwards;
    }
    @keyframes slam {
      0% { opacity: 0; transform: scale(1.7) rotate(-14deg); }
      100% { opacity: 0.88; transform: scale(1.0) rotate(-9deg); }
    }
  </style></head><body>
    <div class="doc">
      <div class="hdr">CONFIDENTIAL FILE // ARCHIVE RECORD</div>
      <div class="title">${headline}</div>
      <div class="redacted-box">
        <span>"${quote}"</span>
        <div class="bar"></div>
      </div>
      <div class="stamp">${stamp}</div>
    </div>
  </body></html>`;
}

function buildStatTimelineHtml(spec, w, h, dur) {
  const title = esc(spec.headline || 'ECONOMIC & HISTORICAL RECORD');
  const metricLabel = esc(spec.metric_label || 'KEY FIGURE');
  const startVal = Number(spec.start_value) || 0;
  const targetVal = Number(spec.target_value) || 0;
  const prefix = esc(spec.prefix || '');
  const suffix = esc(spec.suffix || '');
  const startYear = spec.start_year ? Number(spec.start_year) : null;
  const endYear = spec.end_year ? Number(spec.end_year) : null;
  const bars = Array.isArray(spec.bars) ? spec.bars.slice(0, 4) : [];

  const barsHtml = bars.map((b, idx) => {
    const pct = Math.max(8, Math.min(100, Number(b.pct) || 50));
    const clr = idx === 0 ? '#b91c1c' : '#1d4ed8';
    return `<div class="bar-row">
      <div class="bar-lbl">${esc(b.label)}</div>
      <div class="bar-track"><div class="bar-fill" style="background:${clr}; --w:${pct}%;"></div></div>
      <div class="bar-val">${esc(b.display)}</div>
    </div>`;
  }).join('');

  const timelineHtml = (startYear && endYear && endYear > startYear) ? `
    <div class="tl-wrap">
      <div class="tl-years"><span>${startYear}</span><span>${endYear}</span></div>
      <div class="tl-track"><div class="tl-fill"></div><div class="tl-dot"></div></div>
    </div>` : '';

  const transparent = Boolean(spec.transparent);
  const bodyBg = transparent
    ? 'background: transparent; align-items: flex-end; justify-content: flex-end; padding: 36px;'
    : 'background: radial-gradient(circle at 50% 40%, #211b15 0%, #0b0908 100%); align-items: center; justify-content: center;';
  const boardW = transparent ? Math.round(w * 0.42) : Math.round(w * 0.78);
  return `<!DOCTYPE html><html><head><meta charset="utf-8"><style>
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      width: ${w}px; height: ${h}px; overflow: hidden;
      ${bodyBg}
      display: flex;
      font-family: Georgia, "Times New Roman", serif;
    }
    .board {
      width: ${boardW}px;
      padding: ${Math.round(h * (transparent ? 0.035 : 0.06))}px ${Math.round(w * (transparent ? 0.03 : 0.05))}px;
      background: linear-gradient(145deg, #efe3c8 0%, #decba4 100%);
      border: 2px solid #967b54; color: #21160d;
      box-shadow: 0 28px 65px rgba(0,0,0,0.8);
    }
    .top-tag {
      font-family: "Courier New", monospace; font-size: ${Math.max(13, Math.round(h * 0.02))}px;
      letter-spacing: 2px; color: #5b432b; font-weight: 700; margin-bottom: 10px;
    }
    .title {
      font-size: ${Math.max(24, Math.round(h * 0.042))}px; font-weight: 800;
      border-bottom: 2px solid #3c2b1c; padding-bottom: 12px; margin-bottom: 24px;
    }
    .counter-box {
      display: flex; align-items: baseline; gap: 18px; margin-bottom: 22px;
    }
    .counter-num {
      font-family: "Courier New", monospace; font-size: ${Math.max(40, Math.round(h * 0.085))}px;
      font-weight: 900; color: #b91c1c;
    }
    .counter-lbl {
      font-size: ${Math.max(18, Math.round(h * 0.03))}px; color: #3d2c1e; font-weight: 700;
    }
    .bar-row { display: flex; align-items: center; gap: 14px; margin: 12px 0; }
    .bar-lbl { width: 22%; font-family: "Courier New", monospace; font-weight: 700; font-size: ${Math.max(14, Math.round(h * 0.024))}px; }
    .bar-track { flex: 1; height: ${Math.max(18, Math.round(h * 0.032))}px; background: rgba(60,43,28,0.14); border: 1px solid #7d6442; }
    .bar-fill { height: 100%; width: 0%; animation: growBar ${Math.min(1.8, dur * 0.55).toFixed(2)}s ease-out 0.3s forwards; }
    @keyframes growBar { to { width: var(--w); } }
    .bar-val { width: 18%; text-align: right; font-family: "Courier New", monospace; font-weight: 800; font-size: ${Math.max(15, Math.round(h * 0.024))}px; }
    .tl-wrap { margin-top: 26px; }
    .tl-years { display: flex; justify-content: space-between; font-family: "Courier New", monospace; font-weight: 800; font-size: ${Math.max(18, Math.round(h * 0.028))}px; margin-bottom: 8px; }
    .tl-track { position: relative; height: 8px; background: rgba(60,43,28,0.2); border-radius: 4px; }
    .tl-fill { height: 100%; width: 0%; background: #b91c1c; border-radius: 4px; animation: tlSlide ${Math.max(1.2, dur * 0.65).toFixed(2)}s ease-in-out 0.3s forwards; }
    .tl-dot { position: absolute; top: -6px; left: 0%; width: 20px; height: 20px; background: #b91c1c; border: 3px solid #efe3c8; border-radius: 50%; animation: tlDot ${Math.max(1.2, dur * 0.65).toFixed(2)}s ease-in-out 0.3s forwards; }
    @keyframes tlSlide { to { width: 100%; } }
    @keyframes tlDot { to { left: calc(100% - 20px); } }
  </style></head><body>
    <div class="board">
      <div class="top-tag">STATISTICAL & TIMELINE BRIEF</div>
      <div class="title">${title}</div>
      ${targetVal > 0 ? `<div class="counter-box"><div class="counter-num" id="cnt">${prefix}${startVal.toLocaleString('en-US')}${suffix}</div><div class="counter-lbl">${metricLabel}</div></div>` : ''}
      ${barsHtml}
      ${timelineHtml}
    </div>
    <script>
      const startVal = ${startVal};
      const target = ${targetVal};
      const animSec = ${Math.min(2.0, dur * 0.55).toFixed(3)};
      window.__seekCounter = function(sec) {
        if (target <= 0) return;
        const el = document.getElementById('cnt');
        if (!el) return;
        const t = Math.max(0, Math.min(1, sec / Math.max(0.1, animSec)));
        const eased = 1 - Math.pow(1 - t, 3);
        const val = Math.round(startVal + (target - startVal) * eased).toLocaleString('en-US');
        el.textContent = ${JSON.stringify(prefix)} + val + ${JSON.stringify(suffix)};
      };
      window.__seekCounter(0);
    </script>
  </body></html>`;
}

function encodePngPipe(outPath, fps, width, height, transparent, frameGenerator) {
  return new Promise(async (resolvePromise, reject) => {
    const vfParts = [
      `scale=${width}:${height}:force_original_aspect_ratio=decrease`,
      `pad=${width}:${height}:(ow-iw)/2:(oh-ih)/2:${transparent ? '0x00000000' : 'black'}`,
      transparent ? 'format=yuva420p' : 'format=yuv420p',
      'setsar=1',
    ];
    const args = transparent
      ? [
          '-y', '-loglevel', 'error',
          '-f', 'image2pipe',
          '-vcodec', 'png',
          '-framerate', String(fps),
          '-i', '-',
          '-vf', vfParts.join(','),
          '-c:v', 'libvpx-vp9',
          '-pix_fmt', 'yuva420p',
          '-b:v', '2M',
          resolve(outPath),
        ]
      : [
          '-y', '-loglevel', 'error',
          '-f', 'image2pipe',
          '-vcodec', 'mjpeg',
          '-framerate', String(fps),
          '-i', '-',
          '-vf', vfParts.join(','),
          '-c:v', 'libx264',
          '-crf', '19',
          '-preset', 'veryfast',
          '-pix_fmt', 'yuv420p',
          '-movflags', '+faststart',
          resolve(outPath),
        ];

    const ff = spawn('ffmpeg', args, { stdio: ['pipe', 'ignore', 'pipe'] });
    let errText = '';
    ff.stderr.on('data', (d) => { errText += d.toString(); });
    ff.stdin.on('error', (err) => {
      if (err && err.code !== 'EPIPE') reject(err);
    });
    ff.on('error', reject);
    ff.on('close', (code) => {
      if (code === 0) resolvePromise();
      else reject(new Error(`ffmpeg exited ${code}: ${errText}`));
    });

    try {
      await frameGenerator((buf) => {
        if (!ff.stdin.write(buf)) {
          return new Promise((res) => ff.stdin.once('drain', res));
        }
        return Promise.resolve();
      });
      ff.stdin.end();
    } catch (err) {
      ff.kill();
      reject(err);
    }
  });
}

async function renderJob(job, page) {
  const spec = job.spec || {};
  const w = spec.width || 1280;
  const h = spec.height || 720;
  const fps = spec.fps || 24;
  const dur = Math.max(1.5, Number(spec.duration) || 4.0);
  const transparent = Boolean(spec.transparent);
  const outPath = resolve(job.output);
  await mkdir(dirname(outPath), { recursive: true });

  let html = '';
  if (spec.kind === 'custom_html' && typeof spec.html === 'string' && spec.html.trim()) {
    html = spec.html;
  } else if (spec.kind === 'redacted_reveal') {
    html = buildRedactedRevealHtml(spec, w, h, dur);
  } else if (spec.kind === 'stat_timeline') {
    html = buildStatTimelineHtml(spec, w, h, dur);
  } else {
    html = buildDocumentHighlighterHtml(spec, w, h, dur);
  }

  await page.setViewportSize({ width: w, height: h });
  await page.setContent(html, { waitUntil: 'domcontentloaded' });
  await page.evaluate(() => {
    document.getAnimations().forEach((a) => a.pause());
  });

  const totalFrames = Math.max(1, Math.round(dur * fps));
  await encodePngPipe(outPath, fps, w, h, transparent, async (writeFrame) => {
    for (let f = 0; f < totalFrames; f++) {
      const t = f / fps;
      await page.evaluate((sec) => {
        document.getAnimations().forEach((a) => {
          a.pause();
          a.currentTime = sec * 1000;
        });
        if (typeof window.__seekCounter === 'function') {
          window.__seekCounter(sec);
        }
        if (typeof window.__seek === 'function') {
          window.__seek(sec);
        }
      }, t);
      const buf = transparent
        ? await page.screenshot({ type: 'png', omitBackground: true })
        : await page.screenshot({ type: 'jpeg', quality: 92 });
      await writeFrame(buf);
    }
  });
}

async function main() {
  const args = process.argv.slice(2);
  if (args[0] !== '--manifest' || !args[1]) {
    console.error('Usage: node render_motion_scene.mjs --manifest <jobs.json>');
    process.exit(1);
  }
  const jobs = JSON.parse(await readFile(args[1], 'utf8'));
  const maxWorkers = Math.max(1, Number(process.env.MOTION_RENDER_CONCURRENCY || 6));
  const concurrency = Math.min(maxWorkers, Math.max(1, jobs.length));
  const launchOpts = { headless: true };
  const exe = resolveChromiumExecutable(chromium);
  if (exe) launchOpts.executablePath = exe;
  const browser = await chromium.launch(launchOpts);
  try {
    let cursor = 0;
    const worker = async () => {
      const context = await browser.newContext({ viewport: { width: 1280, height: 720 } });
      const page = await context.newPage();
      await page.route(/^https?:\/\//i, (route) => route.abort());
      page.on('pageerror', (err) => {
        console.error(`[render_motion_scene] pageerror: ${err?.message || err}`);
      });
      try {
        while (cursor < jobs.length) {
          const job = jobs[cursor++];
          await renderJob(job, page);
          console.log(JSON.stringify({ scene_id: job.scene_id, status: 'ok', path: resolve(job.output) }));
        }
      } finally {
        await context.close();
      }
    };
    await Promise.all(Array.from({ length: concurrency }, () => worker()));
  } finally {
    await browser.close();
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
