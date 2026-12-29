// Every text wrapped in t() or `| t` needs an Urdu and an Arabic version. Run: npm run check:i18n
import fs from 'node:fs';
import path from 'node:path';

const root = path.join(import.meta.dirname, '../src/app');
const read = (lang) => {
  const source = fs.readFileSync(path.join(root, `core/i18n/${lang}.ts`), 'utf8');
  return JSON.parse(source.slice(source.indexOf('{', source.indexOf('=')), source.lastIndexOf('}') + 1));
};
const words = { ur: read('ur'), ar: read('ar') };
const used = new Set();
const quoted = String.raw`'(?:[^'\\\n]|\\.)*'|"(?:[^"\\\n]|\\.)*"`;
for (const file of fs.readdirSync(root, { recursive: true })) {
  if (!/\.(ts|html)$/.test(file) || /spec\.ts$|core\/i18n\//.test(file)) continue;
  const source = fs.readFileSync(path.join(root, file), 'utf8').replaceAll('\\\\', '\\');
  for (const pattern of [`(${quoted})\\s*\\|\\s*t\\b`, `\\bt\\(\\s*(${quoted})`]) {
    for (const [, text] of source.matchAll(new RegExp(pattern, 'g'))) {
      used.add(text.slice(1, -1).replaceAll('&quot;', '"').replace(/\\+(.)/g, '$1').trim());
    }
  }
}
for (const [text] of fs.readFileSync(path.join(root, 'core/i18n/server-text.ts'), 'utf8').matchAll(/(?<=^  ['"]).*(?=['"],$)/gm)) used.add(text);
let bad = 0;
const holes = (s) => new Set(s.match(/\{\d\}/g));
for (const [lang, dictionary] of Object.entries(words)) {
  for (const text of used) if (!dictionary[text]) (bad++, console.error(`${lang}: no translation for "${text}"`));
  for (const [key, value] of Object.entries(dictionary)) {
    if (![...holes(value)].every((h) => holes(key).has(h))) (bad++, console.error(`${lang}: wrong {n} in "${key}"`));
  }
}
console.log(`${used.size} texts checked, ${bad} problems`);
process.exit(bad ? 1 : 0);
