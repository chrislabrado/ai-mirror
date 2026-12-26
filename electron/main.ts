import { app, BrowserWindow, dialog, ipcMain, session, shell } from "electron";
import path from "node:path";
import { CONTENT_SECURITY_POLICY, WINDOW_WEB_PREFERENCES, isAllowedExternalUrl } from "./security";
import { startSidecar, stopSidecar, type SidecarHandle } from "./sidecar";
import {
  listRegistered,
  registerPickedPath,
  rejectArbitraryPath,
  requireRegistered,
  type SourceKind,
} from "./sources";

const isDev = !app.isPackaged;
let mainWindow: BrowserWindow | null = null;
let sidecar: SidecarHandle | null = null;
let sidecarRestarts = 0;
let quitting = false;

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.focus();
    }
  });
}

function repoRoot(): string {
  return path.resolve(__dirname, "..");
}

function recoveryHtml(message: string): string {
  return `<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta http-equiv="Content-Security-Policy" content="${CONTENT_SECURITY_POLICY}" />
    <title>Evidence Desk — recovery</title>
    <style>
      body { margin: 0; background: #F2F4F7; color: #141923; font-family: "Instrument Sans", sans-serif; }
      main { max-width: 40rem; margin: 12vh auto; padding: 2rem; background: #fff; border: 1px solid #E6EAF0; }
      h1 { font-size: 1.6rem; margin: 0 0 0.75rem; }
      p { color: #526071; line-height: 1.55; }
      code { font-family: "JetBrains Mono", monospace; font-size: 0.85rem; }
    </style>
  </head>
  <body>
    <main>
      <h1>The local analysis service stopped</h1>
      <p>${message}</p>
      <p>Confirm the Python 3.12 virtualenv exists at <code>backend/.venv</code>, then relaunch Evidence Desk. The sidecar binds only to 127.0.0.1.</p>
    </main>
  </body>
</html>`;
}

async function bootSidecar(): Promise<void> {
  sidecar = await startSidecar({ repoRoot: repoRoot(), userData: app.getPath("userData") });
  sidecar.process.on("exit", async (code) => {
    if (quitting) return;
    if (sidecarRestarts < 1) {
      sidecarRestarts += 1;
      try {
        await bootSidecar();
        return;
      } catch (err) {
        showRecovery(`Restart failed after exit ${code}: ${String(err)}`);
        return;
      }
    }
    showRecovery(`The sidecar exited unexpectedly (code ${code}).`);
  });
}

function showRecovery(message: string): void {
  if (!mainWindow) return;
  mainWindow.loadURL(`data:text/html;charset=utf-8,${encodeURIComponent(recoveryHtml(message))}`);
}

async function deskFetch(pathname: string, init?: RequestInit): Promise<unknown> {
  if (!sidecar) throw new Error("Sidecar is not running.");
  const resp = await fetch(`${sidecar.baseUrl}${pathname}`, {
    ...init,
    headers: { Accept: "application/json", "Content-Type": "application/json", ...(init?.headers || {}) },
  });
  if (!resp.ok) {
    const text = await resp.text();
    throw new Error(text || `${resp.status} ${pathname}`);
  }
  return resp.json();
}

function createWindow(): void {
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 920,
    minWidth: 1100,
    minHeight: 720,
    backgroundColor: "#F2F4F7",
    title: "Evidence Desk",
    webPreferences: {
      ...WINDOW_WEB_PREFERENCES,
      preload: path.join(__dirname, "preload.js"),
    },
  });

  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (isAllowedExternalUrl(url)) {
      void shell.openExternal(url);
    }
    return { action: "deny" };
  });

  mainWindow.webContents.on("will-navigate", (event, url) => {
    const allowed = url.startsWith("file:") || url.startsWith("http://127.0.0.1") || url.startsWith("http://localhost");
    if (!allowed) {
      event.preventDefault();
      if (isAllowedExternalUrl(url)) void shell.openExternal(url);
    }
  });

  if (isDev && process.env.VITE_DEV_SERVER_URL) {
    void mainWindow.loadURL(process.env.VITE_DEV_SERVER_URL);
  } else {
    void mainWindow.loadFile(path.join(repoRoot(), "frontend", "dist", "index.html"));
  }
}

function registerIpc(): void {
  ipcMain.handle("sources.pick", async (_event, kind: SourceKind) => {
    rejectArbitraryPath(kind);
    const result = await dialog.showOpenDialog(mainWindow!, {
      title: kind === "claude" ? "Choose the claude corpus folder" : kind === "grokbot" ? "Choose the grokbot corpus folder" : "Choose a staged corpus folder",
      properties: ["openDirectory"],
    });
    if (result.canceled || !result.filePaths[0]) {
      return null;
    }
    const picked = result.filePaths[0];
    const label = kind === "claude" ? "claude" : kind === "grokbot" ? "grokbot" : path.basename(picked);
    const record = registerPickedPath(kind, label, picked);
    await deskFetch("/desk/sources/register", {
      method: "POST",
      body: JSON.stringify({
        source_id: record.source_id,
        kind: record.kind,
        label: record.label,
        path: record.path,
      }),
    });
    return { source_id: record.source_id, kind: record.kind, label: record.label };
  });

  ipcMain.handle("sources.list", async () => listRegistered());

  ipcMain.handle("ingest.start", async (_event, source_id: unknown) => {
    rejectArbitraryPath(source_id);
    const record = requireRegistered(source_id);
    return deskFetch("/desk/ingest/start", {
      method: "POST",
      body: JSON.stringify({ source_id: record.source_id }),
    });
  });

  ipcMain.handle("ingest.progress", async (_event, job_id: unknown) => {
    rejectArbitraryPath(job_id);
    if (typeof job_id !== "string") throw new Error("job_id required");
    return deskFetch(`/desk/ingest/progress/${encodeURIComponent(job_id)}`);
  });

  ipcMain.handle("corpus.summary", async () => deskFetch("/desk/corpus/summary"));

  ipcMain.handle("run.start", async (_event, lens_ids: unknown) => {
    rejectArbitraryPath(lens_ids);
    return deskFetch("/desk/run/start", {
      method: "POST",
      body: JSON.stringify({ lens_ids: Array.isArray(lens_ids) ? lens_ids : null }),
    });
  });

  ipcMain.handle("run.get", async (_event, run_id: unknown) => {
    rejectArbitraryPath(run_id);
    if (typeof run_id !== "string") throw new Error("run_id required");
    return deskFetch(`/desk/run/${encodeURIComponent(run_id)}`);
  });

  ipcMain.handle("findings.list", async (_event, run_id: unknown) => {
    rejectArbitraryPath(run_id);
    const qs = typeof run_id === "string" && run_id ? `?run_id=${encodeURIComponent(run_id)}` : "";
    return deskFetch(`/desk/findings${qs}`);
  });

  ipcMain.handle("settings.get", async () => deskFetch("/desk/settings"));
  ipcMain.handle("settings.set", async (_event, values: unknown) => {
    rejectArbitraryPath(values);
    return deskFetch("/desk/settings", { method: "POST", body: JSON.stringify({ values }) });
  });
  ipcMain.handle("tour.complete", async () => deskFetch("/desk/tour/complete", { method: "POST" }));
}

app.whenReady().then(async () => {
  session.defaultSession.webRequest.onHeadersReceived((details, callback) => {
    callback({
      responseHeaders: {
        ...details.responseHeaders,
        "Content-Security-Policy": [CONTENT_SECURITY_POLICY],
      },
    });
  });

  registerIpc();
  try {
    await bootSidecar();
  } catch (err) {
    createWindow();
    showRecovery(String(err));
    return;
  }
  createWindow();
});

app.on("before-quit", () => {
  quitting = true;
  stopSidecar(sidecar);
  sidecar = null;
});

app.on("window-all-closed", () => {
  quitting = true;
  stopSidecar(sidecar);
  sidecar = null;
  if (process.platform !== "darwin") app.quit();
});

app.on("will-quit", () => {
  quitting = true;
  stopSidecar(sidecar);
});
