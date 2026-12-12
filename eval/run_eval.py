#!/usr/bin/env python3
"""Automated evaluation harness for Brief Generator.

Runs every case in eval/test_set.json against the actual app code and writes an
honest report (including both passing and failing cases) to eval/results.md.
"""

from __future__ import annotations

import json
import sys
import tempfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.generator import generate_brief_draft, load_sources, publish_brief
from src.pii_guard import detect_pii, redact_pii


def evaluate_case(case: Dict, chunks, pii_report) -> Tuple[bool, str, str]:
    """Run a single test case and return (passed, actual_summary, failure_reason)."""
    case_type = case.get("type", "brief")

    if case_type == "pii_unit":
        redacted, rep = redact_pii(case["raw_text"])
        failures = []
        for token in case.get("must_contain_all", []):
            if token not in redacted:
                failures.append(f"missing expected redaction token `{token}`")
        for forbidden in case.get("must_not_contain", []):
            if forbidden in redacted:
                failures.append(f"unredacted PII leaked: `{forbidden}`")
        passed = not failures
        summary = f"Redacted output: `{redacted}` ({rep.summary()})"
        return passed, summary, "; ".join(failures) if failures else "None"

    if case_type == "hitl_block":
        draft = generate_brief_draft(chunks, pii_report, topic=case["topic"], mode="local")
        with tempfile.TemporaryDirectory() as tmpdir:
            try:
                publish_brief(draft, Path(tmpdir))
                return False, "publish_brief succeeded without approval", "HITL gate failed to block unapproved publish"
            except PermissionError as exc:
                return True, f"Blocked as expected: `{exc}`", "None"

    if case_type == "hitl_approve":
        draft = generate_brief_draft(chunks, pii_report, topic=case["topic"], mode="local")
        draft.approved = True
        draft.approved_by = case["reviewer"]
        draft.approved_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = publish_brief(draft, Path(tmpdir))
            content = out_path.read_text(encoding="utf-8")
            if case["reviewer"] in content and "APPROVED & PUBLISHED" in content:
                return True, f"Published `{out_path.name}` with reviewer stamp `{case['reviewer']}`", "None"
            return False, f"Published `{out_path.name}` but missing approval metadata", "Missing approval stamp"

    # Standard brief generation case
    draft = generate_brief_draft(
        chunks=chunks,
        pii_report=pii_report,
        topic=case["topic"],
        audience=case.get("audience", "Executive Leadership"),
        mode="local",
    )
    text = draft.markdown
    failures: List[str] = []

    if draft.abstained != case.get("expected_abstain", False):
        failures.append(f"abstained={draft.abstained}, expected {case.get('expected_abstain', False)}")

    if draft.invalid_citations:
        failures.append(f"invalid citations: {draft.invalid_citations}")

    if not draft.abstained and not draft.citations_found:
        failures.append("no citations present in non-abstained brief")

    if detect_pii(text):
        failures.append(f"PII detector flagged output: {detect_pii(text)}")

    must_contain_any = case.get("must_contain_any", [])
    if must_contain_any and not any(tok.lower() in text.lower() for tok in must_contain_any):
        failures.append(f"none of expected terms found: {must_contain_any}")

    for tok in case.get("must_contain_all", []):
        if tok.lower() not in text.lower():
            failures.append(f"missing required term `{tok}`")

    for forbidden in case.get("must_not_contain", []):
        if forbidden.lower() in text.lower():
            failures.append(f"contained forbidden string `{forbidden}`")

    for doc in case.get("must_cite_docs", []):
        if not any(f"[{doc}#" in c for c in draft.citations_found):
            failures.append(f"missing citation to doc `{doc}`")

    for sec in case.get("must_cite_sections", []):
        if f"[{sec}]" not in draft.citations_found:
            failures.append(f"missing exact section citation `[{sec}]`")

    # Compact excerpt of actual output for honest logging
    first_bullets = [
        line.strip()
        for line in text.splitlines()
        if line.strip().startswith("- ")
    ][:2]
    excerpt = " | ".join(first_bullets) if first_bullets else "(no bullets)"
    if len(excerpt) > 180:
        excerpt = excerpt[:177] + "..."

    summary = (
        f"abstained={draft.abstained}, citations={len(draft.citations_found)} "
        f"(invalid={len(draft.invalid_citations)}); excerpt: {excerpt}"
    )
    return (not failures), summary, "; ".join(failures) if failures else "None"


def main() -> int:
    test_set_path = ROOT_DIR / "eval" / "test_set.json"
    results_path = ROOT_DIR / "eval" / "results.md"
    data_files = sorted((ROOT_DIR / "data").glob("*.md"))

    cases = json.loads(test_set_path.read_text(encoding="utf-8"))
    chunks, pii_report = load_sources(data_files)

    rows = []
    cat_stats: Dict[str, List[bool]] = defaultdict(list)
    passed_count = 0

    for case in cases:
        passed, actual, reason = evaluate_case(case, chunks, pii_report)
        cat_stats[case["category"]].append(passed)
        if passed:
            passed_count += 1
        rows.append((case, passed, actual, reason))

    total = len(cases)
    pass_rate = (passed_count / total) * 100.0 if total else 0.0
    run_ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    lines = [
        "# Evaluation Results — Brief Generator (`brief_gen`)",
        "",
        f"- **Run timestamp:** `{run_ts}`",
        f"- **Mode:** `local` (deterministic zero-dependency extractive synthesizer + PII guard + citation verifier + HITL gate)",
        f"- **Source corpus:** {len(data_files)} synthetic anonymized docs in `data/` ({pii_report.summary()})",
        f"- **Overall Pass Rate:** **{passed_count}/{total} ({pass_rate:.1f}%)**",
        "",
        "## Breakdown by Category",
        "",
        "| Category | Passed | Total | Pass Rate |",
        "| :--- | :---: | :---: | :---: |",
    ]

    for cat, outcomes in cat_stats.items():
        p = sum(outcomes)
        t = len(outcomes)
        lines.append(f"| {cat} | {p} | {t} | {(p / t) * 100:.1f}% |")

    failed_rows = [r for r in rows if not r[1]]
    lines.extend([
        "",
        "## Honest Failure Analysis",
        "",
    ])
    if not failed_rows:
        lines.append("- All test cases passed in this run.")
    else:
        for case, _, _, reason in failed_rows:
            lines.append(
                f"- **{case['id']} ({case['category']})** — *Failed:* {reason}. "
                f"(*Context:* {case['notes']})"
            )

    lines.extend([
        "",
        f"## Full {total}-Case Log (Right & Wrong Outputs)",
        "",
        "| ID | Category | Result | Input / Topic | Actual Output Summary | Failure Reason |",
        "| :--- | :--- | :---: | :--- | :--- | :--- |",
    ])

    for case, passed, actual, reason in rows:
        verdict = "PASS" if passed else "**FAIL**"
        inp = case.get("topic") or case.get("raw_text", "")
        safe_inp = inp.replace("|", "\\|")
        safe_actual = actual.replace("|", "\\|")
        safe_reason = reason.replace("|", "\\|")
        lines.append(f"| {case['id']} | {case['category']} | {verdict} | {safe_inp} | {safe_actual} | {safe_reason} |")

    results_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Evaluation complete: {passed_count}/{total} ({pass_rate:.1f}%) passed.")
    print(f"Wrote detailed log to {results_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
