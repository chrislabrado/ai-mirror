/**
 * Opaque source registry. The renderer may only refer to source_id values
 * minted here after a native folder picker. Arbitrary filesystem paths from
 * the renderer are rejected.
 */
import { randomUUID } from "node:crypto";

export type SourceKind = "claude" | "grokbot" | "path";

export interface RegisteredSource {
  source_id: string;
  kind: SourceKind;
  label: string;
  path: string;
}

const registry = new Map<string, RegisteredSource>();

export function looksLikeFilesystemPath(value: unknown): boolean {
  if (typeof value !== "string" || !value.trim()) return false;
  const text = value.trim();
  if (text.startsWith("/") || text.startsWith("~") || /^[A-Za-z]:[\\/]/.test(text)) {
    return true;
  }
  return text.includes("..") || text.includes("\\") || text.includes("/");
}

export function rejectArbitraryPath(payload: unknown): void {
  if (payload == null) return;
  if (typeof payload === "string" && looksLikeFilesystemPath(payload)) {
    throw new Error("Arbitrary filesystem paths are not accepted from the renderer.");
  }
  if (typeof payload === "object") {
    for (const [key, value] of Object.entries(payload as Record<string, unknown>)) {
      if (key === "path" || key === "file" || key === "directory" || key === "root") {
        throw new Error("Arbitrary filesystem paths are not accepted from the renderer.");
      }
      if (typeof value === "string" && looksLikeFilesystemPath(value) && key !== "source_id") {
        throw new Error("Arbitrary filesystem paths are not accepted from the renderer.");
      }
    }
  }
}

export function registerPickedPath(kind: SourceKind, label: string, pickedPath: string): RegisteredSource {
  const source_id = `src_${randomUUID()}`;
  const record: RegisteredSource = { source_id, kind, label, path: pickedPath };
  registry.set(source_id, record);
  return record;
}

export function getRegistered(source_id: string): RegisteredSource | undefined {
  return registry.get(source_id);
}

export function listRegistered(): Array<Omit<RegisteredSource, "path">> {
  return [...registry.values()].map(({ source_id, kind, label }) => ({ source_id, kind, label }));
}

export function requireRegistered(source_id: unknown): RegisteredSource {
  if (typeof source_id !== "string" || !source_id.startsWith("src_")) {
    throw new Error("Unknown or unpicked source_id.");
  }
  const record = registry.get(source_id);
  if (!record) {
    throw new Error("Unknown or unpicked source_id.");
  }
  return record;
}

export function resetRegistry(): void {
  registry.clear();
}
