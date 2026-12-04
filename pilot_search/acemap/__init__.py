from pilot_search.identity import doi_url, normalize_doi
from pilot_search.models import AuthorOption, Paper
from pilot_search.transport import DataSourceError, get_json


ENDPOINT = "https://acemap.info/api/v1/work/search"
AUTHOR_ENDPOINT = "https://acemap.info/api/v1/author/search"


class AcemapClient:
    def __init__(self, endpoint=ENDPOINT, timeout=12, author_endpoint=AUTHOR_ENDPOINT):
        self.endpoint = endpoint
        self.timeout = timeout
        self.author_endpoint = author_endpoint

    def search(self, query: str, limit: int, *, page=1, years=None, author_ids=(), latest=False):
        params = {"order": "desc", "page": page, "size": limit}
        if query:
            params["keyword"] = query
        if years:
            params["start_year"], params["end_year"] = years
        if author_ids:
            params["author_ids"] = ",".join(author_ids)
        if latest:
            params["order_by"] = "publication_date"
        rows = self._results(self.endpoint, params)
        try:
            return tuple(self._paper(row) for row in rows[:limit])
        except (AttributeError, KeyError, TypeError, ValueError) as error:
            raise DataSourceError("Acemap 返回了无法识别的论文记录") from error

    def find_authors(self, name: str) -> tuple[AuthorOption, ...]:
        rows = self._results(self.author_endpoint, {"keyword": name, "page": 1, "size": 20})
        return tuple(
            AuthorOption(str(row["id"]), row["display_name"])
            for row in rows
            if isinstance(row, dict) and row.get("id") and isinstance(row.get("display_name"), str)
        )

    def _results(self, endpoint, params):
        response = get_json(
            endpoint, params, accept="application/json", timeout=self.timeout, source="Acemap",
        )
        rows = response.get("results")
        if not isinstance(rows, list):
            raise DataSourceError("Acemap 返回了无法识别的结果列表")
        return rows

    @staticmethod
    def _paper(row) -> Paper:
        doi = normalize_doi(row.get("doi"))
        title = row.get("title") or row["display_name"]
        if not isinstance(title, str) or not title.strip():
            raise ValueError("论文缺少标题")

        authorships = row.get("authorships") or ()
        author_records = [entry.get("author") or {} for entry in authorships]
        authors = tuple(item["display_name"] for item in author_records if item.get("display_name"))
        author_ids = tuple(str(item["id"]) for item in author_records if item.get("id"))
        author_count = row.get("authors_count", row.get("authorships_count"))
        complete = bool(author_ids) and len(author_ids) == len(author_records)
        if row.get("is_authors_truncated") or (
            isinstance(author_count, int) and author_count > len(author_records)
        ):
            complete = False
        publication_date = row.get("publication_date")
        if not publication_date and row.get("publication_year"):
            publication_date = str(row["publication_year"])
        location = row.get("primary_location") or {}
        source = location.get("source") or {}
        publication_kind = (
            "conference" if source.get("type") == "conference" and location.get("is_published")
            else "published" if location.get("is_published")
            else "preprint" if source.get("type") == "repository" or (doi or "").startswith("10.48550/arxiv.")
            else None
        )
        abstract = row.get("abstract")
        topic_ids = tuple(dict.fromkeys(
            str(topic["id"]) for topic in row.get("topics") or ()
            if isinstance(topic, dict) and topic.get("id")
        ))
        return Paper(
            id=str(row["id"]),
            title=title,
            doi=doi,
            publication_date=publication_date,
            authors=authors,
            url=doi_url(doi) if doi else location.get("landing_page_url"),
            author_ids=author_ids,
            authorship_complete=complete,
            abstract=abstract if isinstance(abstract, str) and abstract.strip() else None,
            topic_ids=topic_ids,
            publication_kind=publication_kind,
        )
