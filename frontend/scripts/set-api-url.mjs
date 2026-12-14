// Points the production build at the deployed API.
//
//   NG_APP_API_BASE_URL=https://equilibrium-api.onrender.com node scripts/set-api-url.mjs
//
// The value may be the API origin or the full /api/v1 URL. Cloudflare Pages / Vercel run this before
// `ng build`, so the URL lives in the host's settings and not in git.
import { readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const raw = (process.env.NG_APP_API_BASE_URL ?? '').trim();
if (!raw) {
  console.error('NG_APP_API_BASE_URL is not set (e.g. https://equilibrium-api.onrender.com).');
  process.exit(1);
}

let url;
try {
  url = new URL(raw);
} catch {
  console.error(`NG_APP_API_BASE_URL is not a valid URL: ${raw}`);
  process.exit(1);
}
if (url.protocol !== 'https:' && url.hostname !== 'localhost' && url.hostname !== '127.0.0.1') {
  console.error('The production API URL must use https.');
  process.exit(1);
}

const base = url.origin + (url.pathname.replace(/\/+$/, '') || '') ;
const apiBaseUrl = /\/api\/v1$/.test(base) ? base : `${base}/api/v1`;

const file = join(dirname(fileURLToPath(import.meta.url)), '..', 'src', 'environments', 'environment.prod.ts');
const source = readFileSync(file, 'utf8');
const next = source.replace(/apiBaseUrl:\s*'[^']*'/, `apiBaseUrl: '${apiBaseUrl}'`);
if (next === source && !source.includes(apiBaseUrl)) {
  console.error('Could not find apiBaseUrl in environment.prod.ts');
  process.exit(1);
}
writeFileSync(file, next);
console.log(`environment.prod.ts -> apiBaseUrl ${apiBaseUrl}`);
