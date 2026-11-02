#!/usr/bin/env node
// Copy the one fee table (packages/prediction-fees/fees.json) into both packages.
// Run after editing fees.json; both test suites fail until the copies match.
//   node packages/prediction-fees/scripts/sync-table.mjs [--check]
import { copyFileSync, existsSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const source = join(root, "fees.json");
const targets = [
  join(root, "python", "src", "prediction_fees", "fees.json"),
  join(root, "typescript", "src", "fees.json"),
];

const check = process.argv.includes("--check");
const want = readFileSync(source);
JSON.parse(want.toString("utf8")); // refuse to copy a broken table

let stale = 0;
for (const target of targets) {
  const same = existsSync(target) && readFileSync(target).equals(want);
  if (same) continue;
  if (check) {
    console.error(`stale: ${target}`);
    stale += 1;
  } else {
    copyFileSync(source, target);
    console.log(`copied fees.json -> ${target}`);
  }
}
if (stale) process.exit(1);
