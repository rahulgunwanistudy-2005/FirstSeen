// Saves the demo files from a running FirstSeen API into src/lib/snapshot.json, so the
// deployed site can still show the demo while the free-tier API wakes up.
// Usage: API_URL=http://localhost:8000 node scripts/snapshot.mjs
import { writeFile } from "node:fs/promises";

const base = process.env.API_URL ?? "http://localhost:8000";

async function get(path) {
  const response = await fetch(`${base}${path}`);
  if (!response.ok) throw new Error(`${response.status} ${path}`);
  return response.json();
}

const files = (await get("/api/files")).filter((f) => f.demo);
const analyses = {};
for (const f of files) {
  analyses[f.file_id] = await get(`/api/files/${f.file_id}`);
}
const review = (await get("/api/review-queue")).filter((r) => r.file_id in analyses);
const evaluation = await get("/api/eval").catch(() => null);

const out = new URL("../src/lib/snapshot.json", import.meta.url);
await writeFile(out, JSON.stringify({ files, analyses, review, eval: evaluation }) + "\n");
console.log(`saved ${files.length} files, ${review.length} review items, eval=${evaluation ? "yes" : "no"}`);
