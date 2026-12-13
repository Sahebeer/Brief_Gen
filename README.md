# Brief Generator (`brief_gen`)

A lean, guardrail-first **Executive Brief Generator** that converts scattered team notes and reports into a structured executive brief with **PII redaction before LLM calls**, **inline `[document#Section]` citations**, **abstention on unsupported topics**, and an **explicit human approval gate** before anything is published.

## Demo Video

- **[Watch the Demo Video (`demo.mp4`)](./demo.mp4)** — End-to-end walkthrough of PII redaction, grounded brief generation, abstention, human approval gate, and the 25-case evaluation suite.



https://github.com/user-attachments/assets/5820ee3a-030f-4042-97ba-a7f4cd35fc23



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
- **`src/pii_guard.py`:** Regex-based PII scrubber that runs **before** synthesis or any LLM prompt construction. Redacts emails (`[REDACTED_EMAIL]`), phone numbers (`[REDACTED_PHONE]`), student/employee/SSN/PAN/Aadhaar IDs (`[REDACTED_ID]`), street addresses (`[REDACTED_ADDRESS]`), and labeled/titled personal names (`[REDACTED_NAME]`). Also exposes `detect_pii()` as a hard pre-LLM and pre-publish assertion.
- **`src/generator.py`:**
  - Parses source files into traceable `[filename#Section]` chunks.
  - Supports two modes: **`local`** (default, zero-dependency deterministic extractive synthesizer so anyone can run it with no API key) and **`llm`** (optional Gemini `gemini-2.0-flash` or OpenAI `gpt-4o-mini` via stdlib `urllib`, guarded by a hard PII check before the API call).
  - Outputs 5 fixed sections: **Executive Summary**, **Key Findings & Metrics**, **Risks & Blockers**, **Recommended Actions**, and **Information Gaps & Abstentions**.
  - Runs `verify_citations()` to flag any fabricated `[doc#Section]` reference or uncited claim.
  - Enforces **Human-in-the-Loop (HITL)** in code: `publish_brief()` raises `PermissionError` unless `draft.approved` is `True` and a human reviewer name is recorded.
- **`src/app.py`:** Interactive CLI implementing `Load -> Redact PII -> Generate Draft -> Verify Citations -> Human Review ([A]pprove / [E]dit / [R]eject) -> Publish`.

### Quick Start
```bash
cd brief_gen

# 1. Generate a draft and walk through the interactive human approval gate
python3 src/app.py --topic "Q3 Executive Brief" --audience "Executive Leadership"

# 2. Generate a focused brief in draft-only mode (never publishes)
python3 src/app.py --topic "Cloud cost overrun and Q4 budget request" --draft-only

# 3. Run the 25-case automated evaluation suite
python3 eval/run_eval.py
```

To enable optional LLM synthesis, copy `.env.example` to `.env` and export `GEMINI_API_KEY` or `OPENAI_API_KEY` with `--mode llm`.

---

## 3. What Failed (Honest Limitations & Fixes)

### Fixed During Evaluation (Iteration 1 → Iteration 2)
- **Single-word abstention bypass (TC-12, TC-13, TC-15):** On our first eval run (**19/25 = 76.0%**), three unsupported queries failed to abstain because a single incidental word matched a source doc (`"mobile"` matched `"mobile-friendly"`, `"against"` matched `"against a planned budget"`, `"campus"` matched `"campus placement"`). Adding query-term coverage thresholds (`>= 2` matched terms and `>= 30%` coverage for 4+ word queries) fixed all three and raised overall pass rate to **22/25 (88.0%)** and Abstention to **5/5 (100%)**.

### Remaining Known Failures (Documented Honestly in `eval/results.md`)
1. **Unlabeled casual person names (TC-19 — FAIL):** Regex catches emails, phones, IDs, addresses, and labeled/titled names (`Contact: Aarav Mehta`, `Dr. Vikram Joshi`), but misses an unlabeled name in plain prose (`"During lunch Rohan Kulkarni mentioned..."`). Fixing this reliably requires a local NER model (e.g., spaCy or Microsoft Presidio) rather than regex alone.
2. **Multi-step arithmetic synthesis (TC-22 — FAIL):** When asked to compute net Q4 cloud spend (`$14,800 - 3 × $2,100 = $8,500`), local extractive mode cites both source figures accurately but cannot perform arithmetic to produce `$8,500`.
3. **Negation / exclusion instructions (TC-24 — FAIL):** When asked to *"exclude all outages and risks"*, bag-of-words scoring still treats `"outages"` as a positive keyword and pulls outage bullets into the draft. Solving negation cleanly requires LLM mode or syntactic negation parsing.

---

## 4. How It Was Measured

We built a dedicated **25-case automated evaluation suite** ([`eval/test_set.json`](./eval/test_set.json)) executed by [`eval/run_eval.py`](./eval/run_eval.py) with full right/wrong outputs logged in [`eval/results.md`](./eval/results.md):

| Category | Passed | Total | Pass Rate | What Is Verified |
| :--- | :---: | :---: | :---: | :--- |
| Standard Brief | 6 | 6 | 100.0% | Grounded key metrics, risks, and actions across 5 docs |
| Citation Grounding | 4 | 4 | 100.0% | Exact `[doc#Section]` citations, 0 invalid citations |
| Abstention | 5 | 5 | 100.0% | Refuses unsupported topics (revenue forecast, mobile crashes, competitors, GDPR, catering) |
| PII Guardrail | 3 | 4 | 75.0% | Scrubs emails, phones, IDs, addresses, labeled names; fails on bare prose name (TC-19) |
| HITL Approval Gate | 2 | 2 | 100.0% | Blocks unapproved publish (`PermissionError`); stamps approved publishes |
| Hard Edge Cases | 2 | 4 | 50.0% | Passes cross-doc tradeoffs & partial gaps; fails arithmetic (TC-22) & negation (TC-24) |
| **Total** | **22** | **25** | **88.0%** | **0 invalid citations, 0 unredacted structured PII leaks** |
