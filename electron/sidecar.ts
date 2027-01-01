import { ChildProcess, spawn } from "node:child_process";
import { createServer } from "node:net";
import { existsSync } from "node:fs";
import path from "node:path";

export interface SidecarHandle {
  port: number;
  process: ChildProcess;
  baseUrl: string;
}

function findPython(repoRoot: string): string {
  const candidates = [
    path.join(repoRoot, "backend", ".venv", "bin", "python"),
    path.join(repoRoot, "backend", ".venv", "Scripts", "python.exe"),
    "python3.12",
    "python3",
  ];
  for (const candidate of candidates) {
    if (candidate.includes(path.sep) && existsSync(candidate)) return candidate;
  }
  return "python3.12";
}

export async function allocatePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const server = createServer();
    server.listen(0, "127.0.0.1", () => {
      const address = server.address();
      if (!address || typeof address === "string") {
        server.close();
        reject(new Error("Unable to allocate a loopback port."));
        return;
      }
      const port = address.port;
      server.close(() => resolve(port));
    });
    server.on("error", reject);
  });
}

export async function waitForHealth(baseUrl: string, timeoutMs = 30000): Promise<void> {
  const started = Date.now();
  while (Date.now() - started < timeoutMs) {
    try {
      const resp = await fetch(`${baseUrl}/health`);
      if (resp.ok) return;
    } catch {
      // Sidecar is still booting.
    }
    await new Promise((r) => setTimeout(r, 200));
  }
  throw new Error(`FastAPI sidecar did not become healthy at ${baseUrl}/health`);
}

export async function startSidecar(options: {
  repoRoot: string;
  userData: string;
}): Promise<SidecarHandle> {
  const port = await allocatePort();
  const python = findPython(options.repoRoot);
  const backendDir = path.join(options.repoRoot, "backend");
  const dbPath = path.join(options.userData, "ai_mirror.db");
  const eventPath = path.join(options.userData, "events.db");
  const child = spawn(
    python,
    ["-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", String(port)],
    {
      cwd: backendDir,
      env: {
        ...process.env,
        DATABASE_URL: `sqlite+aiosqlite:///${dbPath}`,
        EVENT_STORE_PATH: eventPath,
        DATA_DIR: options.userData,
        CHROMA_PERSIST_DIR: path.join(options.userData, "chroma"),
      },
      stdio: ["ignore", "pipe", "pipe"],
    },
  );
  const baseUrl = `http://127.0.0.1:${port}`;
  await waitForHealth(baseUrl);
  return { port, process: child, baseUrl };
}

export function stopSidecar(handle: SidecarHandle | null): void {
  if (!handle) return;
  const child = handle.process;
  if (child.killed || child.exitCode !== null) return;
  child.kill("SIGTERM");
  setTimeout(() => {
    if (child.exitCode === null) child.kill("SIGKILL");
  }, 2000);
}
