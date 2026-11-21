from pilot_search.identity import doi_url, normalize_doi
from pilot_search.models import Paper
from pilot_search.transport import DataSourceError, get_json


ENDPOINT = "https://acemap.info/api/v1/work/search"


class AcemapClient:
    def __init__(self, endpoint=ENDPOINT, timeout=12):
        self.endpoint = endpoint
        self.timeout = timeout

    def search(self, query: str, limit: int) -> tuple[Paper, ...]:
        response = get_json(
            self.endpoint,
            {"keyword": query, "order": "desc", "page": 1, "size": limit},
            accept="application/json",
            timeout=self.timeout,
            source="Acemap",
        )
        rows = response.get("results")
        if not isinstance(rows, list):
            raise DataSourceError("Acemap 返回了无法识别的论文列表")
        try:
            return tuple(self._paper(row) for row in rows[:limit])
        except (AttributeError, KeyError, TypeError, ValueError) as error:
            raise DataSourceError("Acemap 返回了无法识别的论文记录") from error

    @staticmethod
    def _paper(row) -> Paper:
        doi = normalize_doi(row.get("doi"))
        title = row.get("title") or row["display_name"]
        if not isinstance(title, str) or not title.strip():
            raise ValueError("论文缺少标题")

        authors = tuple(
            authorship["author"]["display_name"]
            for authorship in (row.get("authorships") or ())
            if authorship.get("author") and authorship["author"].get("display_name")
        )
        publication_date = row.get("publication_date")
        if not publication_date and row.get("publication_year"):
            publication_date = str(row["publication_year"])
        location = row.get("primary_location") or {}
        return Paper(
            id=str(row["id"]),
            title=title,
            doi=doi,
            publication_date=publication_date,
            authors=authors,
            url=doi_url(doi) if doi else location.get("landing_page_url"),
        )
