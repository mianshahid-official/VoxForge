import { existsSync, readdirSync } from 'node:fs';
import { join } from 'node:path';

/**
 * Resolve a working Playwright Chromium executable across Windows/Linux without
 * duplicating fallback logic across runners.
 */
export function resolveChromiumExecutable(chromium) {
  if (process.env.PLAYWRIGHT_CHROME_PATH && existsSync(process.env.PLAYWRIGHT_CHROME_PATH)) {
    return process.env.PLAYWRIGHT_CHROME_PATH;
  }
  try {
    const defPath = chromium.executablePath();
    if (defPath && existsSync(defPath)) return undefined;
  } catch {
    // ignore
  }
  const roots = [
    process.env.PLAYWRIGHT_BROWSERS_PATH,
    process.env.LOCALAPPDATA ? join(process.env.LOCALAPPDATA, 'ms-playwright') : null,
    process.env.HOME ? join(process.env.HOME, '.cache', 'ms-playwright') : null,
  ].filter(Boolean);

  for (const root of roots) {
    if (!existsSync(root)) continue;
    const dirs = readdirSync(root)
      .filter((d) => d.startsWith('chromium-'))
      .sort()
      .reverse();
    for (const d of dirs) {
      const candidates = [
        join(root, d, 'chrome-win64', 'chrome.exe'),
        join(root, d, 'chrome-linux64', 'chrome'),
        join(root, d, 'chrome-linux', 'chrome'),
      ];
      for (const c of candidates) {
        if (existsSync(c)) return c;
      }
    }
  }
  return undefined;
}
