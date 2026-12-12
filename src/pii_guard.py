"""PII redaction and verification guardrails run BEFORE any LLM call or synthesis."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Set, Tuple


# Explicit non-person phrases and domain/section/month/boilerplate tokens so
# heuristic TitleCase person-name detection does not corrupt legitimate entities.
NON_PERSON_ALLOWLIST: Set[str] = {
    "CampusPulse",
    "PostgreSQL",
    "Redis",
    "Executive Leadership",
    "Executive Brief",
    "Placement Funnel",
    "Positive Highlights",
    "Technical Debt",
    "Security & Compliance",
    "Cloud & Infrastructure",
    "Completed Milestones",
    "Survey Summary",
    "Active Usage",
    "Q4 Budget Request",
    "Raw Support Tickets",
    "Key Findings",
    "Recommended Actions",
    "Information Gaps",
    "Human Approval",
    "Target Audience",
    "Approval Metadata",
    "Verified Citations",
    "PII Guard",
    "Synthetic Data",
    "Marine Drive",
    "Maple Avenue",
    "Tier",
    "Aug",
    "Sep",
    "Q3",
    "Q4",
}

NON_PERSON_SINGLE_TOKENS: Set[str] = {
    # Months & days
    "jan", "january", "feb", "february", "mar", "march", "apr", "april", "may",
    "jun", "june", "jul", "july", "aug", "august", "sep", "sept", "september",
    "oct", "october", "nov", "november", "dec", "december",
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
    # Products, tech, acronyms, organizations
    "campuspulse", "postgresql", "redis", "python", "handshake", "superset",
    "github", "gemini", "openai", "european", "gdpr", "jwt", "rbac", "sla",
    "csat", "api", "csv", "pdf", "tier", "ios", "android", "ssn", "pan",
    # Domain / section / role / brief terms
    "executive", "brief", "leadership", "target", "audience", "status",
    "pending", "human", "approval", "approved", "published", "metadata",
    "verified", "citations", "citation", "guard", "mode", "key", "findings",
    "metrics", "risks", "risk", "blockers", "blocker", "recommended", "actions",
    "action", "information", "gaps", "abstentions", "abstention", "abstained",
    "insufficient", "partial", "budget", "staffing", "update", "synthetic",
    "data", "cloud", "infrastructure", "spend", "team", "hiring", "request",
    "requests", "engineering", "retrospective", "completed", "milestones",
    "milestone", "technical", "debt", "security", "compliance", "recruiter",
    "recruiters", "partner", "partners", "partnerships", "sync", "notes",
    "onboarding", "adoption", "top", "feature", "features", "churn", "platform",
    "report", "active", "usage", "placement", "placements", "funnel",
    "reliability", "performance", "student", "students", "feedback", "support",
    "survey", "summary", "raw", "tickets", "ticket", "examples", "positive",
    "highlights", "contains", "redaction", "testing", "overview", "department",
    "finance", "product", "manager", "lead", "dean", "officer", "marketing",
    "mobile", "strategy", "general", "counsel", "operations", "board",
    "company", "companies", "enterprise", "campus", "cafeteria", "catering",
    "vendor", "contract", "renewal", "native", "crash", "rates", "competitor",
    "pricing", "comparison", "regulatory", "legal", "settlements", "revenue",
    "forecast", "savings", "actuals", "category", "result", "output", "failure",
    "reason", "generator", "system", "draft", "review", "audit", "log",
    "section", "document", "source", "sources", "street", "avenue", "road",
    "lane", "drive", "boulevard", "court", "maple", "marine", "legacy",
    "primary", "secondary", "internal", "external", "automated", "monthly",
    "quarterly", "daily", "weekly", "annual", "overall", "average", "median",
    "total", "confirmed", "duplicate", "incomplete", "emergency", "vertical",
    "scaling", "moving", "adding", "requesting", "converting", "convert",
    "shipped", "migrated", "computed", "applied", "excluded", "net", "actual",
    # Common sentence-initial / function words to prevent false positives
    "during", "after", "before", "since", "while", "when", "where", "although",
    "however", "moreover", "furthermore", "therefore", "meanwhile", "instead",
    "without", "with", "from", "into", "under", "over", "between", "among",
    "through", "across", "against", "about", "above", "below", "behind",
    "despite", "except", "following", "including", "regarding", "unlike",
    "until", "upon", "within", "this", "that", "these", "those", "there",
    "here", "some", "many", "most", "more", "several", "both", "each", "every",
    "either", "neither", "such", "what", "which", "who", "whom", "whose",
    "please", "thank", "thanks", "hello", "dear", "note", "warning", "error",
    "blocked", "also", "only", "just", "even", "still", "already", "never",
    "always", "often", "sometimes", "usually", "once", "twice", "one", "two",
    "three", "four", "five", "six", "seven", "eight", "nine", "ten", "first",
    "second", "third", "last", "next", "new", "old", "good", "great", "best",
    "high", "low", "full", "part", "none", "all", "any", "list", "calculate",
    "compare", "project", "no", "on", "in", "at", "by", "for", "of", "to",
    "as", "if", "or", "and", "the", "an",
}

_NON_PERSON_PHRASES_LOWER: Set[str] = {p.lower() for p in NON_PERSON_ALLOWLIST}
_NON_PERSON_TOKENS_LOWER: Set[str] = (
    NON_PERSON_SINGLE_TOKENS
    | {tok.lower() for phrase in NON_PERSON_ALLOWLIST for tok in phrase.split() if "&" not in tok}
)

UNLABELED_NAME_PATTERN = re.compile(r"\b([A-Z][a-z]{1,20})\s+([A-Z][a-z]{1,20})\b")
_CITATION_SPAN_PATTERN = re.compile(r"\[[^\]]+#[^\]]+\]")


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


def _is_non_person_pair(first: str, second: str) -> bool:
    phrase = f"{first} {second}".lower()
    if phrase in _NON_PERSON_PHRASES_LOWER:
        return True
    if first.lower() in _NON_PERSON_TOKENS_LOWER or second.lower() in _NON_PERSON_TOKENS_LOWER:
        return True
    return False


def _find_unlabeled_name_spans(line: str) -> List[Tuple[int, int, str]]:
    """Find heuristic two-token TitleCase person names outside headings and citations."""
    if line.lstrip().startswith("#"):
        return []
    citation_spans = [(m.start(), m.end()) for m in _CITATION_SPAN_PATTERN.finditer(line)]
    hits: List[Tuple[int, int, str]] = []
    for match in UNLABELED_NAME_PATTERN.finditer(line):
        start, end = match.start(), match.end()
        if any(cs <= start and end <= ce for cs, ce in citation_spans):
            continue
        first, second = match.group(1), match.group(2)
        if _is_non_person_pair(first, second):
            continue
        hits.append((start, end, match.group(0)))
    return hits


def redact_pii(text: str) -> Tuple[str, RedactionReport]:
    """Scrub PII from text before sending to any prompt or downstream synthesizer."""
    report = RedactionReport()
    cleaned = text
    for label, pattern, placeholder in PII_PATTERNS:
        cleaned, count = pattern.subn(placeholder, cleaned)
        if count:
            report.counts[label] = report.counts.get(label, 0) + count

    # Context-aware heuristic pass for unlabeled two-token TitleCase person names.
    new_lines: List[str] = []
    unlabeled_count = 0
    for line in cleaned.splitlines(keepends=True):
        hits = _find_unlabeled_name_spans(line)
        if not hits:
            new_lines.append(line)
            continue
        parts: List[str] = []
        cursor = 0
        for start, end, _ in hits:
            parts.append(line[cursor:start])
            parts.append("[REDACTED_NAME]")
            cursor = end
            unlabeled_count += 1
        parts.append(line[cursor:])
        new_lines.append("".join(parts))

    if unlabeled_count:
        report.counts["person_name"] = report.counts.get("person_name", 0) + unlabeled_count
    return "".join(new_lines), report


def detect_pii(text: str) -> List[Tuple[str, str]]:
    """Return any remaining unredacted PII matches found in text."""
    findings: List[Tuple[str, str]] = []
    for label, pattern, _ in PII_PATTERNS:
        for match in pattern.finditer(text):
            findings.append((label, match.group(0)))
    for line in text.splitlines():
        for _, _, matched_name in _find_unlabeled_name_spans(line):
            findings.append(("person_name", matched_name))
    return findings
