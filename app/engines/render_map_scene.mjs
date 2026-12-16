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
import { resolveChromiumExecutable } from './chrome_finder.mjs';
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

const IMPERIAL_PALETTE = ['#B93632', '#6F3B6E', '#C88F36', '#A8894B', '#8B4513'];

async function renderWithImperialAtlas(spec, rawOut, sharedBrowser) {
  const w = spec.width || 1280;
  const h = spec.height || 720;
  const fps = spec.fps || 24;
  const dur = Math.min(120, Math.max(1.5, Number(spec.duration) || 5.0));
  const countries = await loadCountries();
  const features = countries.features || countries;

  const hlMap = new Map();
  const hlPoints = [];
  const rawHl = Array.isArray(spec.highlights) ? spec.highlights : [];
  rawHl.forEach((hl, idx) => {
    const cname = (hl?.country || '').trim();
    if (!cname) return;
    try {
      const found = findCountry(countries, cname);
      const iso = found?.properties?.ISO_A3 || found?.properties?.ADM0_A3 || found?.id || cname;
      const col = hl.color || IMPERIAL_PALETTE[idx % IMPERIAL_PALETTE.length];
      hlMap.set(iso, { color: col, label: (hl.label || cname).toUpperCase(), idx });
      const geom = found?.geometry;
      const ring = geom?.type === 'Polygon' ? geom.coordinates[0] : geom?.type === 'MultiPolygon' ? geom.coordinates[0]?.[0] : null;
      if (ring && ring.length) {
        const mainRing = geom.type === 'MultiPolygon'
          ? geom.coordinates.reduce((a, b) => (b[0].length > a[0].length ? b : a))[0]
          : ring;
        const cx = mainRing.reduce((s, p) => s + p[0], 0) / mainRing.length;
        const cy = mainRing.reduce((s, p) => s + p[1], 0) / mainRing.length;
        hlPoints.push({ lon: cx, lat: cy, label: (hl.label || cname).toUpperCase(), color: col });
      }
    } catch {
      // skip unknown country
    }
  });

  // Compute tight bounding box around highlighted countries (default Western Europe if none)
  let minLon = 180, maxLon = -180, minLat = 90, maxLat = -90;
  for (const pt of hlPoints) {
    minLon = Math.min(minLon, pt.lon - 8);
    maxLon = Math.max(maxLon, pt.lon + 8);
    minLat = Math.min(minLat, pt.lat - 6);
    maxLat = Math.max(maxLat, pt.lat + 6);
  }
  if (!hlPoints.length) {
    minLon = -12; maxLon = 20; minLat = 35; maxLat = 60;
  }
  const lonSpan = Math.max(18, maxLon - minLon);
  const latSpan = Math.max(12, maxLat - minLat);
  const midLon = (minLon + maxLon) / 2;
  const midLat = (minLat + maxLat) / 2;
  const targetRatio = w / h;
  const halfLon = Math.max(lonSpan / 2, (latSpan / 2) * targetRatio * 1.15);
  const halfLat = halfLon / targetRatio;
  const box = { minLon: midLon - halfLon, maxLon: midLon + halfLon, minLat: Math.max(-75, midLat - halfLat), maxLat: Math.min(78, midLat + halfLat) };

  const merc = (la) => Math.log(Math.tan(Math.PI / 4 + (Math.max(-80, Math.min(80, la)) * Math.PI) / 360));
  const yTop = merc(box.maxLat), yBot = merc(box.minLat);
  const proj = (lon, lat) => [((lon - box.minLon) / (box.maxLon - box.minLon)) * w, ((yTop - merc(lat)) / (yTop - yBot)) * h];

  const paths = [];
  for (const f of features) {
    const iso = f.properties?.ISO_A3 || f.properties?.ADM0_A3 || f.id || '';
    const geom = f.geometry || {};
    const polys = geom.type === 'Polygon' ? [geom.coordinates] : geom.type === 'MultiPolygon' ? geom.coordinates : [];
    let d = '';
    for (const poly of polys) {
      for (const ring of poly) {
        if (!ring || ring.length < 3) continue;
        for (let i = 0; i < ring.length; i++) {
          const [px, py] = proj(ring[i][0], ring[i][1]);
          d += (i === 0 ? 'M' : 'L') + px.toFixed(1) + ',' + py.toFixed(1);
        }
        d += 'Z';
      }
    }
    if (!d) continue;
    const hit = hlMap.get(iso);
    const fill = hit ? hit.color : '#5E7C4D';
    const stroke = hit ? 'rgba(250,246,236,0.88)' : 'rgba(30,42,26,0.45)';
    const sw = hit ? (hit.idx === 0 ? 2.2 : 1.6) : 0.9;
    paths.push(`<path d="${d}" fill="${fill}" stroke="${stroke}" stroke-width="${sw}"/>`);
  }

  const arcs = [];
  if (hlPoints.length >= 2) {
    for (let i = 0; i < hlPoints.length - 1; i++) {
      const [x1, y1] = proj(hlPoints[i].lon, hlPoints[i].lat);
      const [x2, y2] = proj(hlPoints[i + 1].lon, hlPoints[i + 1].lat);
      const mx = (x1 + x2) / 2 - (y2 - y1) * 0.15;
      const my = (y1 + y2) / 2 + (x2 - x1) * 0.15;
      arcs.push(`<path class="arc" d="M ${x1.toFixed(1)} ${y1.toFixed(1)} Q ${mx.toFixed(1)} ${my.toFixed(1)} ${x2.toFixed(1)} ${y2.toFixed(1)}" fill="none" stroke="#FAF6EC" stroke-width="2.6" stroke-dasharray="9 7" opacity="0.9"/>`);
    }
  }

  const labels = hlPoints.map((pt, idx) => {
    const [px, py] = proj(pt.lon, pt.lat);
    const pulse = idx === 0
      ? `<circle id="pulse" cx="${px.toFixed(1)}" cy="${py.toFixed(1)}" r="8" fill="none" stroke="#FAF6EC" stroke-width="2.4" opacity="0.8"/><circle cx="${px.toFixed(1)}" cy="${py.toFixed(1)}" r="4.5" fill="#FAF6EC" stroke="#7A1D1A" stroke-width="2"/>`
      : '';
    return `${pulse}<text x="${px.toFixed(1)}" y="${(py - 16).toFixed(1)}" class="lbl" font-size="${idx === 0 ? 22 : 18}">${pt.label}</text>`;
  });

  const html = `<!doctype html><html><head><meta charset="utf-8"><style>
    html, body { margin:0; padding:0; width:${w}px; height:${h}px; overflow:hidden; background:#2F5C85; }
    svg { width:${w}px; height:${h}px; display:block; }
    .lbl { font-family: Georgia, serif; font-weight:700; fill:#FAF6EC; text-anchor:middle; letter-spacing:1.3px; filter: drop-shadow(0 2px 4px rgba(0,0,0,0.8)); }
  </style></head><body>
  <svg viewBox="0 0 ${w} ${h}" xmlns="http://www.w3.org/2000/svg">
    <defs>
      <radialGradient id="ocean" cx="45%" cy="42%" r="75%"><stop offset="0%" stop-color="#3C6E99"/><stop offset="100%" stop-color="#224666"/></radialGradient>
      <radialGradient id="vig" cx="50%" cy="50%" r="72%"><stop offset="55%" stop-color="rgba(0,0,0,0)"/><stop offset="100%" stop-color="rgba(12,16,22,0.52)"/></radialGradient>
    </defs>
    <rect width="${w}" height="${h}" fill="url(#ocean)"/>
    <g id="cam">${paths.join('\n')}${arcs.join('\n')}${labels.join('\n')}</g>
    <rect width="${w}" height="${h}" fill="url(#vig)"/>
  </svg>
  <script>
  window.__seek = function(t) {
    const p = Math.min(1, Math.max(0, t / ${dur}));
    const ease = 0.5 - 0.5 * Math.cos(Math.PI * p);
    const scale = 1.0 + ease * 0.14;
    document.getElementById('cam').setAttribute('transform', 'translate(' + (${w / 2} * (1 - scale)).toFixed(2) + ',' + (${h / 2} * (1 - scale)).toFixed(2) + ') scale(' + scale.toFixed(4) + ')');
    const pulse = document.getElementById('pulse');
    if (pulse) {
      const r = 6 + ((t * 18) % 24);
      pulse.setAttribute('r', r.toFixed(1));
      pulse.setAttribute('opacity', Math.max(0, 1 - (r - 6) / 24).toFixed(2));
    }
    document.querySelectorAll('.arc').forEach((a) => a.setAttribute('stroke-dashoffset', (-t * 28).toFixed(1)));
  };
  window.__seek(0);
  </script></body></html>`;

  const ctx = await sharedBrowser.newContext({ viewport: { width: w, height: h } });
  try {
    const page = await ctx.newPage();
    await page.setContent(html, { waitUntil: 'domcontentloaded' });
    const ff = spawn('ffmpeg', [
      '-y', '-loglevel', 'error', '-f', 'image2pipe', '-vcodec', 'mjpeg', '-framerate', String(fps), '-i', '-',
      '-c:v', 'libx264', '-crf', '20', '-preset', 'veryfast', '-pix_fmt', 'yuv420p', resolve(rawOut),
    ], { stdio: ['pipe', 'ignore', 'pipe'] });
    let errText = '';
    ff.stderr.on('data', (d) => { errText += d.toString(); });
    const doneP = new Promise((res, rej) => {
      ff.on('error', rej);
      ff.on('close', (c) => (c === 0 ? res() : rej(new Error(`ffmpeg exit ${c}: ${errText}`))));
    });
    const totalFrames = Math.max(1, Math.round(dur * fps));
    for (let f = 0; f < totalFrames; f++) {
      await page.evaluate((s) => window.__seek(s), f / fps);
      const buf = await page.screenshot({ type: 'jpeg', quality: 92 });
      if (!ff.stdin.write(buf)) await new Promise((r) => ff.stdin.once('drain', r));
    }
    ff.stdin.end();
    await doneP;
  } finally {
    await ctx.close();
  }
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
  } else if (spec.basemap === 'imperial_atlas') {
    await renderWithImperialAtlas(spec, rawOut, sharedBrowser);
  } else {
    await renderWithMapcast(spec, rawOut);
  }

  const preserveColors = spec.oldFilm === false || spec.basemap === 'imperial_atlas';
  const colorGrade = preserveColors
    ? 'eq=saturation=1.04:contrast=1.04,vignette=PI/6'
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
  const needsImperial = jobs.some((j) => j.spec?.basemap === 'imperial_atlas');
  let srv = null;
  let browser = null;

  try {
    if (needsGeomap || needsImperial) {
      if (needsGeomap) srv = await startGeomapServer();
      const launchOpts = {
        headless: true,
        args: ['--use-gl=angle', '--use-angle=d3d11', '--enable-webgl', '--ignore-gpu-blocklist'],
      };
      const exe = resolveChromiumExecutable(chromium);
      if (exe) launchOpts.executablePath = exe;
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
