# 2-Minute Demo Script — Brief Generator (`brief_gen`)

> **Format:** Plain-English screen recording (≤ 2 minutes) showing the terminal + generated files.

---

## 0:00 – 0:25 | The Problem (Show `data/` folder)
- **What to show:** Open `brief_gen/data/` showing the 5 separate Q3 notes (`q3_metrics_report.md`, `engineering_retro.md`, `student_feedback_notes.md`, `budget_and_hiring.md`, `partner_recruiter_sync.md`). Briefly open `student_feedback_notes.md` to point out the synthetic student email, phone number, and ID.
- **What to say:**
  > "Teams keep updates scattered across five different docs—metrics, engineering retros, support tickets, budget sheets, and partner notes. Turning these into an executive brief takes time, and pasting raw notes into an AI tool risks leaking personal data, inventing numbers, or sending an unreviewed draft to leadership. I built a lightweight Brief Generator that solves this with three built-in guardrails: PII scrubbing, inline citations, and mandatory human approval."

## 0:25 – 1:15 | Live Walkthrough (Run `src/app.py`)
- **What to run:**
  ```bash
  cd brief_gen
  python3 src/app.py --topic "Q3 Executive Brief" --audience "VP of Engineering"
  ```
- **What to point out on screen:**
  1. **PII Guard line:** `[PII Guard] Redacted 9 PII item(s): 3 email, 1 id_number, 3 person_name, 2 phone` — happens *before* synthesis or any LLM prompt.
  2. **Structured Brief + Inline Citations:** Every bullet ends with an exact `[filename#Section]` citation (e.g., `[q3_metrics_report.md#Reliability & Performance]`), and the verifier confirms `Invalid: 0`.
  3. **Human Approval Gate:** The app pauses at `HUMAN APPROVAL REQUIRED — [A]pprove & Publish | [E]dit | [R]eject`. Type `A`, enter your initials, and show the newly published file in `output/` with the reviewer stamp and metadata footer.
- **Quick JSON & Abstention Demo (optional 15s):**
  ```bash
  python3 src/app.py --topic "Calculate exact Q4 net cloud spend in dollars after subtracting 3 months of Redis savings from Q3 actuals" --format json --draft-only
  python3 src/app.py --topic "Q1 2027 revenue forecast" --draft-only
  ```
  > "With `--format json`, downstream pipelines get structured sections, citations, and PII counts without bypassing human approval. And when I ask for something not in the source notes—like a 2027 revenue forecast—it explicitly abstains instead of making up numbers."

## 1:15 – 2:00 | Honest Evaluation & What Failed (Run `eval/run_eval.py` & open `eval/results.md`)
- **What to run / show:** Run `python3 eval/run_eval.py`, then scroll through `eval/results.md`.
- **What to say:**
  > "To measure quality honestly, I built a 27-case automated test suite covering standard briefs, citation accuracy, abstention, PII redaction, and the human approval gate. On the baseline `main` branch it scored 22 out of 25 (88.0%). On this `feat/out-of-the-box` branch, adding allowlist-guarded `TitleCase` name redaction, grounded arithmetic, exclusion-clause filtering, and `--format json` fixed all three baseline failures (`TC-19`, `TC-22`, `TC-24`)—raising the score to 25 out of 27 (92.6%) with zero invalid citations.
  > I also added two harder adversarial cases that still fail honestly in local mode: lowercase/obfuscated PII like `rohan kulkarni` + `[at]`/`[dot]` (`TC-26`) and counterfactual 'what-if' projections (`TC-27`). Knowing exactly where the system breaks tells us what to upgrade next."
