export type SourceKind = "claude" | "grokbot" | "path";

export interface DeskSource {
  source_id: string;
  kind: string;
  label: string;
}

export interface CorpusSummary {
  events: number;
  sessions: number;
  sources: Record<string, number>;
  kinds: Record<string, number>;
  epochs: Array<{ epoch: string; events: number }>;
}

export interface Finding {
  finding_id: string;
  run_id: string;
  lens_id: string;
  claim: string;
  confidence: string;
  event_id?: string;
  quote?: string;
  verified?: boolean;
  ungrounded?: boolean;
  critic_verdict?: string;
  critic_note?: string;
  demoted?: boolean;
  critique?: { overall?: string; pendulum_overcorrection?: boolean };
}

export interface DeskSettings {
  "tour.dismissed": boolean;
  theme: "paper" | "dark";
  first_run_complete: boolean;
}

type EvidenceDeskApi = {
  sources: {
    pick: (kind: SourceKind) => Promise<DeskSource | null>;
    list: () => Promise<DeskSource[]>;
  };
  ingest: {
    start: (source_id: string) => Promise<Record<string, unknown>>;
    progress: (job_id: string) => Promise<Record<string, unknown>>;
  };
  corpus: { summary: () => Promise<CorpusSummary> };
  run: {
    start: (lens_ids?: string[]) => Promise<Record<string, unknown>>;
    get: (run_id: string) => Promise<Record<string, unknown>>;
  };
  findings: { list: (run_id?: string) => Promise<{ items: Finding[] }> };
  settings: {
    get: () => Promise<DeskSettings>;
    set: (values: Record<string, unknown>) => Promise<DeskSettings>;
  };
  tour: { complete: () => Promise<Record<string, unknown>> };
};

declare global {
  interface Window {
    evidenceDesk?: EvidenceDeskApi;
  }
}

const API_BASE =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") ||
  "http://127.0.0.1:8000";

async function http<T>(path: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: { Accept: "application/json", "Content-Type": "application/json", ...(init?.headers || {}) },
  });
  if (!resp.ok) throw new Error(await resp.text());
  return (await resp.json()) as T;
}

export function hasNativeBridge(): boolean {
  return typeof window !== "undefined" && Boolean(window.evidenceDesk);
}

export const desk = {
  async pick(kind: SourceKind): Promise<DeskSource | null> {
    if (window.evidenceDesk) return window.evidenceDesk.sources.pick(kind);
    throw new Error("Folder picking is available in the Electron app.");
  },
  async listSources(): Promise<DeskSource[]> {
    if (window.evidenceDesk) return window.evidenceDesk.sources.list();
    const data = await http<{ items: DeskSource[] }>("/desk/sources");
    return data.items;
  },
  async ingestStart(source_id: string) {
    if (window.evidenceDesk) return window.evidenceDesk.ingest.start(source_id);
    return http<Record<string, unknown>>("/desk/ingest/start", {
      method: "POST",
      body: JSON.stringify({ source_id }),
    });
  },
  async ingestProgress(job_id: string) {
    if (window.evidenceDesk) return window.evidenceDesk.ingest.progress(job_id);
    return http<Record<string, unknown>>(`/desk/ingest/progress/${job_id}`);
  },
  async summary(): Promise<CorpusSummary> {
    if (window.evidenceDesk) return window.evidenceDesk.corpus.summary() as Promise<CorpusSummary>;
    return http<CorpusSummary>("/desk/corpus/summary");
  },
  async runStart(lens_ids?: string[]) {
    if (window.evidenceDesk) return window.evidenceDesk.run.start(lens_ids);
    return http<Record<string, unknown>>("/desk/run/start", {
      method: "POST",
      body: JSON.stringify({ lens_ids }),
    });
  },
  async findings(run_id?: string): Promise<Finding[]> {
    if (window.evidenceDesk) {
      const data = (await window.evidenceDesk.findings.list(run_id)) as { items: Finding[] };
      return data.items || [];
    }
    const qs = run_id ? `?run_id=${encodeURIComponent(run_id)}` : "";
    const data = await http<{ items: Finding[] }>(`/desk/findings${qs}`);
    return data.items;
  },
  async settingsGet(): Promise<DeskSettings> {
    if (window.evidenceDesk) return window.evidenceDesk.settings.get() as Promise<DeskSettings>;
    try {
      return await http<DeskSettings>("/desk/settings");
    } catch {
      return {
        "tour.dismissed": localStorage.getItem("tour.dismissed") === "true",
        theme: (localStorage.getItem("theme") as "paper" | "dark") || "paper",
        first_run_complete: localStorage.getItem("first_run_complete") === "true",
      };
    }
  },
  async settingsSet(values: Record<string, unknown>): Promise<DeskSettings> {
    if (values["tour.dismissed"] === true) localStorage.setItem("tour.dismissed", "true");
    if (typeof values.theme === "string") localStorage.setItem("theme", values.theme);
    if (values.first_run_complete === true) localStorage.setItem("first_run_complete", "true");
    if (window.evidenceDesk) return window.evidenceDesk.settings.set(values) as Promise<DeskSettings>;
    try {
      return await http<DeskSettings>("/desk/settings", {
        method: "POST",
        body: JSON.stringify({ values }),
      });
    } catch {
      return desk.settingsGet();
    }
  },
  async tourComplete() {
    localStorage.setItem("tour.dismissed", "true");
    if (window.evidenceDesk) return window.evidenceDesk.tour.complete();
    try {
      return await http("/desk/tour/complete", { method: "POST" });
    } catch {
      return { "tour.dismissed": true };
    }
  },
  async lenses(): Promise<Array<{ id: string; title: string; summary: string }>> {
    try {
      const data = await http<{ items: Array<{ id: string; title: string; summary: string }> }>("/desk/lenses");
      return data.items;
    } catch {
      return [];
    }
  },
};
