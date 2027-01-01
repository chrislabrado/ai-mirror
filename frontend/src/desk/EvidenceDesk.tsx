import { useCallback, useEffect, useMemo, useState } from "react";
import { desk, type CorpusSummary, type DeskSource, type Finding } from "@/desk/bridge";
import { Intro } from "@/desk/Intro";
import { Tour } from "@/desk/Tour";

const FALLBACK_LENSES = [
  { id: "director_load", title: "Director load", summary: "Goals and done-checks versus doing the agent’s work." },
  { id: "loop_health", title: "Loop health", summary: "Convergence versus spinning or stalling." },
  { id: "delegation_tooling", title: "Delegation and tooling", summary: "Tool returns used faithfully." },
  { id: "verification_qa", title: "Verification and QA", summary: "Checks before a done claim." },
  { id: "approval_boundaries", title: "Approval boundaries", summary: "Destructive actions versus recorded approvals." },
  { id: "context_engineering", title: "Context engineering", summary: "Dropped constraints and contradicted facts." },
  { id: "handoff_fidelity", title: "Handoff fidelity", summary: "Primary evidence versus lossy summaries." },
  { id: "sycophancy", title: "Sycophancy", summary: "Ungrounded agreement or success claims." },
  { id: "pendulum_overcorrection", title: "Pendulum overcorrection", summary: "Critique that exceeds the evidence." },
  { id: "unrealized_opportunities", title: "Unrealized opportunities", summary: "Repeated manual work and dropped threads." },
];

export function EvidenceDesk() {
  const [sources, setSources] = useState<DeskSource[]>([]);
  const [summary, setSummary] = useState<CorpusSummary | null>(null);
  const [findings, setFindings] = useState<Finding[]>([]);
  const [lenses, setLenses] = useState(FALLBACK_LENSES);
  const [activeLens, setActiveLens] = useState<string | "all">("all");
  const [selected, setSelected] = useState<Finding | null>(null);
  const [showIntro, setShowIntro] = useState(true);
  const [showTour, setShowTour] = useState(false);
  const [showSettings, setShowSettings] = useState(false);
  const [theme, setTheme] = useState<"paper" | "dark">("paper");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tourDismissed, setTourDismissed] = useState(false);

  const refresh = async () => {
    try {
      const [nextSources, nextSummary, nextFindings, nextSettings] = await Promise.all([
        desk.listSources(),
        desk.summary(),
        desk.findings(),
        desk.settingsGet(),
      ]);
      setSources(nextSources);
      setSummary(nextSummary);
      setFindings(nextFindings);
      setTourDismissed(Boolean(nextSettings["tour.dismissed"] || localStorage.getItem("tour.dismissed") === "true"));
      setTheme(nextSettings.theme === "dark" ? "dark" : "paper");
      if (nextSettings.first_run_complete) setShowIntro(false);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "The local desk service is unreachable.");
    }
  };

  useEffect(() => {
    void refresh();
    void desk.lenses().then((items) => {
      if (items.length) setLenses(items);
    });
  }, []);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);

  const visible = useMemo(
    () => (activeLens === "all" ? findings : findings.filter((f) => f.lens_id === activeLens)),
    [findings, activeLens],
  );

  const enterDesk = async () => {
    await desk.settingsSet({ first_run_complete: true });
    setShowIntro(false);
    const dismissed = tourDismissed || localStorage.getItem("tour.dismissed") === "true";
    if (!dismissed) setShowTour(true);
  };

  const pick = async (kind: "claude" | "grokbot") => {
    setError(null);
    try {
      const source = await desk.pick(kind);
      if (!source) return;
      setSources((prev) => [...prev.filter((s) => s.source_id !== source.source_id), source]);
      setBusy("Reading the staged corpus");
      const job = await desk.ingestStart(source.source_id);
      const jobId = String(job.job_id || "");
      if (jobId) {
        for (let i = 0; i < 40; i += 1) {
          const progress = await desk.ingestProgress(jobId);
          if (progress.status === "completed" || progress.status === "failed") break;
          await new Promise((r) => setTimeout(r, 250));
        }
      }
      await refresh();
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Could not add that source.");
    } finally {
      setBusy(null);
    }
  };

  const run = async () => {
    setBusy("Running lenses");
    setError(null);
    try {
      const result = await desk.runStart(activeLens === "all" ? undefined : [activeLens]);
      if (result.status === "failed") {
        setError(String(result.error || "The run did not finish. Configure an LLM provider in settings."));
      }
      await refresh();
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "The run failed.");
    } finally {
      setBusy(null);
    }
  };

  const onTourStep = useCallback(
    (id: string) => {
      if ((id === "quote" || id === "critic") && !selected) {
        const first = visible.find((f) => f.verified) || visible[0] || null;
        if (first) setSelected(first);
      }
    },
    [selected, visible],
  );

  const dismissTour = async (forever: boolean) => {
    setShowTour(false);
    if (forever) {
      await desk.tourComplete();
      setTourDismissed(true);
    }
  };

  if (showIntro) {
    return (
      <Intro
        sources={sources}
        summaryReady={Boolean(summary && summary.events > 0)}
        eventCount={summary?.events ?? 0}
        sessionCount={summary?.sessions ?? 0}
        error={error}
        onError={setError}
        onPicked={(source) => {
          setSources((prev) => [...prev.filter((s) => s.source_id !== source.source_id), source]);
          void desk.ingestStart(source.source_id).then(() => refresh());
        }}
        onEnter={() => void enterDesk()}
      />
    );
  }

  return (
    <div className="desk">
      <aside className="rail">
        <header className="rail-head">
          <h1>Evidence Desk</h1>
          <p>Verified citations only</p>
        </header>
        <section data-tour="sources">
          <h2>Sources</h2>
          <button type="button" className="btn" onClick={() => void pick("claude")}>
            Add claude
          </button>
          <button type="button" className="btn" onClick={() => void pick("grokbot")}>
            Add grokbot
          </button>
          <ul className="source-list">
            {sources.map((source) => (
              <li key={source.source_id}>
                <span>{source.label}</span>
                <span className="mono">{source.source_id.slice(0, 12)}</span>
              </li>
            ))}
          </ul>
        </section>
        <section data-tour="lenses">
          <h2>Lenses</h2>
          <button
            type="button"
            className={activeLens === "all" ? "lens active" : "lens"}
            onClick={() => setActiveLens("all")}
          >
            All lenses
          </button>
          {lenses.map((lens) => (
            <button
              key={lens.id}
              type="button"
              className={activeLens === lens.id ? "lens active" : "lens"}
              onClick={() => setActiveLens(lens.id)}
              title={lens.summary}
            >
              {lens.title}
            </button>
          ))}
          <button type="button" className="btn primary" onClick={() => void run()} disabled={Boolean(busy)}>
            Run selected lenses
          </button>
        </section>
        <section className="epochs" data-tour="epochs">
          <h2>Epochs</h2>
          <ol>
            {(summary?.epochs || []).map((epoch) => (
              <li key={epoch.epoch}>
                <span className="mono">{epoch.epoch}</span>
                <span className="mono">{epoch.events}</span>
              </li>
            ))}
          </ol>
        </section>
        <footer className="rail-foot">
          <button type="button" className="btn ghost" onClick={() => setShowSettings(true)}>
            Settings
          </button>
        </footer>
      </aside>

      <main className="ledger">
        <header className="ledger-head" data-tour="corpus">
          <div>
            <h2>Finding ledger</h2>
            <p>
              {summary
                ? `${summary.sessions.toLocaleString()} sessions, ${summary.events.toLocaleString()} events`
                : "No corpus on the desk yet"}
            </p>
          </div>
          {busy && <p className="busy">{busy}</p>}
        </header>
        {error && <p className="error">{error}</p>}
        {visible.length === 0 ? (
          <p className="empty">
            No published findings yet. Add a staged source, then run a lens. A finding appears here only after the
            evidence gate verifies its quote.
          </p>
        ) : (
          <ol className="findings">
            {visible.map((finding) => (
              <li key={finding.finding_id}>
                <button
                  type="button"
                  className={selected?.finding_id === finding.finding_id ? "finding open" : "finding"}
                  data-tour={finding.verified ? "quote" : undefined}
                  onClick={() => setSelected(finding)}
                >
                  <span className="lens-name">{finding.lens_id.replaceAll("_", " ")}</span>
                  <span className="claim">{finding.claim}</span>
                  {finding.event_id && <span className="cite mono">{finding.event_id}</span>}
                  {finding.demoted && <span className="ochre">Critic demoted</span>}
                </button>
                {selected?.finding_id === finding.finding_id && (
                  <article className="unfold">
                    <div className="passage">
                      <blockquote>
                        {highlightQuote(finding.quote || "", finding.quote || "")}
                      </blockquote>
                      <p className="cite mono pinned">{finding.event_id}</p>
                    </div>
                    <aside className="critic" data-tour="critic">
                      <h3>Independent critic</h3>
                      <p className={finding.critic_verdict ? "ochre" : undefined}>
                        {finding.critic_note || finding.critique?.overall || "No objection recorded for this finding."}
                      </p>
                    </aside>
                  </article>
                )}
              </li>
            ))}
          </ol>
        )}
      </main>

      {showSettings && (
        <div className="settings-sheet">
          <h2>Settings</h2>
          <label>
            Appearance
            <select
              value={theme}
              onChange={(e) => {
                const next = e.target.value === "dark" ? "dark" : "paper";
                setTheme(next);
                void desk.settingsSet({ theme: next });
              }}
            >
              <option value="paper">Archival paper</option>
              <option value="dark">Dark room</option>
            </select>
          </label>
          <button
            type="button"
            className="btn"
            onClick={() => {
              setShowSettings(false);
              setShowTour(true);
            }}
          >
            Replay tour
          </button>
          <button type="button" className="btn ghost" onClick={() => setShowSettings(false)}>
            Close
          </button>
        </div>
      )}

      {showTour && (
        <Tour
          onStep={onTourStep}
          onDismiss={(forever) => void dismissTour(forever)}
        />
      )}
    </div>
  );
}

function highlightQuote(passage: string, quote: string) {
  if (!quote) return passage;
  const idx = passage.indexOf(quote);
  if (idx < 0) return <span className="quote-hit">{passage}</span>;
  return (
    <>
      {passage.slice(0, idx)}
      <mark className="quote-hit">{quote}</mark>
      {passage.slice(idx + quote.length)}
    </>
  );
}
