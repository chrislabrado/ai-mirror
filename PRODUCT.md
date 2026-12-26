# Evidence Desk (AI Mirror)

Assumptions below are taken from the explicit upgrade brief; no separate interview was run because the request already named the user, job, mechanism, stack, and constraints.

## Platform

adaptive — Electron desktop app wrapping a local-first React UI, with a loopback FastAPI sidecar.

## Audience

A single operator reviewing their own late-2026 agent transcripts (Claude Code, Grok Bot, and staged local corpora) on their own machine. The scene is a quiet desk: archival paper, dense evidence, no hosted account.

## Job

Read agent history as evidence. Publish findings only when a backend-verified quote cites a real `event_id`. Run an independent critic so the report stays candid, warm-neutral, and evidence-first.

## Mechanism

Deterministic quote verification against stored events, plus a separate adversarial critique pass. Sycophancy and pendulum overcorrection are structural non-options.

## Constraints

- Local-first. FastAPI binds to `127.0.0.1` only.
- Pre-store redaction of credentials and secret patterns.
- Renderer never receives arbitrary filesystem paths; Electron maps opaque `source_id`s.
- SQLite and settings live in Electron `userData`. Staged corpora are read in place.
- No finding publishes without a verified message / event ID.
- Model IDs come from config, never from hardcoded literals in application code.

## Stack

Electron + React 19 + Vite + FastAPI + SQLite. ChromaDB optional and lazy. Neo4j off the default first-run path.
