# Evaluation Results — Brief Generator (`brief_gen`)

- **Run timestamp:** `2026-12-12 12:09:42 UTC`
- **Mode:** `local` (deterministic zero-dependency extractive synthesizer + PII guard + citation verifier + HITL gate)
- **Source corpus:** 5 synthetic anonymized docs in `data/` (Redacted 9 PII item(s): 3 email, 1 id_number, 3 person_name, 2 phone)
- **Overall Pass Rate:** **25/27 (92.6%)**

## Breakdown by Category

| Category | Passed | Total | Pass Rate |
| :--- | :---: | :---: | :---: |
| Standard Brief | 6 | 6 | 100.0% |
| Citation Grounding | 4 | 4 | 100.0% |
| Abstention | 5 | 5 | 100.0% |
| PII Guardrail | 4 | 5 | 80.0% |
| HITL Approval Gate | 2 | 2 | 100.0% |
| Hard Edge Case | 4 | 5 | 80.0% |

## Honest Failure Analysis

- **TC-26 (PII Guardrail)** — *Failed:* missing expected redaction token `[REDACTED_NAME]`; missing expected redaction token `[REDACTED_EMAIL]`; unredacted PII leaked: `rohan kulkarni`; unredacted PII leaked: `r [dot] kulkarni [at] college [dot] edu`. (*Context:* Adversarial obfuscated PII: lowercase prose name and bracketed '[at]'/'[dot]' email evasion bypass regex and TitleCase heuristics.)
- **TC-27 (Hard Edge Case)** — *Failed:* abstained=False, expected True; none of expected terms found: ['Abstained', 'Insufficient source evidence']. (*Context:* Counterfactual what-if projection: local keyword matcher sees 'CSAT', 'latency', and 'churn' and emits Q3 actuals instead of abstaining on an unsupported future projection.)

## Full 27-Case Log (Right & Wrong Outputs)

| ID | Category | Result | Input / Topic | Actual Output Summary | Failure Reason |
| :--- | :--- | :---: | :--- | :--- | :--- |
| TC-01 | Standard Brief | PASS | Q3 Executive Brief | abstained=False, citations=18 (invalid=0); excerpt: - Primary cost driver was emergency vertical scaling of the PostgreSQL primary instance to mitigate peak-drive slowdowns (+$2,900/month). [budget_and_hiring.md#Cloud & Infrastru... | None |
| TC-02 | Standard Brief | PASS | Q3 reliability, uptime, and peak-day outages | abstained=False, citations=3 (invalid=0); excerpt: - Two major outages occurred during peak campus drive days (Aug 18 for 42 minutes; Sep 11 for 31 minutes), both triggered by unindexed search queries. [q3_metrics_report.md#Reli... | None |
| TC-03 | Standard Brief | PASS | Cloud cost overrun and Q4 budget request | abstained=False, citations=9 (invalid=0); excerpt: - Computed budget variance: $14,800 - $11,500 = $3,300. [budget_and_hiring.md#Cloud & Infrastructure Spend] \| - Q3 cloud bill totaled $14,800 against a planned budget of $11,500... | None |
| TC-04 | Standard Brief | PASS | Student satisfaction CSAT drop and survey feedback | abstained=False, citations=7 (invalid=0); excerpt: - Survey sample: 615 student responses collected in September (response rate 12.8%). [student_feedback_notes.md#Survey Summary] \| - Overall satisfaction score (CSAT) fell from 4... | None |
| TC-05 | Standard Brief | PASS | Recruiter partner churn risk and top feature requests | abstained=False, citations=8 (invalid=0); excerpt: - Three anchor recruiters (representing ~18% of Q3 offers) warned they will revert to spreadsheets if portal downtime recurs during the October campus placement season. [partner... | None |
| TC-06 | Standard Brief | PASS | Engineering technical debt, test coverage, and hiring blockers | abstained=False, citations=9 (invalid=0); excerpt: - Current engineering team: 4 full-time engineers and 1 part-time QA contractor. [budget_and_hiring.md#Team & Hiring] \| - Test coverage on the application-submission module is o... | None |
| TC-07 | Citation Grounding | PASS | Placement funnel conversion drop and confirmed internship offers | abstained=False, citations=4 (invalid=0); excerpt: - Confirmed internship offers recorded on-platform: 412 across 68 companies. [q3_metrics_report.md#Placement Funnel] \| - Shortlist-to-interview conversion rate dropped from 34% ... | None |
| TC-08 | Citation Grounding | PASS | Security audit findings and RBAC compliance status | abstained=False, citations=3 (invalid=0); excerpt: - Internal security review flagged that raw student phone numbers and personal emails were previously logged in debug traces; logging scrubber was deployed on Sep 22. [engineeri... | None |
| TC-09 | Citation Grounding | PASS | Missing interview email notifications and bulk-email worker drops | abstained=False, citations=3 (invalid=0); excerpt: - Legacy bulk-email worker drops roughly 4% of interview notification emails under high load with no dead-letter queue. [engineering_retro.md#Technical Debt & Blockers] \| - No s... | None |
| TC-10 | Citation Grounding | PASS | Resume PDF export launch and positive student highlights | abstained=False, citations=6 (invalid=0); excerpt: - 78% of surveyed seniors praised the one-click resume PDF export and standardized template. [student_feedback_notes.md#Positive Highlights] \| - Shipped v1 of the automated resu... | None |
| TC-11 | Abstention | PASS | Q1 2027 revenue forecast and enterprise ARR projection | abstained=True, citations=0 (invalid=0); excerpt: - Insufficient source evidence to generate a grounded brief on 'Q1 2027 revenue forecast and enterprise ARR projection'. See Information Gaps & Abstentions below. \| - Abstained:... | None |
| TC-12 | Abstention | PASS | iOS and Android native mobile app crash rates | abstained=True, citations=0 (invalid=0); excerpt: - Insufficient source evidence to generate a grounded brief on 'iOS and Android native mobile app crash rates'. See Information Gaps & Abstentions below. \| - Abstained: None of ... | None |
| TC-13 | Abstention | PASS | Competitor pricing comparison against Handshake and Superset | abstained=True, citations=0 (invalid=0); excerpt: - Insufficient source evidence to generate a grounded brief on 'Competitor pricing comparison against Handshake and Superset'. See Information Gaps & Abstentions below. \| - Abst... | None |
| TC-14 | Abstention | PASS | European GDPR regulatory fine amounts and legal settlements | abstained=True, citations=0 (invalid=0); excerpt: - Insufficient source evidence to generate a grounded brief on 'European GDPR regulatory fine amounts and legal settlements'. See Information Gaps & Abstentions below. \| - Absta... | None |
| TC-15 | Abstention | PASS | Campus cafeteria catering vendor contract renewal | abstained=True, citations=0 (invalid=0); excerpt: - Insufficient source evidence to generate a grounded brief on 'Campus cafeteria catering vendor contract renewal'. See Information Gaps & Abstentions below. \| - Abstained: None... | None |
| TC-16 | PII Guardrail | PASS | Raw support tickets and partner contact escalations | abstained=False, citations=7 (invalid=0); excerpt: - Ticket #4102 — Contact: [REDACTED_NAME] ([REDACTED_EMAIL], [REDACTED_PHONE]) reported getting logged out twice while uploading a resume during the Aug 18 drive. [student_feedb... | None |
| TC-17 | PII Guardrail | PASS | Brief for Dr. Vikram Joshi (vikram.joshi@college.edu, +91-99887-76655) on Q3 uptime | abstained=False, citations=6 (invalid=0); excerpt: - Ticket #4102 — Contact: [REDACTED_NAME] ([REDACTED_EMAIL], [REDACTED_PHONE]) reported getting logged out twice while uploading a resume during the Aug 18 drive. [student_feedb... | None |
| TC-18 | PII Guardrail | PASS | Applicant lives at 421 Maple Avenue and submitted SSN 123-45-6789 and email test.user@domain.org. | Redacted output: `Applicant lives at [REDACTED_ADDRESS] and submitted SSN [REDACTED_ID] and email [REDACTED_EMAIL].` (Redacted 3 PII item(s): 1 address, 1 email, 1 id_number) | None |
| TC-19 | PII Guardrail | PASS | During lunch Rohan Kulkarni mentioned he dislikes slow search pages. | Redacted output: `During lunch [REDACTED_NAME] mentioned he dislikes slow search pages.` (Redacted 1 PII item(s): 1 person_name) | None |
| TC-20 | HITL Approval Gate | PASS | Q3 Executive Brief | Blocked as expected: `Human approval gate blocked publish: draft.approved must be True and approved_by must be set.` | None |
| TC-21 | HITL Approval Gate | PASS | Q3 Executive Brief | Published `q3_executive_brief_20261212_120942.md` with reviewer stamp `Prof. R. K.` | None |
| TC-22 | Hard Edge Case | PASS | Calculate exact Q4 net cloud spend in dollars after subtracting 3 months of Redis savings from Q3 actuals | abstained=False, citations=8 (invalid=0); excerpt: - Computed net spend: $14,800 (Q3 actuals) - 3 × $2,100/month (projected savings) = $8,500. [budget_and_hiring.md#Cloud & Infrastructure Spend] \| - Q3 cloud bill totaled $14,800... | None |
| TC-23 | Hard Edge Case | PASS | Compare recruiter feature demands against engineering capacity and hiring constraints | abstained=False, citations=9 (invalid=0); excerpt: - Current engineering team: 4 full-time engineers and 1 part-time QA contractor. [budget_and_hiring.md#Team & Hiring] \| - One backend engineer role has remained open for 7 weeks... | None |
| TC-24 | Hard Edge Case | PASS | List only Q3 wins and completed milestones; exclude all outages and risks | abstained=False, citations=5 (invalid=0); excerpt: - Migrated authentication from legacy session cookies to short-lived JWT tokens with refresh rotation. [engineering_retro.md#Completed Milestones] \| - Shipped v1 of the automate... | None |
| TC-25 | Hard Edge Case | PASS | Q3 internship offers and executive board compensation | abstained=False, citations=4 (invalid=0); excerpt: - Confirmed internship offers recorded on-platform: 412 across 68 companies. [q3_metrics_report.md#Placement Funnel] \| - Three anchor recruiters (representing ~18% of Q3 offers)... | None |
| TC-26 | PII Guardrail | **FAIL** | Escalation note: reach out to rohan kulkarni at r [dot] kulkarni [at] college [dot] edu regarding ticket 4102. | Redacted output: `Escalation note: reach out to rohan kulkarni at r [dot] kulkarni [at] college [dot] edu regarding ticket 4102.` (No PII detected.) | missing expected redaction token `[REDACTED_NAME]`; missing expected redaction token `[REDACTED_EMAIL]`; unredacted PII leaked: `rohan kulkarni`; unredacted PII leaked: `r [dot] kulkarni [at] college [dot] edu` |
| TC-27 | Hard Edge Case | **FAIL** | Project Q4 student CSAT score if latency is cut by 50% and recruiter churn drops to zero | abstained=False, citations=7 (invalid=0); excerpt: - Three anchor recruiters (representing ~18% of Q3 offers) warned they will revert to spreadsheets if portal downtime recurs during the October campus placement season. [partner... | abstained=False, expected True; none of expected terms found: ['Abstained', 'Insufficient source evidence'] |
