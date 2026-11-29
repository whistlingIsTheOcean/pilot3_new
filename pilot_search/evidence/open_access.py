import re
from functools import lru_cache
from html.parser import HTMLParser
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from pilot_search.evidence import ContentDocument, MethodSection


ARXIV_ID = re.compile(r"(?:\d{4}\.\d{4,5}|[a-z][\w.-]*/\d{7})(?:v\d+)?", re.I)
_HEADINGS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}
_METHOD_HEADING = re.compile(r"\b(?:methods?|methodology|approach|architecture|model design|implementation details)\b", re.I)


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
        self.headings = []
        self.heading_start = None

    def handle_starttag(self, tag, attrs):
        if tag == "article":
            self.article = True
        if self.article and tag in ("script", "style", "nav"):
            self.excluded += 1
        if self.article and not self.excluded and tag in (*_HEADINGS, "p", "li", "table", "tr"):
            self.fragments.append("\n")
            if tag in _HEADINGS:
                self.heading_start = len(self.fragments)

    def handle_endtag(self, tag):
        if self.article and tag in _HEADINGS and self.heading_start is not None:
            title = " ".join("".join(self.fragments[self.heading_start:]).split())
            if title:
                self.headings.append((_HEADINGS[tag], title))
            self.heading_start = None
            self.fragments.append("\n")
        if tag == "article":
            self.article = False
        if tag in ("script", "style", "nav"):
            self.excluded = max(0, self.excluded - 1)

    def handle_data(self, data):
        if self.article and not self.excluded:
            self.fragments.append(data)

    def document(self, url):
        text = "\n\n".join(line for part in "".join(self.fragments).splitlines() if (line := " ".join(part.split())))
        if not text:
            return None
        positions = []
        cursor = 0
        for level, title in self.headings:
            match = re.compile(rf"^{re.escape(title)}$", re.M).search(text, cursor)
            if match:
                positions.append((level, title, match.start(), match.end()))
                cursor = match.end()
        method_level = None
        sections = []
        for index, (level, title, _, heading_end) in enumerate(positions):
            if method_level is not None and level <= method_level:
                method_level = None
            if method_level is None and level > 1 and _METHOD_HEADING.search(title):
                method_level = level
            if method_level is not None:
                end = positions[index + 1][2] if index + 1 < len(positions) else len(text)
                sections.append(MethodSection(title, heading_end + 1, end, priority=2 if method_level == 2 else 1))
        all_sections = tuple(MethodSection(title, heading_end + 1,
            positions[index + 1][2] if index + 1 < len(positions) else len(text))
            for index, (_, title, _, heading_end) in enumerate(positions))
        return ContentDocument(url, text, method_sections=tuple(sections), sections=all_sections)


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
    document = article.document(url)
    return (document,) if document else ()
