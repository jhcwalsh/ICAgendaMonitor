from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import csv
import hashlib
import json
import re
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from .models import AgendaItem, TrackedSource
from .storage import Repository
from .summarizer import extract_text_from_response, summarize_agenda_text


USER_AGENT = "ic-monitor-agent/0.4 (+agenda discovery)"
AGENDA_HINTS = {
    "agenda": 7,
    "meeting": 3,
    "meetings": 3,
    "committee": 4,
    "board": 3,
    "trustee": 3,
    "trustees": 3,
    "investment": 4,
    "materials": 3,
    "packet": 4,
    "notice": 2,
    "governance": 2,
}
NEGATIVE_HINTS = {
    "minutes": -2,
    "video": -3,
    "recording": -3,
    "policy": -2,
    "benefit": -4,
    "benefits": -4,
    "member": -4,
    "retiree": -4,
    "forms": -3,
}
MONTH_HINTS = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}


@dataclass(slots=True)
class CheckedDocument:
    final_url: str
    status_code: int | None
    content_type: str
    text: str
    content_hash: str | None
    error: str | None = None


@dataclass(slots=True)
class CandidateLink:
    url: str
    title: str
    score: int
    depth: int


@dataclass(frozen=True, slots=True)
class SourceRule:
    entry_url: str | None = None
    required_terms: tuple[str, ...] = ()
    preferred_terms: tuple[str, ...] = ()
    excluded_terms: tuple[str, ...] = ()
    min_score: int = 1
    strict: bool = False


SOURCE_RULES: dict[str, SourceRule] = {
    "California PERF": SourceRule(
        entry_url="https://www.calpers.ca.gov/about/board/board-meetings",
        required_terms=("investment", "agenda"),
        preferred_terms=("/documents/", "investment", "agenda-item"),
        excluded_terms=("board governance", "performance, compensation", "risk & audit"),
    ),
    "Texas Teachers": SourceRule(
        entry_url="https://www.trs.texas.gov/about/trustees/board-meetings/",
        required_terms=("board", "meeting"),
        preferred_terms=("board-meeting", "/about/trustees/board-meetings/"),
        excluded_terms=("pension benefits",),
        min_score=14,
        strict=True,
    ),
    "Wisconsin RS": SourceRule(
        entry_url="https://etf.wi.gov/about-etf/governing-boards/retirement-boards-meeting-agendas-and-materials",
        required_terms=("agenda",),
        preferred_terms=("materials", "agenda"),
    ),
    "Virginia RS": SourceRule(
        entry_url="https://www.varetire.org/about/board/meetings/",
        required_terms=("agenda",),
        preferred_terms=("/media/members/pdf/board/agendas/", "meeting materials"),
        excluded_terms=("investments",),
    ),
    "Pennsylvania School Employees": SourceRule(
        entry_url="https://www.pa.gov/agencies/psers/board-of-trustees/board-of-trustees-meetings",
        required_terms=("agenda",),
        preferred_terms=("/agendas/", "public agenda"),
        excluded_terms=("minutes", "investment options"),
    ),
    "North Carolina Teachers and State Employees": SourceRule(
        entry_url="https://www.myncretirement.gov/governance/boards-trustees-and-committees/tsers-lgers-boards-trustees",
        required_terms=("board",),
        preferred_terms=("tsers", "lgers", "agenda", "meeting"),
        excluded_terms=("supplemental",),
    ),
    "Oregon PERS": SourceRule(
        entry_url="https://www.oregon.gov/pers/pages/board/pers-board-information.aspx",
        required_terms=("board",),
        preferred_terms=("meeting-packet", "board-meeting", "packet.pdf"),
        excluded_terms=("archives",),
    ),
    "Illinois Municipal": SourceRule(
        entry_url="https://www.imrf.org/en/publications-and-archive/prior-year-board-meetings/2025",
        required_terms=("investment", "agenda"),
        preferred_terms=("investment-committee", "/board-meetings/2025/", "agenda"),
        excluded_terms=("minutes",),
    ),
    "Illinois Teachers": SourceRule(
        entry_url="https://www.trsil.org/trustees/board-of-trustees-meeting",
        required_terms=("meeting",),
        preferred_terms=("investment", "agenda", "meeting materials"),
        excluded_terms=("minutes",),
    ),
    "Los Angeles (CA) ERS": SourceRule(
        entry_url="https://www.lacers.org/agendas-and-minutes",
        required_terms=("investment",),
        preferred_terms=("investment committee", "agenda", "combined.pdf"),
        excluded_terms=("minutes",),
    ),
    "Connecticut SERS": SourceRule(
        entry_url="https://osc.ct.gov/retirement/",
        required_terms=("agenda",),
        preferred_terms=("agenda", "/wp-content/uploads/", "meeting"),
        excluded_terms=("minutes",),
    ),
    "Florida RS": SourceRule(
        entry_url="https://www.myfrs.com/InvestmentFundTabs.htm",
        required_terms=("agenda",),
        preferred_terms=("board", "committee", "agenda"),
        excluded_terms=("default investment fund notice", "policy statement", "brochure"),
        min_score=14,
        strict=True,
    ),
    "Indiana PERF": SourceRule(
        entry_url="https://www.in.gov/inprs/about-us/board-of-trustees/",
        required_terms=("agenda",),
        preferred_terms=("agenda", "meeting"),
        excluded_terms=("minutes", "manual", "policy statement"),
        min_score=14,
        strict=True,
    ),
}


def seed_tracked_sources(csv_path: str | Path, db_path: str | Path) -> dict:
    repo = Repository(db_path)
    inserted = 0

    with Path(csv_path).open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            if row.get("validated") != "True":
                continue
            source_name = row.get("plan_name", "").strip()
            agenda_url = row.get("agenda_url", "").strip()
            source_website = row.get("source_website", "").strip() or None
            if not source_name or not agenda_url:
                continue
            repo.upsert_tracked_source(source_name, agenda_url, source_website)
            item = AgendaItem(
                source_name=source_name,
                title=source_name,
                url=agenda_url,
                meeting_date=None,
                discovered_at=datetime.now(UTC),
            )
            if repo.insert_new_agendas([item]):
                inserted += 1

    return {
        "tracked_sources": len(repo.list_tracked_sources(active_only=False)),
        "agendas_inserted": inserted,
    }



def check_tracked_sources(db_path: str | Path, output_path: str | Path | None = None) -> dict:
    repo = Repository(db_path)
    tracked_sources = repo.list_tracked_sources()
    changed_sources = []
    errors = 0

    for tracked in tracked_sources:
        checked_at = datetime.now(UTC)
        result = _fetch_checked_document(tracked)
        changed = bool(result.content_hash and result.content_hash != tracked.last_content_hash)
        summary_bullets: list[str] | None = None

        if result.error:
            errors += 1
        elif changed and result.text.strip():
            item = AgendaItem(
                source_name=tracked.source_name,
                title=tracked.source_name,
                url=result.final_url,
                meeting_date=None,
                discovered_at=checked_at,
            )
            summary = summarize_agenda_text(item, result.text)
            repo.save_summary(summary)
            repo.insert_new_agendas([item])
            summary_bullets = summary.summary_bullets
            changed_sources.append(
                {
                    "source_name": tracked.source_name,
                    "url": result.final_url,
                    "checked_at": checked_at.isoformat(),
                    "summary_bullets": summary.summary_bullets,
                }
            )

        repo.record_tracked_check(
            tracked_source_id=tracked.id,
            checked_at=checked_at,
            final_url=result.final_url,
            status_code=result.status_code,
            content_type=result.content_type,
            content_hash=result.content_hash,
            changed=changed,
            error=result.error,
            summary_bullets=summary_bullets,
        )
        repo.update_tracked_source_state(
            tracked_source_id=tracked.id,
            checked_at=checked_at,
            status_code=result.status_code,
            content_hash=result.content_hash,
            error=result.error,
        )

    if output_path:
        output_file = Path(output_path)
        output_file.parent.mkdir(parents=True, exist_ok=True)
        output_file.write_text(json.dumps(changed_sources, indent=2), encoding="utf-8")

    return {
        "tracked_sources": len(tracked_sources),
        "changes_detected": len(changed_sources),
        "errors": errors,
    }



def watch_tracked_sources(
    db_path: str | Path,
    output_path: str | Path | None,
    interval_minutes: int,
) -> None:
    while True:
        stats = check_tracked_sources(db_path, output_path)
        print("Check completed.")
        print(f"Tracked sources: {stats['tracked_sources']}")
        print(f"Changes detected: {stats['changes_detected']}")
        print(f"Errors: {stats['errors']}")
        time.sleep(max(interval_minutes, 1) * 60)



def _fetch_checked_document(tracked: TrackedSource, timeout: int = 30) -> CheckedDocument:
    rule = SOURCE_RULES.get(tracked.source_name)
    entry_url = _select_entry_url(tracked)
    initial = _request_url(entry_url, timeout)
    if initial.error:
        return initial

    if _is_document_url(initial.final_url, initial.content_type):
        return _download_document(initial.final_url, timeout)

    if not initial.text:
        return _finalize_html_document(initial)

    best_candidate = _discover_latest_agenda(tracked.source_name, initial.final_url, initial.text, timeout)
    if best_candidate is None:
        if rule and rule.strict:
            return CheckedDocument(
                final_url=initial.final_url,
                status_code=initial.status_code,
                content_type=initial.content_type,
                text="",
                content_hash=None,
                error="No agenda candidate found on board page.",
            )
        return _finalize_html_document(initial)

    if _is_document_url(best_candidate.url, ""):
        return _download_document(best_candidate.url, timeout)

    candidate_response = _request_url(best_candidate.url, timeout)
    if candidate_response.error:
        return _finalize_html_document(initial)
    if _is_document_url(candidate_response.final_url, candidate_response.content_type):
        return _download_document(candidate_response.final_url, timeout)
    return _finalize_html_document(candidate_response)



def _discover_latest_agenda(
    source_name: str,
    entry_url: str,
    html: str,
    timeout: int,
) -> CandidateLink | None:
    queue = [(entry_url, html, 0)]
    seen_pages = {entry_url}
    candidates: list[CandidateLink] = []

    while queue:
        page_url, page_html, depth = queue.pop(0)
        links = _extract_candidates(source_name, page_url, page_html, depth)
        candidates.extend(links)

        if depth >= 1:
            continue

        for candidate in links[:4]:
            if _is_document_url(candidate.url, ""):
                continue
            if candidate.url in seen_pages or not _same_domain(entry_url, candidate.url):
                continue
            nested = _request_url(candidate.url, timeout)
            if nested.error or not nested.text:
                continue
            seen_pages.add(candidate.url)
            queue.append((nested.final_url, nested.text, depth + 1))

    if not candidates:
        return None

    candidates.sort(key=lambda item: item.score, reverse=True)
    best = candidates[0]
    rule = SOURCE_RULES.get(source_name)
    if rule and best.score < rule.min_score:
        return None
    return best



def _extract_candidates(source_name: str, base_url: str, html: str, depth: int) -> list[CandidateLink]:
    soup = BeautifulSoup(html, "html.parser")
    candidates: list[CandidateLink] = []
    seen_urls: set[str] = set()

    for anchor in soup.find_all("a", href=True):
        href = (anchor.get("href") or "").strip()
        if not href or href.startswith("mailto:") or href.startswith("javascript:"):
            continue

        full_url = urljoin(base_url, href)
        if full_url in seen_urls:
            continue
        seen_urls.add(full_url)

        title = " ".join(anchor.get_text(" ", strip=True).split())
        score = _score_candidate(source_name, title, full_url)
        if score <= 0:
            continue

        candidates.append(CandidateLink(url=full_url, title=title, score=score - depth, depth=depth))

    return sorted(candidates, key=lambda item: item.score, reverse=True)



def _score_candidate(source_name: str, title: str, url: str) -> int:
    text = f"{title} {url}".lower()
    score = 0

    for hint, weight in AGENDA_HINTS.items():
        if hint in text:
            score += weight
    for hint, weight in NEGATIVE_HINTS.items():
        if hint in text:
            score += weight

    rule = SOURCE_RULES.get(source_name)
    if rule:
        if rule.required_terms and not any(term in text for term in rule.required_terms):
            score -= 8
        for term in rule.preferred_terms:
            if term in text:
                score += 8
        for term in rule.excluded_terms:
            if term in text:
                score -= 8

    if _is_document_url(url, ""):
        score += 4

    current_year = datetime.now(UTC).year
    years = [int(match) for match in re.findall(r"20\d{2}", text)]
    if years:
        newest_year = max(years)
        score += max(0, 5 - abs(current_year - newest_year))

    for month_name, month_value in MONTH_HINTS.items():
        if month_name in text:
            current_month = datetime.now(UTC).month
            score += max(0, 3 - abs(current_month - month_value))

    source_tokens = [token for token in re.findall(r"[A-Za-z]{4,}", source_name.lower()) if token not in {"teachers", "state", "county"}]
    score += sum(2 for token in source_tokens[:3] if token in text)

    return score



def _request_url(url: str, timeout: int) -> CheckedDocument:
    try:
        response = requests.get(url, timeout=timeout, allow_redirects=True, headers={"User-Agent": USER_AGENT})
        response.raise_for_status()
    except Exception as exc:
        return CheckedDocument(
            final_url=url,
            status_code=getattr(getattr(exc, "response", None), "status_code", None),
            content_type="",
            text="",
            content_hash=None,
            error=str(exc),
        )

    content_type = response.headers.get("Content-Type", "")
    text = response.text if "text/html" in content_type.lower() else ""
    return CheckedDocument(
        final_url=response.url,
        status_code=response.status_code,
        content_type=content_type,
        text=text,
        content_hash=None,
    )



def _download_document(url: str, timeout: int) -> CheckedDocument:
    try:
        response = requests.get(url, timeout=timeout, allow_redirects=True, headers={"User-Agent": USER_AGENT})
        response.raise_for_status()
    except Exception as exc:
        return CheckedDocument(
            final_url=url,
            status_code=getattr(getattr(exc, "response", None), "status_code", None),
            content_type="",
            text="",
            content_hash=None,
            error=str(exc),
        )

    content_type = response.headers.get("Content-Type", "")
    text = extract_text_from_response(response.url, response.content, content_type)
    return CheckedDocument(
        final_url=response.url,
        status_code=response.status_code,
        content_type=content_type,
        text=text,
        content_hash=_hash_text(text),
    )



def _finalize_html_document(document: CheckedDocument) -> CheckedDocument:
    text = extract_text_from_response(
        document.final_url,
        document.text.encode("utf-8", errors="ignore") if document.text else b"",
        document.content_type,
    )
    return CheckedDocument(
        final_url=document.final_url,
        status_code=document.status_code,
        content_type=document.content_type,
        text=text,
        content_hash=_hash_text(text),
        error=document.error,
    )



def _hash_text(text: str) -> str | None:
    if not text:
        return None
    return hashlib.sha256(text.encode("utf-8", errors="ignore")).hexdigest()



def _select_entry_url(tracked: TrackedSource) -> str:
    rule = SOURCE_RULES.get(tracked.source_name)
    if rule and rule.entry_url:
        return rule.entry_url
    source_website = tracked.source_website or ""
    if _score_candidate(tracked.source_name, "", source_website) > 0:
        return source_website
    return tracked.agenda_url



def _same_domain(left: str, right: str) -> bool:
    return urlparse(left).netloc.replace("www.", "") == urlparse(right).netloc.replace("www.", "")



def _is_document_url(url: str, content_type: str) -> bool:
    lowered = url.lower()
    if lowered.endswith((".pdf", ".doc", ".docx")):
        return True
    return any(marker in content_type.lower() for marker in ["application/pdf", "application/msword", "officedocument"])
