import { desk, type DeskSource } from "@/desk/bridge";

const MISSION =
  "AI Mirror reads your own agent transcripts and publishes a finding only when a backend-verified quote cites a real message ID. An independent critic then reviews the draft so the result stays candid, warm-neutral, and evidence-first.";

export function Intro({
  sources,
  summaryReady,
  eventCount,
  sessionCount,
  error,
  onPicked,
  onEnter,
  onError,
}: {
  sources: DeskSource[];
  summaryReady: boolean;
  eventCount: number;
  sessionCount: number;
  error: string | null;
  onPicked: (source: DeskSource) => void;
  onEnter: () => void;
  onError: (message: string) => void;
}) {
  const pick = async (kind: "claude" | "grokbot") => {
    try {
      const source = await desk.pick(kind);
      if (source) onPicked(source);
    } catch (exc) {
      onError(exc instanceof Error ? exc.message : "Could not open the folder picker.");
    }
  };

  return (
    <section className="intro">
      <div className="intro-sheet">
        <h1>Evidence Desk</h1>
        <p className="mission">{MISSION}</p>
        <p className="contract">No finding publishes without a verified message ID.</p>
        {error && (
          <p className="notice" role="alert">
            {error}
          </p>
        )}
        <div className="intro-actions">
          <button type="button" className="btn" data-tour="sources" onClick={() => pick("claude")}>
            Choose claude folder
          </button>
          <button type="button" className="btn" onClick={() => pick("grokbot")}>
            Choose grokbot folder
          </button>
        </div>
        <p className="hint">
          Staged corpora often live at <span className="mono">/Volumes/Lexar/JarvisData/ai-mirror-data/</span>
        </p>
        {sources.length > 0 && (
          <ul className="source-list">
            {sources.map((source) => (
              <li key={source.source_id}>
                <span>{source.label}</span>
                <span className="mono">{source.source_id}</span>
              </li>
            ))}
          </ul>
        )}
        {summaryReady && (
          <p className="counts">
            {sessionCount.toLocaleString()} sessions, {eventCount.toLocaleString()} events on the desk.
          </p>
        )}
        <button type="button" className="btn primary" onClick={onEnter} disabled={sources.length === 0}>
          Open the desk
        </button>
      </div>
    </section>
  );
}
