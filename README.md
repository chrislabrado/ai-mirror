# Evidence Desk (AI Mirror)

Local-first desktop app for reading your own late-2026 agent transcripts. AI Mirror still exists to structurally eliminate two failure modes: sycophancy and hallucination (a finding publishes only with a backend-verified quote citing a real event / message ID) and pendulum overcorrection (an independent critic pass whose register is candid, warm-neutral, and evidence-first).

> **Status:** v3 — Electron shell, loopback FastAPI sidecar, normalized event store, data-driven lenses.

## Epistemic contract

No finding publishes without a verified message ID. The evidence gate checks that the cited `event_id` exists and that the quote is a verbatim or normalized substring of that event. The critic is a separate LLM call and can demote a finding, including for pendulum overcorrection.

## Tomorrow-morning launch (Electron + staged Lexar corpora)

These steps assume the staged folders are already on the machine at `/Volumes/Lexar/JarvisData/ai-mirror-data/`.

1. Create the Python 3.12 virtualenv and install the backend:

```bash
cd backend
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
cd ..
```

2. Copy environment defaults and set the model IDs from your local config (the code reads models only from the environment):

```bash
cp .env.example .env
# edit LLM_PROVIDER and LLM_MODEL (and SCAFFOLD_MODEL / HARD_MODEL if fable mode is on)
```

3. Install Node dependencies and build the renderer plus Electron main process:

```bash
npm install
npm --prefix frontend install
npm run frontend:build
npm run electron:build
```

4. Launch the desktop app:

```bash
npm start
```

5. On the first-run sheet, choose the staged folders with the native pickers:

- `claude/` under `/Volumes/Lexar/JarvisData/ai-mirror-data/`
- `grokbot/` under `/Volumes/Lexar/JarvisData/ai-mirror-data/`

The renderer never sees those filesystem paths. Electron maps each picked folder to an opaque `source_id`, registers it with the loopback sidecar, and reads the corpus in place. SQLite and settings live in Electron `userData`.

6. After counts appear, open the desk. Use **Replay tour** in Settings if you want the six-step walkthrough again. **Don't show again** persists `tour.dismissed: true`.

The FastAPI sidecar binds only to `127.0.0.1`. If it crashes, Electron restarts it once, then shows a local recovery sheet.

## Web preview (optional)

```bash
cd backend && .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
# another shell:
cd frontend && npm run dev   # http://127.0.0.1:5173
```

Folder picking requires the Electron app. The web preview can read an already-registered corpus.

## Architecture

- **Core** — `backend/app/core/` holds the durable `Event` schema, `SourceAdapter` protocol, mandatory pre-store redactor, and idempotent streaming `EventStore`.
- **Adapters** — `claude_code_v2` (Dec 2026 `session-owner` logs and July 2026 headers) and `grokbot` (staged JSONL + `manifest.json`, plus legacy `{position, role, message}`).
- **Lenses** — YAML definitions in `backend/app/lenses/` for the ten late-2026 lenses. Every lens requires verified `event_id` citations.
- **Providers** — `claude_cli`, `grok_cli` (`grok -p --disable-web-search --no-plan --output-format plain`), `anthropic`, `openai`, `xai`, `ollama`. Model IDs come from config.
- **Analysis** — `EvidenceGate` then independent `CriticBackend`.
- **Desktop** — `electron/main.ts` with `contextIsolation`, no Node in the renderer, sandbox, strict CSP, and an allowlisted preload bridge.
- **UI** — Evidence Desk: archival paper, cobalt citations, ochre critic objections.

ChromaDB is optional and lazy (`CHROMA_ENABLED=true`). Neo4j is off the default first-run path (`NEO4J_ENABLED=true` to opt in). Empty signed `thinking` blobs are stored as `thinking_ref(empty=true)` and excluded from prompts and embeddings.

## Tests

Automated unit, integration, typecheck, and build tests only. Do not run the full mirror analysis pipeline on a user corpus as part of QA.

```bash
cd backend && .venv/bin/pytest
cd ../frontend && npx tsc --noEmit && npm run build
cd .. && npm run electron:check && npm run test:electron
```

## License

Personal use. Not for redistribution.
