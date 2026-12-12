"""Black-box acceptance and guardrail tests for brief_gen."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

APP_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = APP_ROOT / "src"
DATA_DIR = APP_ROOT / "data"

if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

from src.generator import (  # noqa: E402
    _build_llm_prompt,
    generate_brief_draft,
    load_sources,
    publish_brief,
    verify_citations,
)
from src.pii_guard import detect_pii, redact_pii  # noqa: E402


class TestBriefGen(unittest.TestCase):
    def setUp(self) -> None:
        self.source_files = sorted(DATA_DIR.glob("*.md"))
        self.assertTrue(self.source_files, "Expected synthetic markdown sources in data/")
        self.chunks, self.pii_report = load_sources(self.source_files)

    def test_imports_work_both_src_package_and_direct_sys_path(self) -> None:
        env_pkg = dict(os.environ, PYTHONPATH=str(APP_ROOT))
        res_pkg = subprocess.run(
            [sys.executable, "-c", "from src.generator import generate_brief_draft; from src.pii_guard import detect_pii"],
            cwd=str(APP_ROOT),
            env=env_pkg,
            capture_output=True,
            text=True,
        )
        self.assertEqual(res_pkg.returncode, 0, res_pkg.stderr)

        env_direct = dict(os.environ, PYTHONPATH=str(SRC_DIR))
        res_direct = subprocess.run(
            [sys.executable, "-c", "from generator import generate_brief_draft; from pii_guard import detect_pii"],
            cwd=str(SRC_DIR),
            env=env_direct,
            capture_output=True,
            text=True,
        )
        self.assertEqual(res_direct.returncode, 0, res_direct.stderr)

    def test_end_to_end_local_draft_and_abstention(self) -> None:
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "", "OPENAI_API_KEY": ""}, clear=False):
            draft = generate_brief_draft(
                self.chunks,
                self.pii_report,
                topic="Q3 Executive Brief",
                audience="Executive Leadership",
                mode="local",
            )
            self.assertFalse(draft.abstained)
            self.assertEqual(draft.invalid_citations, [])
            self.assertEqual(draft.uncited_claims, [])
            self.assertGreater(len(draft.citations_found), 0)
            self.assertFalse(detect_pii(draft.markdown))

            abstained = generate_brief_draft(
                self.chunks,
                self.pii_report,
                topic="Q1 2027 revenue forecast",
                audience="Board",
                mode="local",
            )
            self.assertTrue(abstained.abstained)
            self.assertEqual(abstained.invalid_citations, [])

    def test_pii_redaction_and_pre_llm_guard(self) -> None:
        raw = (
            "Contact: Ananya Verma\n"
            "Email: ananya.verma@example.edu\n"
            "Phone: +91-9876543210\n"
            "ID: STU-2026-0042\n"
            "Address: 42 Marine Drive Street\n"
        )
        cleaned, report = redact_pii(raw)
        self.assertGreaterEqual(report.total_redacted, 4)
        self.assertNotIn("ananya.verma@example.edu", cleaned)
        self.assertNotIn("9876543210", cleaned)
        self.assertNotIn("STU-2026-0042", cleaned)
        self.assertNotIn("Ananya Verma", cleaned)
        self.assertEqual(detect_pii(cleaned), [])

        with self.assertRaises(ValueError):
            _build_llm_prompt(self.chunks, topic="Email test@example.com", audience="Leadership")

        # Runtime topic PII is redacted by generate_brief_draft before prompt construction
        draft = generate_brief_draft(
            self.chunks,
            self.pii_report,
            topic="Cloud cost for alice@example.com and +91-9876543210",
            mode="local",
        )
        self.assertNotIn("alice@example.com", draft.topic)
        self.assertNotIn("9876543210", draft.topic)

    def test_llm_malformed_payload_falls_back_cleanly(self) -> None:
        bad_resp = mock.MagicMock()
        bad_resp.__enter__.return_value = bad_resp
        bad_resp.read.return_value = b"{not-valid-json"

        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "dummy-key", "OPENAI_API_KEY": ""}, clear=False):
            with mock.patch("urllib.request.urlopen", return_value=bad_resp):
                draft = generate_brief_draft(self.chunks, self.pii_report, topic="Q3 Executive Brief", mode="llm")
                self.assertIn("fallback", draft.mode_used)
                self.assertFalse(draft.abstained)

        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "", "OPENAI_API_KEY": "dummy-key"}, clear=False):
            with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("offline")):
                draft = generate_brief_draft(self.chunks, self.pii_report, topic="Q3 Executive Brief", mode="llm")
                self.assertIn("fallback", draft.mode_used)

    def test_verify_citations_and_hitl_publish_gate(self) -> None:
        draft = generate_brief_draft(self.chunks, self.pii_report, topic="Q3 Executive Brief", mode="local")
        bad_md = draft.markdown + "\n## Key Findings & Metrics\n- Fabricated claim [fake_doc.md#Missing]\n- Uncited line\n"
        found, invalid, uncited = verify_citations(bad_md, self.chunks)
        self.assertIn("[fake_doc.md#Missing]", found)
        self.assertIn("[fake_doc.md#Missing]", invalid)
        self.assertIn("Uncited line", uncited)

        with tempfile.TemporaryDirectory() as tmpdir:
            out_dir = Path(tmpdir) / "output"

            # Unapproved / blank reviewer must fail closed
            with self.assertRaises(PermissionError):
                publish_brief(draft, out_dir)

            draft.approved = True
            draft.approved_by = ""
            with self.assertRaises(PermissionError):
                publish_brief(draft, out_dir)

            # Invalid citation or residual PII must block publishing
            draft.approved_by = "R.K."
            draft_bad_cite = generate_brief_draft(self.chunks, self.pii_report, topic="Q3 Executive Brief", mode="local")
            draft_bad_cite.approved = True
            draft_bad_cite.approved_by = "R.K."
            draft_bad_cite.invalid_citations = ["[fake.md#None]"]
            with self.assertRaises(ValueError):
                publish_brief(draft_bad_cite, out_dir)

            draft_pii = generate_brief_draft(self.chunks, self.pii_report, topic="Q3 Executive Brief", mode="local")
            draft_pii.approved = True
            draft_pii.approved_by = "R.K."
            draft_pii.markdown += "\n- Contact leak@example.com [q3_metrics_report.md#Overview]\n"
            with self.assertRaises(ValueError):
                publish_brief(draft_pii, out_dir)

            self.assertFalse(out_dir.exists() and any(out_dir.iterdir()))

            # Valid approval auto-fills approved_at if omitted and writes inside temp dir
            draft.approved_at = None
            out_path = publish_brief(draft, out_dir)
            self.assertTrue(out_path.exists())
            content = out_path.read_text(encoding="utf-8")
            self.assertIn("APPROVED & PUBLISHED by R.K.", content)
            self.assertNotIn("at None", content)

    def test_cli_draft_only_and_eof_exit(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            out_dir = Path(tmpdir) / "output"
            res_draft = subprocess.run(
                [
                    sys.executable,
                    str(SRC_DIR / "app.py"),
                    "--topic",
                    "Q3 Executive Brief",
                    "--mode",
                    "local",
                    "--output-dir",
                    str(out_dir),
                    "--draft-only",
                ],
                cwd=str(APP_ROOT),
                capture_output=True,
                text=True,
            )
            self.assertEqual(res_draft.returncode, 0, res_draft.stderr)
            self.assertIn("Executive Summary", res_draft.stdout)
            self.assertFalse(out_dir.exists())

            res_eof = subprocess.run(
                [
                    sys.executable,
                    str(SRC_DIR / "app.py"),
                    "--topic",
                    "Q3 Executive Brief",
                    "--mode",
                    "local",
                    "--output-dir",
                    str(out_dir),
                ],
                cwd=str(APP_ROOT),
                input="",
                capture_output=True,
                text=True,
            )
            self.assertEqual(res_eof.returncode, 0, res_eof.stderr)
            self.assertNotIn("Traceback", res_eof.stderr)
            self.assertFalse(out_dir.exists())

    def test_ootb_unlabeled_name_redaction_and_non_pii_allowlist(self) -> None:
        text = (
            "Rohan Kulkarni flagged that CampusPulse running on PostgreSQL and Redis "
            "served Executive Leadership and Placement Funnel updates in Aug and Sep for Q3 and Q4."
        )
        cleaned, report = redact_pii(text)
        self.assertNotIn("Rohan Kulkarni", cleaned)
        self.assertIn("[REDACTED_NAME]", cleaned)
        self.assertGreaterEqual(report.counts.get("person_name", 0), 1)
        for allowed in (
            "CampusPulse",
            "PostgreSQL",
            "Redis",
            "Executive Leadership",
            "Placement Funnel",
            "Aug",
            "Sep",
            "Q3",
            "Q4",
        ):
            self.assertIn(allowed, cleaned)
        self.assertEqual(detect_pii(cleaned), [])

    def test_ootb_negation_exclusion_and_grounded_arithmetic(self) -> None:
        excluded_draft = generate_brief_draft(
            self.chunks,
            self.pii_report,
            topic="Q3 Executive Brief without outages or risks",
            mode="local",
        )
        self.assertFalse(excluded_draft.abstained)
        risk_lines = " ".join(excluded_draft.sections.get("Risks & Blockers", []))
        self.assertIn("Excluded by topic filter", risk_lines)
        self.assertNotIn("outages", excluded_draft.sections.get("Key Findings & Metrics", [""])[0].lower())

        arith_draft = generate_brief_draft(
            self.chunks,
            self.pii_report,
            topic="Calculate exact net cloud spend after subtracting 3 months of Redis savings from Q3 actuals",
            mode="local",
        )
        self.assertFalse(arith_draft.abstained)
        self.assertIn("$8,500", arith_draft.markdown)
        self.assertEqual(arith_draft.invalid_citations, [])

    def test_ootb_json_format_draft_and_hitl_publish(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            out_dir = Path(tmpdir) / "output"
            res_json = subprocess.run(
                [
                    sys.executable,
                    str(SRC_DIR / "app.py"),
                    "--topic",
                    "Q3 Executive Brief",
                    "--mode",
                    "local",
                    "--format",
                    "json",
                    "--output-dir",
                    str(out_dir),
                    "--draft-only",
                ],
                cwd=str(APP_ROOT),
                capture_output=True,
                text=True,
            )
            self.assertEqual(res_json.returncode, 0, res_json.stderr)
            payload = json.loads(res_json.stdout)
            self.assertEqual(payload["topic"], "Q3 Executive Brief")
            self.assertFalse(payload["approved"])
            self.assertGreater(len(payload["citations_found"]), 0)
            self.assertFalse(out_dir.exists())

            draft = generate_brief_draft(self.chunks, self.pii_report, topic="Q3 Executive Brief", mode="local")
            draft.approved = True
            draft.approved_by = "R.K."
            out_path = publish_brief(draft, out_dir, output_format="json")
            self.assertEqual(out_path.suffix, ".json")
            self.assertTrue(out_path.exists())
            published_payload = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertTrue(published_payload["approved"])
            self.assertEqual(published_payload["approved_by"], "R.K.")


if __name__ == "__main__":
    unittest.main()
