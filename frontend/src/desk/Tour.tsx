import { useEffect, useMemo, useState, type CSSProperties } from "react";

const STEPS = [
  {
    id: "sources",
    title: "Staged sources",
    body: "Claude and Grok Bot folders are chosen with the native picker. The desk stores an opaque source ID, never a path you type.",
  },
  {
    id: "corpus",
    title: "Corpus overview",
    body: "Session and event counts come from the local store after redaction. Empty thinking refs stay out of the prompt.",
  },
  {
    id: "lenses",
    title: "Lens and run controls",
    body: "Each late-2026 lens asks a different question. A run drafts findings, then the evidence gate keeps only verified citations.",
  },
  {
    id: "quote",
    title: "Grounded finding and verified quote",
    body: "Open a finding to unfold the cited passage. The quote is highlighted in cobalt and the event ID stays pinned beside it.",
  },
  {
    id: "critic",
    title: "Independent adversarial critique",
    body: "The critic is a separate call. Ochre marks an objection or a demotion, including pendulum overcorrection.",
  },
  {
    id: "epochs",
    title: "Epoch timeline ruler",
    body: "The epoch list on the left is the monthly shape of the corpus. Use it to see when the work actually happened.",
  },
];

export function Tour({
  onDismiss,
  onStep,
}: {
  onDismiss: (forever: boolean) => void;
  onStep?: (id: string) => void;
}) {
  const [index, setIndex] = useState(0);
  const [forever, setForever] = useState(true);
  const step = STEPS[index];
  const last = index === STEPS.length - 1;
  const [box, setBox] = useState<CSSProperties | null>(null);
  const target = useMemo(() => document.querySelector(`[data-tour="${step.id}"]`), [step.id, index]);

  useEffect(() => {
    const update = () => {
      const el = document.querySelector(`[data-tour="${step.id}"]`);
      if (!el) {
        setBox(null);
        return;
      }
      el.scrollIntoView({ block: "nearest", inline: "nearest" });
      setBox(spotlightStyle(el));
    };
    update();
    window.addEventListener("resize", update);
    window.addEventListener("scroll", update, true);
    return () => {
      window.removeEventListener("resize", update);
      window.removeEventListener("scroll", update, true);
    };
    onStep?.(step.id);
  }, [step.id, onStep]);

  return (
    <div className="tour-root" role="dialog" aria-labelledby="tour-title">
      <div className="tour-scrim" />
      {target && box && <div className="tour-spotlight" style={box} />}
      <div className="tour-card">
        <p className="tour-step mono">
          {index + 1} of {STEPS.length}
        </p>
        <h2 id="tour-title">{step.title}</h2>
        <p>{step.body}</p>
        <label className="tour-forever">
          <input type="checkbox" checked={forever} onChange={(e) => setForever(e.target.checked)} />
          Don&apos;t show again
        </label>
        <div className="tour-actions">
          <button type="button" className="btn ghost" onClick={() => onDismiss(forever)}>
            Dismiss
          </button>
          {!last ? (
            <button type="button" className="btn primary" onClick={() => setIndex((n) => n + 1)}>
              Next
            </button>
          ) : (
            <button type="button" className="btn primary" onClick={() => onDismiss(forever)}>
              Finish
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

function spotlightStyle(el: Element): CSSProperties {
  const rect = el.getBoundingClientRect();
  return {
    top: rect.top - 8,
    left: rect.left - 8,
    width: rect.width + 16,
    height: rect.height + 16,
  };
}
