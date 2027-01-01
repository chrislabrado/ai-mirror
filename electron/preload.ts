import { contextBridge, ipcRenderer } from "electron";

export type DeskApi = {
  sources: {
    pick: (kind: "claude" | "grokbot" | "path") => Promise<{ source_id: string; kind: string; label: string }>;
    list: () => Promise<Array<{ source_id: string; kind: string; label: string }>>;
  };
  ingest: {
    start: (source_id: string) => Promise<Record<string, unknown>>;
    progress: (job_id: string) => Promise<Record<string, unknown>>;
  };
  corpus: {
    summary: () => Promise<Record<string, unknown>>;
  };
  run: {
    start: (lens_ids?: string[]) => Promise<Record<string, unknown>>;
    get: (run_id: string) => Promise<Record<string, unknown>>;
  };
  findings: {
    list: (run_id?: string) => Promise<Record<string, unknown>>;
  };
  settings: {
    get: () => Promise<Record<string, unknown>>;
    set: (values: Record<string, unknown>) => Promise<Record<string, unknown>>;
  };
  tour: {
    complete: () => Promise<Record<string, unknown>>;
  };
};

const api: DeskApi = {
  sources: {
    pick: (kind) => ipcRenderer.invoke("sources.pick", kind),
    list: () => ipcRenderer.invoke("sources.list"),
  },
  ingest: {
    start: (source_id) => ipcRenderer.invoke("ingest.start", source_id),
    progress: (job_id) => ipcRenderer.invoke("ingest.progress", job_id),
  },
  corpus: {
    summary: () => ipcRenderer.invoke("corpus.summary"),
  },
  run: {
    start: (lens_ids) => ipcRenderer.invoke("run.start", lens_ids),
    get: (run_id) => ipcRenderer.invoke("run.get", run_id),
  },
  findings: {
    list: (run_id) => ipcRenderer.invoke("findings.list", run_id),
  },
  settings: {
    get: () => ipcRenderer.invoke("settings.get"),
    set: (values) => ipcRenderer.invoke("settings.set", values),
  },
  tour: {
    complete: () => ipcRenderer.invoke("tour.complete"),
  },
};

contextBridge.exposeInMainWorld("evidenceDesk", api);
