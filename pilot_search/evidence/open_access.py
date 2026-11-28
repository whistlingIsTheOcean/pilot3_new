import re
from functools import lru_cache
from html.parser import HTMLParser
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from pilot_search.evidence import ContentDocument


ARXIV_ID = re.compile(r"(?:\d{4}\.\d{4,5}|[a-z][\w.-]*/\d{7})(?:v\d+)?", re.I)


def fetch_open_access(paper):
    doi = paper.doi or ""
    if doi.casefold().startswith("10.48550/arxiv."):
        identifier = doi[len("10.48550/arxiv."):]
    else:
        parsed = urlparse(paper.url or "")
        if parsed.netloc.casefold() not in ("arxiv.org", "www.arxiv.org"):
            return ()
        identifier = parsed.path.removeprefix("/abs/").removeprefix("/html/")
    if not ARXIV_ID.fullmatch(identifier):
        return ()
    return _fetch(identifier)


class ArticleParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.article = False
        self.excluded = 0
        self.fragments = []

    def handle_starttag(self, tag, attrs):
        if tag == "article":
            self.article = True
        if self.article and tag in ("script", "style", "nav"):
            self.excluded += 1
        if self.article and not self.excluded and tag in ("p", "h1", "h2", "h3", "li", "table", "tr"):
            self.fragments.append("\n")

    def handle_endtag(self, tag):
        if tag == "article":
            self.article = False
        if tag in ("script", "style", "nav"):
            self.excluded = max(0, self.excluded - 1)

    def handle_data(self, data):
        if self.article and not self.excluded:
            self.fragments.append(data)


@lru_cache(maxsize=64)
def _fetch(identifier):
    url = f"https://arxiv.org/html/{identifier}"
    request = Request(url, headers={"User-Agent": "AI3602-PaperResearch/1.0", "Accept": "text/html"})
    try:
        with urlopen(request, timeout=8) as response:
            if urlparse(response.url).netloc.casefold() not in ("arxiv.org", "www.arxiv.org"):
                return ()
            raw = response.read(4_000_001)
            if len(raw) > 4_000_000:
                return ()
        article = ArticleParser()
        article.feed(raw.decode("utf-8", errors="replace"))
    except (OSError, ValueError):
        return ()
    text = "\n".join(line for part in "".join(article.fragments).splitlines() if (line := " ".join(part.split())))
    return (ContentDocument(url, text, "full_text"),) if text else ()
