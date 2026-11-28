"""Bounded online fallback for dated paper searches outside Acemap's coverage."""

import re
from functools import lru_cache
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree

from pilot_search.models import Paper
from pilot_search.transport import DataSourceError


_ATOM = "{http://www.w3.org/2005/Atom}"
_IDENTIFIER = re.compile(r"(\d{4}\.\d{4,5})(?:v\d+)?")


class ArxivClient:
    @lru_cache(maxsize=32)
    def search(self, topic, date_from, date_to, limit=24):
        phrase = " ".join(re.findall(r"[\w-]+", topic))
        start, end = date_from.replace("-", ""), date_to.replace("-", "")
        params = urlencode({
            "search_query": f'all:"{phrase}" AND submittedDate:[{start}0000 TO {end}2359]',
            "max_results": limit,
            "sortBy": "relevance",
        })
        request = Request("https://export.arxiv.org/api/query?" + params,
                          headers={"User-Agent": "AI3602-PilotProject/1.0", "Accept": "application/atom+xml"})
        try:
            with urlopen(request, timeout=10) as response:
                data = response.read(2_000_001)
            if len(data) > 2_000_000:
                raise ValueError("arXiv response exceeded the size limit")
            root = ElementTree.fromstring(data)
        except (OSError, ValueError, ElementTree.ParseError) as error:
            raise DataSourceError("arXiv 预印本检索暂不可用") from error
        papers = []
        for entry in root.findall(f"{_ATOM}entry")[:limit]:
            identifier = _IDENTIFIER.fullmatch(urlsplit(entry.findtext(f"{_ATOM}id", "")).path.removeprefix("/abs/"))
            title = " ".join(entry.findtext(f"{_ATOM}title", "").split())
            if not identifier or not title:
                continue
            arxiv_id = identifier[1]
            names = tuple(" ".join(author.findtext(f"{_ATOM}name", "").split())
                          for author in entry.findall(f"{_ATOM}author"))
            papers.append(Paper(
                f"arxiv:{arxiv_id}", title, doi=f"10.48550/arxiv.{arxiv_id}",
                publication_date=entry.findtext(f"{_ATOM}published", "")[:10] or None,
                url=f"https://arxiv.org/abs/{arxiv_id}", authors=tuple(name for name in names if name),
                abstract=" ".join(entry.findtext(f"{_ATOM}summary", "").split()) or None,
            ))
        return tuple(papers)
