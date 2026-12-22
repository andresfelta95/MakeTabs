// Colours and controls come from pixelkit, so every page looks and works the same.
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";

const src = new URL("../src", import.meta.url).pathname;
/** Marks and buttons of other companies: their colours are theirs. */
const BRANDS = new Set(["components/BrandButton.tsx", "components/BrandIcons.tsx", "components/brand.css"]);

const files = readdirSync(src, { recursive: true })
  .map((name) => name.replaceAll("\\", "/"))
  .filter((name) => /\.(tsx?|css)$/.test(name) && !BRANDS.has(name))
  .map((name) => ({ name, text: readFileSync(join(src, name), "utf8") }));

/** Every match, as "file:line: text". */
function find(pattern, wanted = () => true) {
  return files.filter((f) => wanted(f.name)).flatMap(({ name, text }) =>
    [...text.matchAll(pattern)].map((m) => `${name}:${text.slice(0, m.index).split("\n").length}: ${m[0]}`)
  );
}

test("no raw colours", () => {
  assert.deepEqual(find(/#[0-9a-f]{3,8}\b|\b(?:rgb|hsl|hwb|lab|lch|oklch|oklab)a?\(/gi), []);
  assert.deepEqual(find(/:\s*(?:black|white|red|green|blue|gray|grey|orange|yellow)\s*[;}]/gi, (n) => n.endsWith(".css")), []);
});

test("no home-made controls", () => {
  assert.deepEqual(find(/<(?:button|input|select|textarea|dialog|progress|meter)\b/g, (n) => n.endsWith(".tsx")), []);
  assert.deepEqual(find(/window\.(?:alert|confirm|prompt)\(/g), []);
});
