from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime
from io import BytesIO
import re

import requests
from bs4 import BeautifulSoup
from pypdf import PdfReader

from .models import AgendaItem, AgendaSummary


STOPWORDS = {
    "the", "and", "for", "that", "with", "from", "this", "are", "was", "will", "has",
    "have", "not", "its", "their", "they", "into", "about", "which", "committee", "board",
    "investment", "meeting", "agenda", "public", "plan", "pension", "fund", "trustees", "item",
}



def summarize_agenda(item: AgendaItem, max_bullets: int = 5) -> AgendaSummary:
    text = fetch_document_text(item.url)
    return summarize_agenda_text(item, text, max_bullets=max_bullets)



def summarize_agenda_text(item: AgendaItem, text: str, max_bullets: int = 5) -> AgendaSummary:
    bullets = summarize_text(text, max_bullets=max_bullets)
    return AgendaSummary(
        source_name=item.source_name,
        title=item.title,
        url=item.url,
        meeting_date=item.meeting_date,
        summary_bullets=bullets,
        generated_at=datetime.now(UTC),
    )



def summarize_text(text: str, max_bullets: int = 5) -> list[str]:
    return _extractive_summary(text, max_bullets=max_bullets)



def fetch_document_text(url: str, timeout: int = 25) -> str:
    response = requests.get(url, timeout=timeout)
    response.raise_for_status()
    return extract_text_from_response(url, response.content, response.headers.get("Content-Type", ""))



def extract_text_from_response(url: str, content: bytes, content_type: str) -> str:
    content_type = content_type.lower()
    if url.lower().endswith(".pdf") or "application/pdf" in content_type:
        return _extract_pdf_text(content)

    html = content.decode("utf-8", errors="ignore")
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    return " ".join(soup.get_text(" ", strip=True).split())



def _extract_pdf_text(content: bytes) -> str:
    try:
        reader = PdfReader(BytesIO(content))
        pages = []
        for page in reader.pages[:30]:
            try:
                pages.append(page.extract_text() or "")
            except Exception:
                continue
        return "\n".join(pages)
    except Exception:
        return ""



def _extractive_summary(text: str, max_bullets: int = 5) -> list[str]:
    if not text.strip():
        return ["No readable text found in the document."]

    sentences = _split_sentences(text)
    if not sentences:
        return ["Document text was too short to summarize."]

    token_freq = _term_frequency(text)
    scored: list[tuple[float, str]] = []

    for sentence in sentences:
        words = [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z'-]{2,}", sentence)]
        if not words:
            continue
        score = sum(token_freq.get(word, 0) for word in words) / (len(words) ** 0.5)
        scored.append((score, sentence.strip()))

    scored.sort(key=lambda pair: pair[0], reverse=True)

    picked: list[str] = []
    for _, sentence in scored:
        if len(sentence) < 40:
            continue
        if sentence in picked:
            continue
        picked.append(sentence)
        if len(picked) >= max_bullets:
            break

    if not picked:
        picked = [sentences[0].strip()]

    return [re.sub(r"\s+", " ", s) for s in picked]



def _split_sentences(text: str) -> list[str]:
    cleaned = re.sub(r"\s+", " ", text)
    parts = re.split(r"(?<=[.!?])\s+", cleaned)
    return [p for p in parts if p.strip()]



def _term_frequency(text: str) -> Counter:
    words = [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z'-]{2,}", text)]
    words = [w for w in words if w not in STOPWORDS]
    return Counter(words)
