# `tickets/` — Atomic Tickets & Mandatory Self-Audit Handoff

> **Operating Mode**: Solo Antigravity Mode (Codex CLI retired). Antigravity owns all folders (`os-base/`, `shell-rust/`, `juno-bridge/`, `docs/`, `tickets/`).
> - **Gemini Neon (High)**: Plans architecture, authors `current_ticket.md` and `audit_request.md`, and signs off `audit_report.md`.
> - **Gemini Helium**: Executes scoped tickets in parallel, updates completed ticket checkboxes, and writes `handoff.md`.

## Files in This Folder
- `current_ticket.md`: Active atomic work ticket for the next implementation step (target files, acceptance checks, out-of-scope list).
- `audit_request.md`: Structured phase-end self-audit request for **Gemini Neon (High)** to verify diffs against `rules.md`.
- `audit_report.md`: Written by **Gemini Neon (High)** (`PASS` / `FAIL`) to unlock the Phase Gate Rule in `phase.md`.
- `handoff.md`: Concise implementation summary and validation output written by **Gemini Helium** when handing a completed phase/ticket to **Gemini Neon (High)** for audit.

## Gate Rule (`phase.md`)
Never start Phase `N+1` until **every** checkbox in Phase `N` is verified and signed off as `PASS` by **Gemini Neon (High)** in `tickets/audit_report.md`.
