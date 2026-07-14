# LangRecruit — Autonomous Recruitment Agent

An offline, fully-auditable AI recruitment agent built with **LangGraph**. It parses candidate résumés, scores them against a weighted rubric, checks interview availability, and proposes interviews — all while enforcing safety guardrails and logging every decision.

## Highlights
- **100% free & offline** — no API keys, no LLM calls. Deterministic rule-based parsing and scoring.
- **Plan-Act-Observe loop** — a LangGraph planner dynamically decides the next step (parse → score → availability → schedule) for each candidate.
- **Safety guardrails**:
  1. Step / iteration cap (`MAX_STEPS`)
  2. Human-in-the-loop gate (interview proposals stay `PENDING_APPROVAL`)
  3. Prompt-injection defense (detects & sanitizes malicious résumé instructions)
  4. Fairness check (only JD-relevant criteria; no protected attributes)
  5. Decision audit log (full trajectory with line-cited evidence)
- **Elegant Streamlit UI** — indigo & champagne "audit ledger" design with radial score dials, guardrail panels, and a replayable reasoning trajectory.

## Run it
```bash
pip install -r requirements.txt
streamlit run app.py
```

## Project structure
| File | Purpose |
|------|---------|
| `agent.py` | LangGraph orchestration (init → planner → parse/score/availability/schedule → summary) |
| `tools.py` | Résumé parsing, scoring, availability, interview proposal, injection detection |
| `data.py` | Job description, 3 sample candidates (one with a planted prompt injection), scoring rubric |
| `schemas.py` | Pydantic data models |
| `app.py` | Streamlit UI |

## Tests
```bash
python test_fairness_and_injection.py   # name-invariance + injection sanitization (2/2)
python test_full_agent.py               # end-to-end run
python test_quick.py                    # smoke checks