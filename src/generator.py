"""Core Brief Generator with PII redaction, grounded citations, abstention, and HITL gate."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

try:
    from src.pii_guard import RedactionReport, detect_pii, redact_pii
except ImportError:
    from pii_guard import RedactionReport, detect_pii, redact_pii


STOPWORDS: Set[str] = {
    "a", "an", "and", "are", "as", "at", "be", "brief", "by", "can", "do",
    "executive", "for", "from", "generate", "give", "how", "in", "into", "is",
    "it", "me", "of", "on", "or", "our", "prepare", "q3", "report", "should",
    "show", "summarize", "summary", "that", "the", "their", "this", "to", "us",
    "was", "we", "what", "when", "where", "which", "who", "why", "with", "write",
    "about", "all", "against", "campuspulse", "create", "draft", "notes", "over", "update",
    "list", "only", "exclude", "excluding", "without", "except", "omit", "skip",
}

SYNONYMS: Dict[str, Set[str]] = {
    "cost": {"budget", "spend", "bill", "overrun", "cloud", "dollar", "save", "savings"},
    "budget": {"cost", "spend", "bill", "overrun", "request", "redis", "contractor"},
    "reliability": {"uptime", "outage", "outages", "downtime", "sla", "latency", "load", "slow", "timeouts"},
    "performance": {"latency", "load", "slow", "timeouts", "search", "indexes", "redis", "uptime"},
    "outage": {"outages", "downtime", "uptime", "sla", "peak", "unindexed"},
    "outages": {"outage", "downtime", "uptime", "sla", "peak", "unindexed"},
    "hiring": {"staffing", "team", "engineer", "contractor", "qa", "open", "finalists", "headcount"},
    "staffing": {"hiring", "team", "engineer", "contractor", "qa", "capacity"},
    "recruiter": {"recruiters", "partner", "partners", "onboarding", "churn", "anchor", "screening", "scheduling"},
    "churn": {"recruiter", "recruiters", "anchor", "spreadsheets", "downtime", "sla"},
    "student": {"students", "csat", "survey", "feedback", "satisfaction", "seniors", "ticket", "tickets"},
    "security": {"compliance", "rbac", "pii", "phone", "emails", "jwt", "auth", "scrubber", "audit"},
    "email": {"emails", "notification", "notifications", "alerts", "worker", "dead-letter"},
    "metrics": {"usage", "applications", "offers", "conversion", "funnel", "uptime", "csat"},
    "risks": {"risk", "blockers", "blocker", "debt", "outage", "outages", "overrun", "churn", "dropped", "missing"},
    "risk": {"risks", "blockers", "blocker", "debt", "outage", "outages", "overrun", "churn", "dropped", "missing"},
    "roadmap": {"q4", "actions", "request", "requests", "redis", "rbac", "onboarding", "deduplication"},
    "wins": {"completed", "milestones", "shipped", "highlights", "praised", "ahead", "saving", "positive", "migrated", "confirmed"},
    "win": {"completed", "milestones", "shipped", "highlights", "praised", "ahead", "saving", "positive", "migrated", "confirmed"},
    "milestone": {"milestones", "completed", "shipped", "migrated", "added"},
    "milestones": {"milestone", "completed", "shipped", "migrated", "added"},
}

RISK_KEYWORDS = {
    "outage", "outages", "downtime", "dropped", "degraded", "missing", "overrun",
    "churn", "warned", "blocker", "blockers", "debt", "drops", "hotfixes",
    "pending", "slow", "timeouts", "flagged", "complaint", "doubled", "open",
    "duplicate", "incomplete", "missed", "fell", "risk",
}

ACTION_KEYWORDS = {
    "requesting", "requested", "estimated", "projected", "targeted", "want",
    "approval", "convert", "adding", "moving", "save", "roadmap", "self-serve",
    "deduplication", "automated", "caching", "indexes", "rbac",
}

METRIC_PATTERN = re.compile(r"(?:\$[\d,]+|\b\d+(?:\.\d+)?%|\b\d{1,3}(?:,\d{3})+\b|\b\d+(?:\.\d+)?/\d+(?:\.\d+)?\b|\b\d+ms\b)")
CITATION_PATTERN = re.compile(r"\[([A-Za-z0-9_.-]+#[^\]]+)\]")


@dataclass
class SourceChunk:
    doc_name: str
    section: str
    items: List[str]

    @property
    def citation(self) -> str:
        return f"[{self.doc_name}#{self.section}]"


@dataclass
class BriefDraft:
    topic: str
    audience: str
    markdown: str
    sections: Dict[str, List[str]]
    citations_found: List[str]
    invalid_citations: List[str]
    uncited_claims: List[str]
    pii_report: RedactionReport
    abstained: bool
    mode_used: str
    approved: bool = False
    approved_by: Optional[str] = None
    approved_at: Optional[str] = None


def tokenize(text: str) -> Set[str]:
    tokens = set(re.findall(r"[a-z0-9]+", text.lower()))
    return {t for t in tokens if len(t) > 1 and t not in STOPWORDS}


def expand_tokens(tokens: Set[str]) -> Set[str]:
    expanded = set(tokens)
    for token in list(tokens):
        if token in SYNONYMS:
            expanded.update(SYNONYMS[token])
    return expanded


def load_sources(source_paths: List[Path]) -> Tuple[List[SourceChunk], RedactionReport]:
    """Load markdown/text files, scrub PII immediately, and split into citable section chunks."""
    chunks: List[SourceChunk] = []
    combined_report = RedactionReport()

    for path in sorted(source_paths):
        raw_text = path.read_text(encoding="utf-8")
        redacted_text, report = redact_pii(raw_text)
        combined_report.merge(report)

        current_section = "Overview"
        current_items: List[str] = []

        for raw_line in redacted_text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if line.startswith("## "):
                if current_items:
                    chunks.append(SourceChunk(path.name, current_section, current_items))
                current_section = line[3:].strip()
                current_items = []
            elif line.startswith("# "):
                continue
            else:
                cleaned_line = line[2:].strip() if line.startswith("- ") else line
                if cleaned_line:
                    current_items.append(cleaned_line)

        if current_items:
            chunks.append(SourceChunk(path.name, current_section, current_items))

    return chunks, combined_report


def is_general_overview_request(topic: str) -> bool:
    """Detect whether the user wants a full cross-doc executive brief vs a focused topic brief."""
    topic_tokens = tokenize(topic)
    if not topic_tokens:
        return True
    general_terms = {"overview", "overall", "full", "quarterly", "status", "leadership", "all"}
    return topic_tokens.issubset(general_terms)


def score_item(item: str, section: str, query_tokens: Set[str], expanded_tokens: Set[str]) -> float:
    item_tokens = tokenize(item) | tokenize(section)
    if not query_tokens:
        return 1.0
    exact_hits = len(query_tokens & item_tokens)
    expanded_hits = len((expanded_tokens - query_tokens) & item_tokens)
    return exact_hits * 2.0 + expanded_hits * 0.75


def _build_llm_prompt(chunks: List[SourceChunk], topic: str, audience: str) -> str:
    """Build a strict, PII-free prompt for optional LLM backends."""
    source_blocks = []
    for chunk in chunks:
        bullets = "\n".join(f"- {item}" for item in chunk.items)
        source_blocks.append(f"SOURCE {chunk.citation}:\n{bullets}")

    prompt = (
        f"You are an executive brief generator for {audience}.\n"
        f"Topic: {topic}\n\n"
        "STRICT RULES:\n"
        "1. Use ONLY the provided redacted sources below. Never invent facts or numbers.\n"
        "2. Every bullet MUST end with an inline citation in the exact format [filename#Section].\n"
        "3. If the sources do not contain information to answer the topic, explicitly state this under "
        "'## Information Gaps & Abstentions' and do NOT fabricate an answer.\n"
        "4. Output these exact Markdown headings:\n"
        "## Executive Summary\n"
        "## Key Findings & Metrics\n"
        "## Risks & Blockers\n"
        "## Recommended Actions\n"
        "## Information Gaps & Abstentions\n\n"
        "SOURCES:\n" + "\n\n".join(source_blocks)
    )
    # Hard safety invariant: never allow unredacted PII into an LLM prompt.
    leaked = detect_pii(prompt)
    if leaked:
        raise ValueError(f"Blocked LLM call: unredacted PII detected in prompt: {leaked}")
    return prompt


def _call_gemini(prompt: str, api_key: str) -> str:
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"gemini-2.0-flash:generateContent?key={api_key}"
    )
    payload = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    try:
        text = data["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError("Malformed Gemini response payload") from exc
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Empty Gemini response payload")
    return text


def _call_openai(prompt: str, api_key: str) -> str:
    url = "https://api.openai.com/v1/chat/completions"
    payload = json.dumps(
        {
            "model": "gpt-4o-mini",
            "temperature": 0.1,
            "messages": [{"role": "user", "content": prompt}],
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    try:
        text = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError("Malformed OpenAI response payload") from exc
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Empty OpenAI response payload")
    return text


def _detect_llm_abstention(markdown: str) -> bool:
    """Detect explicit abstention in LLM output without false positives on the word 'abstain'."""
    sections_text: Dict[str, List[str]] = {}
    substantive_bullets = 0
    current_heading = ""
    substantive_headings = {
        "key findings & metrics",
        "risks & blockers",
        "recommended actions",
    }
    for raw_line in markdown.splitlines():
        line = raw_line.strip()
        if line.startswith("## "):
            current_heading = line[3:].strip().lower()
            sections_text.setdefault(current_heading, [])
            continue
        if not line:
            continue
        sections_text.setdefault(current_heading, []).append(line)
        if current_heading in substantive_headings and line.startswith("- "):
            substantive_bullets += 1

    if substantive_bullets == 0:
        return True

    target_lines = (
        sections_text.get("executive summary", [])
        + sections_text.get("information gaps & abstentions", [])
    )
    joined = "\n".join(target_lines).lower()
    if "abstained:" in joined or "insufficient source evidence" in joined:
        return True
    return False


def _render_markdown(topic: str, audience: str, sections: Dict[str, List[str]]) -> str:
    lines = [
        f"# Executive Brief: {topic}",
        f"**Target Audience:** {audience}",
        "**Status:** DRAFT — Pending Human Approval",
        "",
    ]
    for heading, bullets in sections.items():
        lines.append(f"## {heading}")
        for bullet in bullets:
            lines.append(f"- {bullet}")
        lines.append("")
    return "\n".join(lines).strip() + "\n"


def verify_citations(markdown: str, chunks: List[SourceChunk]) -> Tuple[List[str], List[str], List[str]]:
    """Check that all citations exist in loaded sources and flag uncited substantive claims."""
    valid_set = {f"{c.doc_name}#{c.section}" for c in chunks}
    citations_found: List[str] = []
    invalid_citations: List[str] = []
    uncited_claims: List[str] = []

    current_heading = ""
    for raw_line in markdown.splitlines():
        line = raw_line.strip()
        if line.startswith("## "):
            current_heading = line[3:].strip()
            continue
        if not line.startswith("- "):
            continue

        matches = CITATION_PATTERN.findall(line)
        for m in matches:
            citations_found.append(f"[{m}]")
            if m not in valid_set:
                invalid_citations.append(f"[{m}]")

        # Abstention statements do not require a source citation.
        if current_heading != "Information Gaps & Abstentions" and not matches:
            uncited_claims.append(line[2:].strip())

    return citations_found, invalid_citations, uncited_claims


def _parse_topic_filters(topic: str) -> Tuple[str, Set[str], bool, bool]:
    """Extract exclusion/negation clauses and 'only' focus indicators from topic."""
    exclusion_pattern = re.compile(
        r"(?:[;,.]\s*)?\b(?:exclude|excluding|without|except|omit|skip)\s+([^;.,]+)",
        re.IGNORECASE,
    )
    excluded_phrases: List[str] = []
    for match in exclusion_pattern.finditer(topic):
        excluded_phrases.append(match.group(1).strip())

    positive_topic = exclusion_pattern.sub("", topic).strip(" ;,.")
    if not positive_topic:
        positive_topic = topic

    excluded_tokens: Set[str] = set()
    filler = {"all", "any", "the", "a", "an", "and", "or", "items", "issues", "mentions"}
    for phrase in excluded_phrases:
        raw_words = [
            w for w in re.findall(r"[a-z0-9]+", phrase.lower())
            if len(w) > 1 and w not in filler
        ]
        excluded_tokens.update(raw_words)
        excluded_tokens.update(expand_tokens(set(raw_words)))

    exclude_risks = bool(excluded_tokens & {"risk", "risks", "blocker", "blockers"})
    only_mode = bool(re.search(r"\bonly\b", positive_topic, re.IGNORECASE))
    return positive_topic, excluded_tokens, exclude_risks, only_mode


def _try_grounded_arithmetic(chunks: List[SourceChunk], topic: str) -> Optional[str]:
    """Perform deterministic, source-cited arithmetic for net-spend / delta queries."""
    lowered = topic.lower()
    arithmetic_cues = {"calculate", "exact", "net", "subtract", "subtracting", "minus", "difference", "overrun", "delta"}
    topic_words = set(re.findall(r"[a-z0-9]+", lowered))
    if not (topic_words & arithmetic_cues):
        return None
    if not (topic_words & {"spend", "cost", "budget", "savings", "save", "dollar", "dollars", "cloud", "actuals"}):
        return None

    actual_val: Optional[int] = None
    actual_chunk: Optional[SourceChunk] = None
    planned_val: Optional[int] = None
    planned_chunk: Optional[SourceChunk] = None
    monthly_savings_val: Optional[int] = None
    savings_chunk: Optional[SourceChunk] = None

    dollar_re = re.compile(r"\$([\d,]+)(?:\s*/\s*month)?")
    for chunk in chunks:
        for item in chunk.items:
            ilow = item.lower()
            if ("totaled" in ilow or "actual" in ilow) and ("cloud" in ilow or "bill" in ilow or "spend" in ilow):
                m = re.search(r"(?:totaled|actual[s]?)\s+\$([\d,]+)", ilow)
                if m:
                    actual_val = int(m.group(1).replace(",", ""))
                    actual_chunk = chunk
            if "planned" in ilow and "budget" in ilow:
                m = re.search(r"planned\s+budget\s+of\s+\$([\d,]+)", ilow)
                if m:
                    planned_val = int(m.group(1).replace(",", ""))
                    planned_chunk = chunk
            if ("save" in ilow or "saving" in ilow or "savings" in ilow) and "/month" in ilow:
                m = re.search(r"(?:save|savings?)\s+\$([\d,]+)\s*/\s*month", ilow)
                if m:
                    monthly_savings_val = int(m.group(1).replace(",", ""))
                    savings_chunk = chunk
            elif not monthly_savings_val and ("save" in ilow or "savings" in ilow):
                m = dollar_re.search(item)
                if m and "/month" in ilow:
                    monthly_savings_val = int(m.group(1).replace(",", ""))
                    savings_chunk = chunk

    months_match = re.search(r"\b(\d+)\s+months?\b", lowered)
    n_months = int(months_match.group(1)) if months_match else None

    if (
        n_months is not None
        and actual_val is not None
        and monthly_savings_val is not None
        and actual_chunk is not None
        and savings_chunk is not None
        and (topic_words & {"subtract", "subtracting", "minus", "net", "after"})
    ):
        net_spend = actual_val - (n_months * monthly_savings_val)
        citations = " ".join(dict.fromkeys([actual_chunk.citation, savings_chunk.citation]))
        return (
            f"Computed net spend: ${actual_val:,} (Q3 actuals) - {n_months} × "
            f"${monthly_savings_val:,}/month (projected savings) = ${net_spend:,}. {citations}"
        )

    if (
        actual_val is not None
        and planned_val is not None
        and actual_chunk is not None
        and planned_chunk is not None
        and (topic_words & {"difference", "overrun", "delta"})
    ):
        overrun = actual_val - planned_val
        citations = " ".join(dict.fromkeys([actual_chunk.citation, planned_chunk.citation]))
        return (
            f"Computed budget variance: ${actual_val:,} - ${planned_val:,} = ${overrun:,}. {citations}"
        )

    return None


def _generate_local_brief(
    chunks: List[SourceChunk], topic: str, audience: str
) -> Tuple[Dict[str, List[str]], bool]:
    """Deterministic zero-dependency extractive brief synthesizer with strict citations."""
    positive_topic, excluded_tokens, exclude_risks, _ = _parse_topic_filters(topic)
    general_mode = is_general_overview_request(positive_topic)
    query_tokens = tokenize(positive_topic)
    expanded_tokens = expand_tokens(query_tokens)

    def is_excluded(chunk: SourceChunk, item: str) -> bool:
        item_toks = tokenize(item) | tokenize(chunk.section)
        if excluded_tokens and (item_toks & excluded_tokens):
            return True
        if exclude_risks:
            if item_toks & RISK_KEYWORDS:
                return True
            if any(w in chunk.section.lower() for w in ("risk", "blocker", "debt", "churn")):
                return True
        return False

    scored: List[Tuple[float, SourceChunk, str]] = []
    for chunk in chunks:
        for item in chunk.items:
            if is_excluded(chunk, item):
                continue
            if general_mode:
                # Favor metrics, risks, and actions evenly across all docs.
                base = 1.0
                if METRIC_PATTERN.search(item):
                    base += 0.6
                if tokenize(item) & RISK_KEYWORDS:
                    base += 0.5
                if tokenize(item) & ACTION_KEYWORDS:
                    base += 0.4
                scored.append((base, chunk, item))
            else:
                sc = score_item(item, chunk.section, query_tokens, expanded_tokens)
                if sc > 0:
                    scored.append((sc, chunk, item))

    # Abstention check for focused queries with insufficient evidence in sources.
    max_score = max((s[0] for s in scored), default=0.0)
    matched_query_terms: Set[str] = set()
    for _, chunk, item in scored:
        item_toks = tokenize(item) | tokenize(chunk.section)
        for qt in query_tokens:
            if qt in item_toks or (SYNONYMS.get(qt, set()) & item_toks):
                matched_query_terms.add(qt)
    coverage = (len(matched_query_terms) / len(query_tokens)) if query_tokens else 1.0
    # Require strong match AND meaningful coverage of query terms so a single stray word
    # (e.g., "mobile" or "campus") does not suppress abstention on an unsupported topic.
    min_terms_needed = 2 if len(query_tokens) >= 3 else 1
    if not general_mode and (
        max_score < 1.5
        or len(matched_query_terms) < min_terms_needed
        or (len(query_tokens) >= 4 and coverage < 0.30)
    ):
        sections = {
            "Executive Summary": [
                f"Insufficient source evidence to generate a grounded brief on '{positive_topic}'. "
                "See Information Gaps & Abstentions below."
            ],
            "Key Findings & Metrics": [],
            "Risks & Blockers": [],
            "Recommended Actions": [],
            "Information Gaps & Abstentions": [
                f"Abstained: None of the provided source documents contain verified information about '{positive_topic}'. "
                "Please supply relevant source notes before drafting."
            ],
        }
        return sections, True

    # Sort descending by relevance score while preserving stable order.
    scored.sort(key=lambda x: x[0], reverse=True)

    # Filter out weak tail matches for focused queries.
    if not general_mode:
        cutoff = max(1.5, max_score * 0.45)
        relevant = [entry for entry in scored if entry[0] >= cutoff]
    else:
        relevant = scored

    findings: List[str] = []
    risks: List[str] = []
    actions: List[str] = []
    seen_items: Set[str] = set()

    def add_unique(target: List[str], item: str, citation: str, limit: int) -> bool:
        if item in seen_items or len(target) >= limit:
            return False
        seen_items.add(item)
        target.append(f"{item} {citation}")
        return True

    max_per_section = 5 if general_mode else 4

    computed_line = _try_grounded_arithmetic(chunks, positive_topic)
    if computed_line:
        findings.append(computed_line)

    for _, chunk, item in relevant:
        item_toks = tokenize(item) | tokenize(chunk.section)
        is_risk = bool(item_toks & RISK_KEYWORDS) or any(
            w in chunk.section.lower() for w in ("risk", "blocker", "debt", "churn")
        )
        is_action = bool(item_toks & ACTION_KEYWORDS) or any(
            w in chunk.section.lower() for w in ("request", "q4", "feature")
        )

        if is_action and not is_risk:
            add_unique(actions, item, chunk.citation, max_per_section)
        elif is_risk:
            if not exclude_risks:
                add_unique(risks, item, chunk.citation, max_per_section)
        else:
            add_unique(findings, item, chunk.citation, max_per_section)

    # Second pass: backfill any empty section from remaining relevant items where appropriate.
    for _, chunk, item in relevant:
        if len(findings) < 2:
            add_unique(findings, item, chunk.citation, 2)
        if len(actions) < 2 and (tokenize(item) & ACTION_KEYWORDS):
            add_unique(actions, item, chunk.citation, 2)

    # Executive Summary: pick top 1 from each non-empty bucket (up to 3 total) for cross-cutting synthesis.
    exec_summary: List[str] = []
    for bucket in (findings, risks, actions):
        if bucket and len(exec_summary) < 3:
            exec_summary.append(bucket[0])

    # Check if any specific query terms had zero direct hits across the sources (partial gap warning).
    all_source_tokens = set()
    for chunk in chunks:
        all_source_tokens |= tokenize(chunk.section)
        for item in chunk.items:
            all_source_tokens |= tokenize(item)

    gaps: List[str] = []
    if not general_mode:
        missing_terms = [
            t for t in sorted(query_tokens)
            if t not in all_source_tokens and not (SYNONYMS.get(t, set()) & all_source_tokens)
        ]
        if missing_terms:
            gaps.append(
                f"Partial gap: The source documents do not explicitly mention: {', '.join(missing_terms)}."
            )

    if excluded_tokens:
        gaps.append(
            "Applied topic exclusion filter; excluded categories were omitted from synthesis."
        )

    if not gaps:
        gaps.append(
            "No unsupported claims generated; all findings are bounded strictly to the loaded Q3 source documents."
        )

    risks_fallback = (
        ["Excluded by topic filter; omitted from synthesis."]
        if exclude_risks
        else ["No explicit risks or blockers matched this focus in the loaded sources."]
    )

    sections = {
        "Executive Summary": exec_summary,
        "Key Findings & Metrics": findings or ["No specific metrics matched this focus in the loaded sources."],
        "Risks & Blockers": risks or risks_fallback,
        "Recommended Actions": actions or ["No explicit action items matched this focus in the loaded sources."],
        "Information Gaps & Abstentions": gaps,
    }
    return sections, False


def generate_brief_draft(
    chunks: List[SourceChunk],
    pii_report: RedactionReport,
    topic: str = "Q3 Executive Brief",
    audience: str = "Executive Leadership",
    mode: str = "auto",
) -> BriefDraft:
    """Generate a structured, cited executive brief draft (never auto-published)."""
    # Also redact the user's topic/audience string before using it in prompts or output!
    clean_topic, topic_pii = redact_pii(topic)
    clean_audience, audience_pii = redact_pii(audience)
    combined_pii = RedactionReport(counts=dict(pii_report.counts))
    combined_pii.merge(topic_pii)
    combined_pii.merge(audience_pii)

    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    env_mode = os.getenv("BRIEF_GEN_MODE", "").strip().lower()
    effective_mode = env_mode if (mode == "auto" and env_mode in ("local", "llm")) else mode

    mode_used = "local"
    markdown = ""
    sections: Dict[str, List[str]] = {}
    abstained = False

    display_topic, _, _, _ = _parse_topic_filters(clean_topic)

    if effective_mode in ("auto", "llm") and (gemini_key or openai_key):
        prompt = _build_llm_prompt(chunks, clean_topic, clean_audience)
        try:
            if gemini_key:
                markdown = _call_gemini(prompt, gemini_key)
                mode_used = "llm:gemini-2.0-flash"
            else:
                markdown = _call_openai(prompt, openai_key)
                mode_used = "llm:gpt-4o-mini"
            abstained = _detect_llm_abstention(markdown)
        except (
            urllib.error.URLError,
            KeyError,
            TimeoutError,
            json.JSONDecodeError,
            IndexError,
            ValueError,
            OSError,
        ):
            # Graceful fallback to local deterministic mode if API call fails.
            sections, abstained = _generate_local_brief(chunks, clean_topic, clean_audience)
            markdown = _render_markdown(display_topic, clean_audience, sections)
            mode_used = "local (fallback)"
    else:
        # Still run prompt PII invariant check so guardrail is always active.
        _build_llm_prompt(chunks, clean_topic, clean_audience)
        sections, abstained = _generate_local_brief(chunks, clean_topic, clean_audience)
        markdown = _render_markdown(display_topic, clean_audience, sections)
        mode_used = "local"

    citations_found, invalid_citations, uncited_claims = verify_citations(markdown, chunks)

    # Note: In abstention mode, the single summary line explaining abstention isn't a factual claim.
    if abstained:
        uncited_claims = []

    return BriefDraft(
        topic=clean_topic,
        audience=clean_audience,
        markdown=markdown,
        sections=sections,
        citations_found=citations_found,
        invalid_citations=invalid_citations,
        uncited_claims=uncited_claims,
        pii_report=combined_pii,
        abstained=abstained,
        mode_used=mode_used,
        approved=False,
    )


def _parse_sections_from_markdown(markdown: str) -> Dict[str, List[str]]:
    parsed: Dict[str, List[str]] = {}
    current_heading = ""
    for raw_line in markdown.splitlines():
        line = raw_line.strip()
        if line.startswith("## "):
            current_heading = line[3:].strip()
            parsed.setdefault(current_heading, [])
        elif line.startswith("- ") and current_heading:
            parsed[current_heading].append(line[2:].strip())
    return parsed


def draft_to_json(draft: BriefDraft) -> str:
    """Serialize a BriefDraft to structured JSON for programmatic / --format json workflows."""
    sections = _parse_sections_from_markdown(draft.markdown) or draft.sections
    payload = {
        "topic": draft.topic,
        "audience": draft.audience,
        "mode_used": draft.mode_used,
        "abstained": draft.abstained,
        "approved": draft.approved,
        "approved_by": draft.approved_by,
        "approved_at": draft.approved_at,
        "sections": sections,
        "citations_found": draft.citations_found,
        "invalid_citations": draft.invalid_citations,
        "uncited_claims": draft.uncited_claims,
        "pii_guard": {
            "summary": draft.pii_report.summary(),
            "counts": draft.pii_report.counts,
        },
        "markdown": draft.markdown,
    }
    return json.dumps(payload, indent=2) + "\n"


def publish_brief(draft: BriefDraft, output_dir: Path, output_format: str = "md") -> Path:
    """Publish a brief ONLY after explicit human approval has been recorded on the draft."""
    if output_format not in ("md", "json"):
        raise ValueError(f"Unsupported output format '{output_format}'. Expected 'md' or 'json'.")

    if not draft.approved or not (draft.approved_by and draft.approved_by.strip()):
        raise PermissionError(
            "Human approval gate blocked publish: draft.approved must be True and approved_by must be set."
        )

    leaked = detect_pii(draft.markdown)
    if leaked:
        raise ValueError(f"Publish blocked: unredacted PII detected in draft: {leaked}")

    if draft.invalid_citations:
        raise ValueError(
            f"Publish blocked: invalid citation(s) detected in draft: {draft.invalid_citations}"
        )

    if not draft.approved_at:
        draft.approved_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    slug = re.sub(r"[^a-z0-9]+", "_", draft.topic.lower()).strip("_")[:40] or "executive_brief"

    published_md = draft.markdown.replace(
        "**Status:** DRAFT — Pending Human Approval",
        f"**Status:** APPROVED & PUBLISHED by {draft.approved_by} at {draft.approved_at}",
    )

    if output_format == "json":
        out_path = output_dir / f"{slug}_{timestamp}.json"
        published_draft = BriefDraft(
            topic=draft.topic,
            audience=draft.audience,
            markdown=published_md,
            sections=draft.sections,
            citations_found=draft.citations_found,
            invalid_citations=draft.invalid_citations,
            uncited_claims=draft.uncited_claims,
            pii_report=draft.pii_report,
            abstained=draft.abstained,
            mode_used=draft.mode_used,
            approved=draft.approved,
            approved_by=draft.approved_by,
            approved_at=draft.approved_at,
        )
        out_path.write_text(draft_to_json(published_draft), encoding="utf-8")
        return out_path

    out_path = output_dir / f"{slug}_{timestamp}.md"
    footer = (
        "\n---\n"
        f"**Approval Metadata:** Approved by `{draft.approved_by}` on `{draft.approved_at}` | "
        f"Mode: `{draft.mode_used}` | "
        f"PII Guard: `{draft.pii_report.summary()}` | "
        f"Verified Citations: `{len(draft.citations_found) - len(draft.invalid_citations)}/{len(draft.citations_found)}`\n"
    )
    out_path.write_text(published_md + footer, encoding="utf-8")
    return out_path
