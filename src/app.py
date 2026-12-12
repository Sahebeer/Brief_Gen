#!/usr/bin/env python3
"""Interactive CLI for the Executive Brief Generator with PII guard, citations, and HITL approval."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

# Allow running as `python3 src/app.py` from brief_gen/
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

try:
    from src.generator import (
        draft_to_json,
        generate_brief_draft,
        load_sources,
        publish_brief,
        verify_citations,
    )
    from src.pii_guard import detect_pii
except ImportError:
    from generator import (
        draft_to_json,
        generate_brief_draft,
        load_sources,
        publish_brief,
        verify_citations,
    )
    from pii_guard import detect_pii


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate a cited executive brief from source notes with PII redaction and human approval."
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=ROOT_DIR / "data",
        help="Directory containing source markdown/text files (default: data/).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT_DIR / "output",
        help="Directory where human-approved briefs are published (default: output/).",
    )
    parser.add_argument(
        "--topic",
        type=str,
        default="Q3 Executive Brief",
        help="Brief topic or focus question.",
    )
    parser.add_argument(
        "--audience",
        type=str,
        default="Executive Leadership",
        help="Target audience for the brief.",
    )
    parser.add_argument(
        "--mode",
        choices=["auto", "local", "llm"],
        default="auto",
        help="Generation backend: auto (uses LLM if key set, else local), local, or llm.",
    )
    parser.add_argument(
        "--format",
        choices=["md", "json"],
        default="md",
        help="Output format for draft preview and approved publish: md (default) or json.",
    )
    parser.add_argument(
        "--draft-only",
        action="store_true",
        help="Print the draft and exit without entering the publish approval gate.",
    )
    args = parser.parse_args()

    source_files = sorted(args.data_dir.glob("*.md")) + sorted(args.data_dir.glob("*.txt"))
    if not source_files:
        print(f"Error: No .md or .txt source files found in {args.data_dir}", file=sys.stderr)
        return 1

    chunks, pii_report = load_sources(source_files)
    draft = generate_brief_draft(
        chunks=chunks,
        pii_report=pii_report,
        topic=args.topic,
        audience=args.audience,
        mode=args.mode,
    )

    if args.format == "json" and args.draft_only:
        print(draft_to_json(draft), end="")
        return 0

    print("=" * 72)
    print("EXECUTIVE BRIEF GENERATOR — GUARDRAILS ACTIVE")
    print("=" * 72)
    print(f"Loaded {len(source_files)} source file(s): {', '.join(f.name for f in source_files)}")
    print(f"[PII Guard] {pii_report.summary()}")
    print(f"[Generator] Mode: {draft.mode_used} | Citations: {len(draft.citations_found)} | "
          f"Invalid: {len(draft.invalid_citations)} | Uncited claims: {len(draft.uncited_claims)} | "
          f"Abstained: {draft.abstained}")
    print("-" * 72)
    if args.format == "json":
        print(draft_to_json(draft), end="")
    else:
        print(draft.markdown)
    print("-" * 72)

    if args.draft_only:
        print("[Draft-Only Mode] Draft was NOT published. Human approval is required to publish.")
        return 0

    # Explicit Human-in-the-Loop (HITL) Approval Gate
    while True:
        try:
            choice = input(
                "HUMAN APPROVAL REQUIRED — [A]pprove & Publish | [E]dit Executive Summary | [R]eject & Discard: "
            ).strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("\nInput interrupted. Draft discarded; nothing was published.")
            return 0

        if choice in ("r", "reject"):
            print("Brief rejected and discarded. Nothing was published.")
            return 0

        if choice in ("e", "edit"):
            print("Enter replacement bullet for Executive Summary (include [doc#Section] citation):")
            try:
                new_bullet = input("> ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nInput interrupted. Draft discarded; nothing was published.")
                return 0
            if new_bullet.startswith("- "):
                new_bullet = new_bullet[2:].strip()
            if new_bullet:
                leaked = detect_pii(new_bullet)
                if leaked:
                    print(f"Blocked: Your edit contains unredacted PII ({leaked}). Please remove personal data.")
                    continue

                if "## Executive Summary\n" in draft.markdown:
                    candidate_md = draft.markdown.replace(
                        "## Executive Summary\n",
                        f"## Executive Summary\n- {new_bullet}\n",
                        1,
                    )
                else:
                    candidate_md = f"## Executive Summary\n- {new_bullet}\n\n{draft.markdown}"

                _, edit_invalid, edit_uncited = verify_citations(
                    f"## Executive Summary\n- {new_bullet}\n", chunks
                )
                citations_found, invalid_citations, uncited_claims = verify_citations(
                    candidate_md, chunks
                )
                if edit_invalid or invalid_citations:
                    bad = edit_invalid or invalid_citations
                    print(f"Blocked: Edit contains invalid citation(s): {bad}. Use an exact [doc#Section] from loaded sources.")
                    continue
                if edit_uncited or (not draft.abstained and uncited_claims):
                    print("Blocked: Executive Summary edit must include a valid [doc#Section] citation.")
                    continue

                draft.markdown = candidate_md
                draft.citations_found = citations_found
                draft.invalid_citations = invalid_citations
                draft.uncited_claims = [] if draft.abstained else uncited_claims
                print(
                    f"[Verifier] Citations: {len(draft.citations_found)} | "
                    f"Invalid: {len(draft.invalid_citations)} | Uncited claims: {len(draft.uncited_claims)}"
                )
                print("\nUpdated Draft:\n" + (draft_to_json(draft) if args.format == "json" else draft.markdown))
            continue

        if choice in ("a", "approve"):
            citations_found, invalid_citations, uncited_claims = verify_citations(
                draft.markdown, chunks
            )
            draft.citations_found = citations_found
            draft.invalid_citations = invalid_citations
            draft.uncited_claims = [] if draft.abstained else uncited_claims

            if draft.invalid_citations:
                print(f"Blocked: Cannot publish draft with invalid citation(s): {draft.invalid_citations}")
                continue
            if not draft.abstained and draft.uncited_claims:
                print(f"Blocked: Cannot publish draft with uncited claim(s): {draft.uncited_claims}")
                continue
            if detect_pii(draft.markdown):
                print("Blocked: Cannot publish draft containing unredacted PII.")
                continue

            try:
                reviewer = input("Enter reviewer name/initials for audit log: ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nInput interrupted. Draft discarded; nothing was published.")
                return 0
            if not reviewer:
                print("Reviewer name is required to approve and publish.")
                continue
            draft.approved = True
            draft.approved_by = reviewer
            draft.approved_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
            try:
                out_path = publish_brief(draft, args.output_dir, output_format=args.format)
            except (PermissionError, ValueError) as exc:
                print(f"Publish blocked: {exc}")
                continue
            print(f"Published approved brief to: {out_path}")
            return 0

        print("Please enter A, E, or R.")


if __name__ == "__main__":
    raise SystemExit(main())
