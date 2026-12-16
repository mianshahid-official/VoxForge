/**
 * Persistent Playwright Batch Renderer for Stickadox Studio Engine.
 * Serves pre-built app/engines/stickadox/dist/ over an ephemeral localhost HTTP server,
 * reuses ONE Chromium browser & page across all scenes in --manifest jobs.json,
 * steps deterministic frames via window.__hf.seek(t), and pipes JPEG frames to FFmpeg.
 *
 * Usage:
 *   node render_stickadox_scene.mjs --manifest <jobs.json>
 */
import http from 'node:http';
import { createReadStream, existsSync, statSync } from 'node:fs';
import { mkdir, readFile } from 'node:fs/promises';
import { spawn } from 'node:child_process';
import { dirname, extname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from './mapcast/node_modules/playwright/index.mjs';
import { resolveChromiumExecutable } from './chrome_finder.mjs';

const __dirname = dirname(fileURLToPath(import.meta.url));
const DIST_ROOT = join(__dirname, 'stickadox', 'dist');

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.mjs': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
};

function startDistServer() {
  return new Promise((resolvePromise, reject) => {
    const server = http.createServer((req, res) => {
      const cleanUrl = (req.url || '/').split('?')[0];
      const rel = cleanUrl === '/' ? 'render.html' : cleanUrl.replace(/^\/+/, '');
      const full = resolve(DIST_ROOT, rel);
      if (!full.startsWith(resolve(DIST_ROOT)) || !existsSync(full) || statSync(full).isDirectory()) {
        res.writeHead(404);
        res.end('Not found');
        return;
      }
      const ext = extname(full).toLowerCase();
      res.writeHead(200, { 'Content-Type': MIME[ext] || 'application/octet-stream' });
      createReadStream(full).pipe(res);
    });
    server.on('error', reject);
    server.listen(0, '127.0.0.1', () => {
      const addr = server.address();
      resolvePromise({ server, port: addr.port });
    });
  });
}

function encodeFramePipe(outPath, fps, width, height, archiveGrade, transparent, frameGenerator) {
  return new Promise(async (resolvePromise, reject) => {
    const vfParts = [
      `scale=${width}:${height}:force_original_aspect_ratio=decrease`,
      `pad=${width}:${height}:(ow-iw)/2:(oh-ih)/2:${transparent ? '0x00000000' : 'black'}`,
      transparent ? 'format=yuva420p' : 'format=yuv420p',
      'setsar=1',
    ];
    if (archiveGrade) {
      vfParts.push('vignette=PI/7');
    }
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
          '-vcodec', 'png',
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
  const archiveGrade = Boolean(spec.archive_grade);
  const outPath = resolve(job.output);
  await mkdir(dirname(outPath), { recursive: true });

  await page.setViewportSize({ width: w, height: h });

  const episode = {
    meta: {
      id: `scene_${job.scene_id}`,
      title: spec.title || `Scene ${job.scene_id}`,
      width: w,
      height: h,
      fps,
      duration: dur,
    },
    audio: { voiceoverPath: '', musicVolume: 0, sfxEvents: spec.sfxEvents || [] },
    scenes: [
      {
        id: String(job.scene_id),
        start: 0,
        end: dur,
        template: spec.template || 'BlueprintHud',
        environment: spec.environment || 'blueprint_grid',
        particleMode: spec.particleMode || 'dust',
        ...(spec.timeBadge ? { timeBadge: spec.timeBadge } : {}),
        ...(spec.calloutText ? { calloutText: spec.calloutText } : {}),
        ...(spec.characters ? { characters: spec.characters } : {}),
        ...(spec.ripplesAt ? { ripplesAt: spec.ripplesAt } : {}),
        ...(spec.shakeAt ? { shakeAt: spec.shakeAt } : {}),
        ...(spec.hudConfig ? { hudConfig: spec.hudConfig } : {}),
        ...(spec.povConfig ? { povConfig: spec.povConfig } : {}),
        ...(spec.splitConfig ? { splitConfig: spec.splitConfig } : {}),
        ...(spec.countdownValue !== undefined && spec.countdownValue !== null ? { countdownValue: spec.countdownValue } : {}),
        ...(spec.countdownTimeline ? { countdownTimeline: spec.countdownTimeline } : {}),
        ...(spec.tracks ? { tracks: spec.tracks } : {}),
        ...(spec.wordTimings ? { wordTimings: spec.wordTimings } : {}),
        ...(spec.transparent ? { transparent: Boolean(spec.transparent) } : {}),
        ...(archiveGrade ? { archiveGrade: true } : {}),
      },
    ],
  };

  await page.evaluate((ep) => {
    window.__SET_EPISODE__(ep);
  }, episode);

  const transparent = Boolean(spec.transparent);
  const totalFrames = Math.max(1, Math.round(dur * fps));
  await encodeFramePipe(outPath, fps, w, h, archiveGrade, transparent, async (writeFrame) => {
    for (let f = 0; f < totalFrames; f++) {
      const t = f / fps;
      await page.evaluate((ts) => window.__hf.seek(ts), t);
      const buf = await page.screenshot({ type: 'png', omitBackground: transparent });
      await writeFrame(buf);
    }
  });
}

async function main() {
  const args = process.argv.slice(2);
  if (args[0] !== '--manifest' || !args[1]) {
    console.error('Usage: node render_stickadox_scene.mjs --manifest <jobs.json>');
    process.exit(1);
  }
  if (!existsSync(join(DIST_ROOT, 'render.html'))) {
    throw new Error(`Stickadox dist/ not found at ${DIST_ROOT}. Run "npm run build" in app/engines/stickadox.`);
  }
  const jobs = JSON.parse(await readFile(args[1], 'utf8'));
  const srv = await startDistServer();
  const launchOpts = { headless: true };
  const exe = resolveChromiumExecutable(chromium);
  if (exe) launchOpts.executablePath = exe;
  const browser = await chromium.launch(launchOpts);
  try {
    const context = await browser.newContext({ viewport: { width: 1280, height: 720 } });
    const page = await context.newPage();
    page.on('pageerror', (err) => {
      throw new Error(`Stickadox page runtime error: ${err?.message || err}`);
    });
    await page.goto(`http://127.0.0.1:${srv.port}/render.html`, { waitUntil: 'domcontentloaded', timeout: 30000 });
    await page.evaluate(() => document.fonts ? document.fonts.ready : Promise.resolve()).catch(() => {});
    await page.waitForFunction(() => Boolean(window.__SET_EPISODE__ && window.__hf), { timeout: 15000 });

    for (const job of jobs) {
      await renderJob(job, page);
      console.log(JSON.stringify({ scene_id: job.scene_id, status: 'ok', path: resolve(job.output) }));
    }
  } finally {
    await browser.close();
    srv.server.close();
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
