from __future__ import annotations

from datetime import datetime
from urllib.parse import urljoin
import re

import requests
from bs4 import BeautifulSoup

from .config import SourceConfig
from .models import AgendaItem


USER_AGENT = "ic-monitor/0.1 (+agenda discovery for research use)"



def discover_agendas(source: SourceConfig, timeout: int = 20) -> list[AgendaItem]:
    response = requests.get(source.listing_url, timeout=timeout, headers={"User-Agent": USER_AGENT})
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    pattern = re.compile(source.link_regex, re.IGNORECASE)
    date_pattern = re.compile(source.date_regex) if source.date_regex else None

    items: list[AgendaItem] = []
    seen: set[str] = set()

    for link in soup.find_all("a", href=True):
        title = " ".join(link.get_text(" ", strip=True).split())
        href = link["href"].strip()
        if not href:
            continue

        full_url = urljoin(source.listing_url, href)
        haystack = f"{title} {full_url}"

        if not pattern.search(haystack):
            continue
        if full_url in seen:
            continue

        meeting_date = None
        if date_pattern:
            match = date_pattern.search(title)
            if match:
                meeting_date = match.group(1)

        items.append(
            AgendaItem(
                source_name=source.name,
                title=title or full_url,
                url=full_url,
                meeting_date=meeting_date,
                discovered_at=datetime.utcnow(),
            )
        )
        seen.add(full_url)

        if len(items) >= source.max_links:
            break

    return items
