/**
 * What a phone downloads before a screen can render, in gzip bytes, with a budget for each (aud-webperf F7).
 *
 * "first load" is index.html's script, styles and modulepreload list plus everything they import statically; a
 * surface is what its lazy chunk adds to that ("German reader": the catalogue that only German pages load).
 * `import()` is not followed: that is what keeps a chunk off the list.
 * Run after `vite build`. To raise a budget, measure with this script and change the number here in the same
 * commit, with the reason in its message.
 */
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { basename, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { gzipSync } from "node:zlib";

/** Lazy route chunks, by the name Vite gives them. */
export const SURFACES = { "member hub": "MemberArea", "staff console": "StaffApp", "event detail": "PublicEventDetailPage",
  "German reader": "messages" };
/** gzip bytes: the size measured after the fixes, plus 5% (decision 2062). */
export const BUDGETS = { "first load": 443_000, "member hub": 227_400, "staff console": 246_700, "event detail": 89_000,
  "German reader": 607_700 };

/** What must stay out of the first load, by text that survives minifying: the German catalogue (decision 2372). */
export const NOT_IN_FIRST_LOAD = ["Tabelle durchsuchen"];
/** src/startApp.tsx: scripts/start-preload.ts names it in index.html. Without it the sizes below would leave the app out. */
export const APP_CHUNK = "startApp";

const STATIC_IMPORT = /(?<![\w$.])(?:import|export)\s*(?:[\w*$\s{},]*?from\s*)?["']\.\/([^"']+\.js)["']/g;

function closure(assets, entries) {
  const seen = new Set();
  const queue = [...entries];
  while (queue.length) {
    const name = queue.pop();
    if (seen.has(name)) continue;
    seen.add(name);
    if (!name.endsWith(".js")) continue;
    for (const match of readFileSync(join(assets, name), "utf8").matchAll(STATIC_IMPORT)) queue.push(match[1]);
  }
  return seen;
}

function entriesOf(dist) {
  const html = readFileSync(join(dist, "index.html"), "utf8");
  const tags = html.match(/<(?:script[^>]+src=|link[^>]+rel="(?:modulepreload|stylesheet)")[^>]*>/g) ?? [];
  return tags.map((tag) => /(?:src|href)="[^"]*assets\/([^"]+\.(?:js|css))"/.exec(tag)?.[1]).filter(Boolean);
}

export function measure(dist) {
  const assets = join(dist, "assets");
  const gzip = (names) => [...names].reduce((sum, name) => sum + gzipSync(readFileSync(join(assets, name)), { level: 6 }).length, 0);
  const first = closure(assets, entriesOf(dist));
  const sizes = { "first load": { gzip: gzip(first), files: first.size } };
  const all = readdirSync(assets);
  for (const [surface, chunk] of Object.entries(SURFACES)) {
    const file = all.find((name) => name.startsWith(`${chunk}-`) && name.endsWith(".js"));
    if (!file) continue;
    const extra = [...closure(assets, [file])].filter((name) => !first.has(name));
    sizes[surface] = { gzip: gzip(extra), files: extra.length };
  }
  return sizes;
}

export function firstLoadHas(dist, chunk) {
  return [...closure(join(dist, "assets"), entriesOf(dist))].some((name) => name.startsWith(`${chunk}-`));
}

/** The first-load files that hold any of `texts`. */
export function firstLoadWith(dist, texts) {
  const assets = join(dist, "assets");
  return [...closure(assets, entriesOf(dist))].filter((name) => {
    const code = name.endsWith(".js") ? readFileSync(join(assets, name), "utf8") : "";
    return texts.some((text) => code.includes(text));
  });
}

export function overBudget(sizes, budgets) {
  return Object.entries(budgets).flatMap(([surface, limit]) => {
    const size = sizes[surface];
    if (!size) return [`${surface}: no chunk found, so nothing was measured`];
    return size.gzip > limit ? [`${surface}: ${size.gzip} bytes gzip, budget ${limit}`] : [];
  });
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? "").href) {
  const root = fileURLToPath(new URL("..", import.meta.url));
  const dist = resolve(process.argv[2] ?? join(root, "dist"));
  if (!existsSync(join(dist, "index.html"))) {
    console.error(`No build found at ${basename(dist)}.`);
    process.exit(1);
  }
  const sizes = measure(dist);
  for (const [surface, size] of Object.entries(sizes)) console.log(`${surface}: ${size.gzip} bytes gzip, ${size.files} files`);
  const failures = [...overBudget(sizes, BUDGETS),
    ...firstLoadWith(dist, NOT_IN_FIRST_LOAD).map((name) => `first load: ${name} holds what belongs elsewhere (${NOT_IN_FIRST_LOAD})`),
    ...(firstLoadHas(dist, APP_CHUNK) ? [] : [`first load: index.html does not name the ${APP_CHUNK} chunk`])];
  if (failures.length) {
    console.error(`Over the download budget:\n  ${failures.join("\n  ")}`);
    process.exit(1);
  }
}
