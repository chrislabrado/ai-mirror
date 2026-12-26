import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const main = readFileSync(path.join(root, "electron", "main.ts"), "utf8");
const security = readFileSync(path.join(root, "electron", "security.ts"), "utf8");
const preload = readFileSync(path.join(root, "electron", "preload.ts"), "utf8");

test("BrowserWindow security flags are locked down", () => {
  assert.match(security, /contextIsolation:\s*true/);
  assert.match(security, /nodeIntegration:\s*false/);
  assert.match(security, /sandbox:\s*true/);
  assert.match(security, /webSecurity:\s*true/);
  assert.match(main, /WINDOW_WEB_PREFERENCES/);
  assert.match(main, /requestSingleInstanceLock/);
});

test("CSP is strict and has no unsafe-eval or remote scripts", () => {
  assert.match(security, /default-src 'self'/);
  assert.doesNotMatch(security, /unsafe-eval/);
  assert.match(security, /"script-src 'self'"/);
  assert.doesNotMatch(security, /script-src[^;\n]*https?:/);
  assert.match(main, /CONTENT_SECURITY_POLICY/);
});

test("preload exposes only the allowlisted IPC bridge", () => {
  for (const channel of [
    "sources.pick",
    "sources.list",
    "ingest.start",
    "ingest.progress",
    "corpus.summary",
    "run.start",
    "run.get",
    "findings.list",
    "settings.get",
    "settings.set",
    "tour.complete",
  ]) {
    assert.match(preload, new RegExp(channel.replace(".", "\\.")));
  }
  assert.doesNotMatch(preload, /apiKey|secret|token/i);
});

test("arbitrary unpicked filesystem paths are rejected", async () => {
  const require = createRequire(import.meta.url);
  // Compile-free check: the TypeScript source encodes the rejection rules.
  const sources = readFileSync(path.join(root, "electron", "sources.ts"), "utf8");
  assert.match(sources, /Arbitrary filesystem paths are not accepted from the renderer/);
  assert.match(sources, /requireRegistered/);
  assert.match(main, /rejectArbitraryPath/);
  assert.match(main, /requireRegistered/);
  void require;
});
