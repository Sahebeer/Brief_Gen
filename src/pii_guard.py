"""PII redaction and verification guardrails run BEFORE any LLM call or synthesis."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Tuple


@dataclass
class RedactionReport:
    counts: Dict[str, int] = field(default_factory=dict)

    @property
    def total_redacted(self) -> int:
        return sum(self.counts.values())

    def merge(self, other: "RedactionReport") -> None:
        for key, value in other.counts.items():
            self.counts[key] = self.counts.get(key, 0) + value

    def summary(self) -> str:
        if self.total_redacted == 0:
            return "No PII detected."
        parts = [f"{count} {label}" for label, count in sorted(self.counts.items()) if count > 0]
        return f"Redacted {self.total_redacted} PII item(s): " + ", ".join(parts)


# Ordered carefully so more specific patterns (emails, labeled names, phones, IDs) match cleanly.
PII_PATTERNS: List[Tuple[str, re.Pattern, str]] = [
    (
        "email",
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
        "[REDACTED_EMAIL]",
    ),
    (
        "phone",
        re.compile(
            r"(?<!\w)(?:\+?\d{1,3}[-.\s]?)?(?:\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}|\d{5}[-.\s]\d{5})(?!\w)"
        ),
        "[REDACTED_PHONE]",
    ),
    (
        "id_number",
        re.compile(
            r"\b(?:STU-\d{4}-\d{3,6}|EMP-\d{4}-\d{3,6}|\d{3}-\d{2}-\d{4}|[A-Z]{5}\d{4}[A-Z]|\d{4}\s\d{4}\s\d{4})\b"
        ),
        "[REDACTED_ID]",
    ),
    (
        "address",
        re.compile(
            r"\b\d{1,5}\s+[A-Z][a-zA-Z0-9.\s]{1,30}\s+(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Lane|Ln|Drive|Dr|Court|Ct)\b\.?"
        ),
        "[REDACTED_ADDRESS]",
    ),
    (
        "person_name",
        re.compile(
            r"(?<=Contact:\s)[A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,2}"
            r"|(?<=Contact escalation:\s)[A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,2}"
            r"|(?<=From:\s)[A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,2}"
            r"|(?<=Owner:\s)[A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,2}"
            r"|(?<=Name:\s)[A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,2}"
            r"|\b(?:Dr\.|Mr\.|Ms\.|Mrs\.)\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?"
        ),
        "[REDACTED_NAME]",
    ),
]


def redact_pii(text: str) -> Tuple[str, RedactionReport]:
    """Scrub PII from text before sending to any prompt or downstream synthesizer."""
    report = RedactionReport()
    cleaned = text
    for label, pattern, placeholder in PII_PATTERNS:
        cleaned, count = pattern.subn(placeholder, cleaned)
        if count:
            report.counts[label] = report.counts.get(label, 0) + count
    return cleaned, report


def detect_pii(text: str) -> List[Tuple[str, str]]:
    """Return any remaining unredacted PII matches found in text."""
    findings: List[Tuple[str, str]] = []
    for label, pattern, _ in PII_PATTERNS:
        for match in pattern.finditer(text):
            findings.append((label, match.group(0)))
    return findings
