/**
 * Generic map animation renderer for Script Beanie.
 * Supports single-scene and batch (--manifest) modes, reusing one Playwright
 * browser + ephemeral HTTP server across all jobs in a batch.
 *
 * Usage:
 *   node render_map_scene.mjs <spec.json> <output.mp4>
 *   node render_map_scene.mjs --manifest <jobs.json>
 */
import http from 'node:http';
import { createReadStream, existsSync, statSync } from 'node:fs';
import { mkdir, readFile, rm } from 'node:fs/promises';
import { spawn } from 'node:child_process';
import { dirname, extname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { tmpdir } from 'node:os';
import { chromium } from './mapcast/node_modules/playwright/index.mjs';
import { render as renderMapcast } from './mapcast/src/render.js';
import { loadCountries, findCountry } from './mapcast/src/geo.js';

const __dirname = dirname(fileURLToPath(import.meta.url));
const GEOMAP_ROOT = join(__dirname, 'geomap');

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.mjs': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.otf': 'font/otf',
  '.ttf': 'font/ttf',
  '.woff2': 'font/woff2',
  '.glb': 'model/gltf-binary',
  '.gltf': 'model/gltf+json',
};

function startGeomapServer() {
  return new Promise((resolvePromise, reject) => {
    const server = http.createServer((req, res) => {
      const cleanUrl = (req.url || '/').split('?')[0];
      const rel = cleanUrl === '/' ? 'index.html' : cleanUrl.replace(/^\/+/, '');
      const full = resolve(GEOMAP_ROOT, rel);
      if (!full.startsWith(resolve(GEOMAP_ROOT)) || !existsSync(full) || statSync(full).isDirectory()) {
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

function runFFmpeg(args) {
  return new Promise((resolvePromise, reject) => {
    const proc = spawn('ffmpeg', ['-loglevel', 'error', '-y', ...args], { stdio: 'inherit' });
    proc.on('error', reject);
    proc.on('close', (code) => {
      if (code !== 0) reject(new Error(`ffmpeg failed (exit ${code}): ${args.join(' ')}`));
      else resolvePromise();
    });
  });
}

async function renderWithMapcast(spec, rawOut) {
  const w = spec.width || 1280;
  const h = spec.height || 720;
  const validMoves = new Set(['push-in', 'zoom-in', 'fly', 'globe', 'orbit', 'static']);
  let cam = spec.camera || 'push-in';
  if (typeof cam === 'string' && !validMoves.has(cam)) cam = 'push-in';
  if (cam && typeof cam === 'object' && cam.move && !validMoves.has(cam.move)) cam = { ...cam, move: 'push-in' };

  const scene = {
    width: w,
    height: h,
    fps: spec.fps || 24,
    duration: Math.min(120, Math.max(1.5, Number(spec.duration) || 5.0)),
    basemap: spec.basemap || 'paper',
    camera: cam,
    effects: spec.effects || { grade: 'muted', vignette: 0.45, borders: true },
    ...(spec.highlights ? { highlights: spec.highlights } : {}),
    ...(spec.data ? { data: spec.data } : {}),
  };
  if (Array.isArray(scene.highlights) && scene.highlights.length > 0) {
    const countries = await loadCountries();
    const valid = [];
    for (const hl of scene.highlights) {
      if (!hl || (!hl.country && !hl.region)) continue;
      if (hl.region && !hl.country) {
        valid.push(hl);
        continue;
      }
      try {
        findCountry(countries, hl.country);
        valid.push(hl);
      } catch {
        console.warn(`[render_map_scene] Skipping unknown mapcast country: "${hl.country}"`);
      }
    }
    if (valid.length > 0) {
      scene.highlights = valid;
    } else if (!scene.data) {
      scene.highlights = [{ country: 'United Kingdom', style: 'outline', opacity: 0.0, border: false, label: false }];
    } else {
      delete scene.highlights;
    }
  } else if (!scene.data && (!Array.isArray(scene.highlights) || scene.highlights.length === 0)) {
    scene.highlights = [{ country: 'United Kingdom', style: 'outline', opacity: 0.0, border: false, label: false }];
  }
  await renderMapcast(scene, rawOut);
}

async function renderWithGeomap(spec, rawOut, sharedBrowser, sharedPort) {
  const context = await sharedBrowser.newContext({ viewport: { width: 1440, height: 900 }, acceptDownloads: true });
  try {
    const page = await context.newPage();
    await page.route('https://fonts.googleapis.com/**', (route) => route.abort());
    await page.route('https://fonts.gstatic.com/**', (route) => route.abort());

    await page.goto(`http://127.0.0.1:${sharedPort}/`, { waitUntil: 'domcontentloaded', timeout: 60000 });
    await page.waitForSelector('#lg-user', { timeout: 15000 });
    await page.fill('#lg-user', spec.authUser || 'shahid');
    await page.fill('#lg-pass', spec.authPass || 'localtest123');
    await page.click('#lg-go');
    await page.waitForSelector('[data-autovideo]', { timeout: 15000 });

    const projectId = await page.evaluate(async (scSpec) => {
      const { newScene } = await import('./js/scene.js');
      const { newLayer } = await import('./js/layers.js');
      const { newProject, saveProject } = await import('./js/store.js');

      const dur = Math.max(1.5, Number(scSpec.duration) || 5.0);
      const w = scSpec.width || 1280;
      const h = scSpec.height || 720;
      const p = newProject(scSpec.title || 'Map Scene');
      p.aspect = scSpec.aspect || (h > w ? '9:16' : w === h ? '1:1' : '16:9');
      p.resolution = h;
      p.fps = scSpec.fps || 24;
      p.brand = { header: false, lower: false };

      const s = newScene(scSpec.title || 'Map Scene');
      s.duration = dur;
      s.theme = scSpec.theme || 'oldatlas';

      const cam = scSpec.camera || {};
      const centerA = cam.centerA || [10.0, 50.0];
      const centerB = cam.centerB || [centerA[0] + 0.5, centerA[1] + 0.2];
      const zoomA = cam.zoomA ?? 5.5;
      const zoomB = cam.zoomB ?? zoomA + 0.5;
      const pitch = cam.pitch ?? 30;
      const bearing = cam.bearing ?? 0;

      s.camera = {
        mode: 'keyframes',
        keys: [
          { t: 0, center: centerA, zoomRef: zoomA, pitch, bearing, ease: 'easeInOut' },
          { t: dur, center: centerB, zoomRef: zoomB, pitch, bearing: bearing + 5, ease: 'easeInOut' },
        ],
      };

      for (const lSpec of scSpec.layers || []) {
        const ly = newLayer(lSpec.kind, lSpec.geom || null, { start: lSpec.start ?? 0.3, name: lSpec.name || lSpec.kind });
        if (lSpec.anim) ly.anim = lSpec.anim;
        ly.duration = lSpec.duration ?? Math.max(1.0, dur * 0.7);
        if (lSpec.hold !== undefined) ly.hold = lSpec.hold;
        if (lSpec.style) ly.style = { ...ly.style, ...lSpec.style };
        s.layers.push(ly);
      }

      if (scSpec.banner) {
        const nb = newLayer('newsbox', null, { start: 0.25, name: 'Banner' });
        nb.duration = 0.9;
        nb.hold = Math.max(0.8, dur - 1.3);
        nb.style = {
          ...nb.style,
          look: 'banner',
          tab: scSpec.banner.tab || '',
          title: scSpec.banner.title || '',
          sub: scSpec.banner.sub || '',
          color: '#3b2416',
          color2: '#5c3a24',
          textColor: '#ffffff',
        };
        s.layers.push(nb);
      }

      if (scSpec.oldFilm !== false) {
        const fx = newLayer('effect', null, { start: 0, name: 'Old Film' });
        fx.duration = dur;
        fx.style = { ...fx.style, look: 'oldfilm', amount: 0.72, instant: true };
        s.layers.push(fx);
      }

      p.scenes = [s];
      await saveProject(p);
      return p.id;
    }, spec);

    await page.evaluate((id) => { location.hash = `#/p/${id}`; }, projectId);
    await page.waitForSelector('#editor:not([hidden])', { timeout: 30000 });
    await page.waitForTimeout(1500);
    await page.click('[data-step="export"]');
    await page.waitForSelector('#render-preset', { timeout: 10000 });
    await page.selectOption('#render-preset', 'draft');
    await page.click('#next-step');
    await page.waitForSelector('#render-modal[open]', { timeout: 15000 });

    const exportDeadline = Date.now() + 240_000;
    while (true) {
      if (Date.now() > exportDeadline) {
        throw new Error('Geomap export timed out after 240s');
      }
      await page.waitForTimeout(3000);
      const ready = await page.evaluate(() => {
        const dl = document.querySelector('#render-download');
        return dl && !dl.hidden && !!dl.getAttribute('href');
      });
      if (ready) break;
    }

    const downloadPromise = page.waitForEvent('download', { timeout: 60000 });
    await page.click('#render-download');
    const download = await downloadPromise;
    await download.saveAs(rawOut);
  } finally {
    await context.close();
  }
}

async function processJob(spec, outPath, sharedBrowser, sharedPort) {
  const targetW = spec.width || 1280;
  const targetH = spec.height || 720;
  const fps = spec.fps || 24;
  const dur = Math.max(1.5, Number(spec.duration) || 5.0);

  await mkdir(dirname(resolve(outPath)), { recursive: true });
  const rawOut = join(tmpdir(), `sb-map-${process.pid}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}.mp4`);

  if (spec.engine === 'geomap') {
    try {
      await renderWithGeomap(spec, rawOut, sharedBrowser, sharedPort);
    } catch (err) {
      console.warn(`[render_map_scene] Geomap render failed (${err?.message || err}); falling back to mapcast.`);
      await renderWithMapcast(spec, rawOut);
    }
  } else {
    await renderWithMapcast(spec, rawOut);
  }

  const colorGrade = spec.oldFilm === false
    ? 'eq=saturation=1.06:contrast=1.05,vignette=PI/6'
    : 'eq=saturation=0.84:contrast=1.04,colorbalance=rs=0.04:gs=0.01:bs=-0.04,vignette=PI/6';
  await runFFmpeg([
    '-i', rawOut,
    '-vf', `scale=${targetW}:${targetH}:force_original_aspect_ratio=decrease,pad=${targetW}:${targetH}:(ow-iw)/2:(oh-ih)/2:black,format=yuv420p,setsar=1,fps=${fps},tpad=stop_mode=clone:stop_duration=${dur.toFixed(3)},trim=duration=${dur.toFixed(3)},setpts=PTS-STARTPTS,${colorGrade}`,
    '-c:v', 'libx264',
    '-crf', '20',
    '-preset', 'medium',
    '-pix_fmt', 'yuv420p',
    '-colorspace', 'bt709',
    '-color_primaries', 'bt709',
    '-color_trc', 'bt709',
    '-color_range', 'tv',
    '-movflags', '+faststart',
    resolve(outPath),
  ]);

  await rm(rawOut, { force: true });
}

async function main() {
  const args = process.argv.slice(2);
  let jobs = [];
  if (args[0] === '--manifest' && args[1]) {
    jobs = JSON.parse(await readFile(args[1], 'utf8'));
  } else if (args[0] && args[1]) {
    const spec = JSON.parse(await readFile(args[0], 'utf8'));
    jobs = [{ scene_id: spec.scene_id || '001', spec, output: args[1] }];
  } else {
    console.error('Usage: node render_map_scene.mjs <spec.json> <output.mp4> | --manifest <jobs.json>');
    process.exit(1);
  }

  const needsGeomap = jobs.some((j) => j.spec?.engine === 'geomap');
  let srv = null;
  let browser = null;

  try {
    if (needsGeomap) {
      srv = await startGeomapServer();
      const launchOpts = {
        headless: true,
        args: ['--use-gl=angle', '--use-angle=d3d11', '--enable-webgl', '--ignore-gpu-blocklist'],
      };
      if (process.env.PLAYWRIGHT_CHROME_PATH) launchOpts.executablePath = process.env.PLAYWRIGHT_CHROME_PATH;
      browser = await chromium.launch(launchOpts);
    }

    const concurrency = Math.max(1, Math.min(jobs.length, Number(process.env.MAP_RENDER_CONCURRENCY || 3)));
    let nextIdx = 0;
    const worker = async () => {
      while (true) {
        const idx = nextIdx++;
        if (idx >= jobs.length) return;
        const job = jobs[idx];
        await processJob(job.spec, job.output, browser, srv?.port);
        console.log(JSON.stringify({ scene_id: job.scene_id, status: 'ok', path: resolve(job.output) }));
      }
    };
    await Promise.all(Array.from({ length: concurrency }, () => worker()));
  } finally {
    if (browser) await browser.close();
    if (srv?.server) srv.server.close();
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
