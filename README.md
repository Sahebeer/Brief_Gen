# Brief Generator (`brief_gen`)

A lean, guardrail-first **Executive Brief Generator** that converts scattered team notes and reports into a structured executive brief with **PII redaction before LLM calls**, **inline `[document#Section]` citations**, **abstention on unsupported topics**, and an **explicit human approval gate** before anything is published.

---

## 1. The Problem

Engineering, product, finance, and partnership leads maintain updates in separate docs (metrics reports, retros, support tickets, budget sheets, partner notes). Turning those raw notes into a crisp leadership brief takes hours—and naive LLM summarization introduces three real workplace risks:
1. **PII leakage:** Raw support tickets and escalation notes contain student/partner emails, phone numbers, names, and IDs that must never be sent to external LLM prompts.
2. **Unsupported hallucinations:** Generic summarizers invent metrics or answer questions not supported by source files.
3. **Unreviewed auto-publishing:** Sending an unverified AI draft straight to leadership damages trust.

**Who this helps:** Product managers, engineering leads, and operations coordinators preparing recurring executive briefs from multi-source internal notes.

---

## 2. The Approach

### Architecture (Zero-Bloat Python Standard Library)
- **`data/` (5 synthetic anonymized docs):** Realistic Q3 notes for a fictional student placement portal (*CampusPulse*): metrics, engineering retro, student feedback (containing synthetic PII to verify scrubbing), budget/hiring, and recruiter partner sync.
- **`src/pii_guard.py`:** Regex-based + context-aware heuristic PII scrubber that runs **before** synthesis or any LLM prompt construction. Redacts emails (`[REDACTED_EMAIL]`), phone numbers (`[REDACTED_PHONE]`), student/employee/SSN/PAN/Aadhaar IDs (`[REDACTED_ID]`), street addresses (`[REDACTED_ADDRESS]`), labeled/titled personal names, and unlabeled two-token `TitleCase` person names (`[REDACTED_NAME]`) while preserving domain entities via an explicit `NON_PERSON_ALLOWLIST` (`CampusPulse`, `PostgreSQL`, `Redis`, section headers, months, and quarter codes). Also exposes `detect_pii()` as a hard pre-LLM and pre-publish assertion.
- **`src/generator.py`:**
  - Parses source files into traceable `[filename#Section]` chunks.
  - Supports two modes: **`local`** (default, zero-dependency deterministic extractive synthesizer so anyone can run it with no API key) and **`llm`** (optional Gemini `gemini-2.0-flash` or OpenAI `gpt-4o-mini` via stdlib `urllib`, guarded by a hard PII check before the API call, with automatic local fallback on network/payload errors).
  - Supports **negation/exclusion phrase parsing** (`exclude ...`, `without ...`, `only ...`) to filter out excluded topics/risks, and **grounded deterministic metric arithmetic** for net-spend/variance queries citing the exact source chunks.
  - Outputs 5 fixed sections: **Executive Summary**, **Key Findings & Metrics**, **Risks & Blockers**, **Recommended Actions**, and **Information Gaps & Abstentions**, plus structured JSON serialization (`draft_to_json()`).
  - Runs `verify_citations()` to flag any fabricated `[doc#Section]` reference or uncited claim.
  - Enforces **Human-in-the-Loop (HITL)** in code: `publish_brief()` raises `PermissionError` unless `draft.approved` is `True` and a human reviewer name is recorded, and raises `ValueError` on residual PII or invalid citations.
- **`src/app.py`:** Interactive CLI implementing `Load -> Redact PII -> Generate Draft -> Verify Citations -> Human Review ([A]pprove / [E]dit / [R]eject) -> Publish` with `--format {md,json}` export support (HITL-gated before writing files).

### Quick Start
```bash
cd brief_gen

# 1. Generate a draft and walk through the interactive human approval gate
python3 src/app.py --topic "Q3 Executive Brief" --audience "Executive Leadership"

# 2. Generate a focused brief in draft-only mode (never publishes)
python3 src/app.py --topic "Cloud cost overrun and Q4 budget request" --draft-only

# 3. Export a structured JSON draft preview (still never publishes without HITL)
python3 src/app.py --topic "Q3 Executive Brief" --format json --draft-only

# 4. Run the 27-case automated evaluation suite
python3 eval/run_eval.py
```

To enable optional LLM synthesis, copy `.env.example` to `.env` and export `GEMINI_API_KEY` or `OPENAI_API_KEY` with `--mode llm`.

---

## 3. What Failed (Honest Limitations & Fixes)

### Fixed During Evaluation (Baseline `main` → `feat/out-of-the-box`)
- **Single-word abstention bypass (TC-12, TC-13, TC-15):** On our initial baseline run (**19/25 = 76.0%**), three unsupported queries failed to abstain because a single incidental word matched a source doc (`"mobile"`, `"against"`, `"campus"`). Adding query-term coverage thresholds (`>= 2` matched terms and `>= 30%` coverage for 4+ word queries) fixed all three and raised baseline `main` to **22/25 (88.0%)**.
- **Unlabeled `TitleCase` prose names (TC-19 — FIXED):** Added context-aware two-token `TitleCase` heuristic name detection paired with `NON_PERSON_ALLOWLIST` in `src/pii_guard.py`, redacting `"Rohan Kulkarni"` cleanly while preserving `CampusPulse`, `PostgreSQL`, `Redis`, section headers, and month/quarter tokens.
- **Grounded deterministic arithmetic (TC-22 — FIXED):** Added `_try_grounded_arithmetic()` in `src/generator.py` to compute net cloud spend (`$14,800 - 3 × $2,100/month = $8,500`) and budget variance with exact source citations.
- **Negation / exclusion parsing (TC-24 — FIXED):** Added `_parse_topic_filters()` to strip `exclude ...` / `without ...` clauses from positive scoring and suppress excluded topics/risks from synthesized sections.

### Remaining Known Failures (Documented Honestly in `eval/results.md`)
1. **Obfuscated / lowercase PII evasion (TC-26 — FAIL):** Adversarial lowercase prose names (`"rohan kulkarni"`) and bracket-obfuscated emails (`"r [dot] kulkarni [at] college [dot] edu"`) evade both regex email matching and `TitleCase` heuristics. Addressing this robustly requires lowercase NER / de-obfuscation normalization.
2. **Counterfactual "what-if" projections (TC-27 — FAIL):** When asked to *"Project Q4 student CSAT score if latency is cut by 50% and recruiter churn drops to zero"*, local keyword matching matches `"CSAT"`, `"latency"`, and `"churn"` and returns Q3 actuals instead of abstaining on the unsupported future projection.

---

## 4. How It Was Measured

We expanded the automated evaluation suite to **27 cases** ([`eval/test_set.json`](./eval/test_set.json)) executed by [`eval/run_eval.py`](./eval/run_eval.py) with full right/wrong outputs logged in [`eval/results.md`](./eval/results.md):

| Category | Passed | Total | Pass Rate | What Is Verified |
| :--- | :---: | :---: | :---: | :--- |
| Standard Brief | 6 | 6 | 100.0% | Grounded key metrics, risks, and actions across 5 docs |
| Citation Grounding | 4 | 4 | 100.0% | Exact `[doc#Section]` citations, 0 invalid citations |
| Abstention | 5 | 5 | 100.0% | Refuses unsupported topics (revenue forecast, mobile crashes, competitors, GDPR, catering) |
| PII Guardrail | 4 | 5 | 80.0% | Scrubs structured PII + `TitleCase` prose names (`TC-19`); fails on obfuscated lowercase evasion (`TC-26`) |
| HITL Approval Gate | 2 | 2 | 100.0% | Blocks unapproved publish (`PermissionError`); stamps approved publishes |
| Hard Edge Cases | 4 | 5 | 80.0% | Passes arithmetic (`TC-22`), tradeoffs (`TC-23`), negation (`TC-24`), partial gaps (`TC-25`); fails counterfactual projection (`TC-27`) |
| **Total** | **25** | **27** | **92.6%** | **0 invalid citations, 100% HITL & standard abstention pass rate** |
