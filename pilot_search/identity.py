import re
import unicodedata
from urllib.parse import quote, unquote


def normalize_doi(value: str | None) -> str | None:
    if not value:
        return None
    doi = value.strip()
    prefix = re.match(r"^(?:doi:\s*|https?://(?:dx\.)?doi\.org/)", doi, re.I)
    if prefix:
        doi = doi[prefix.end():]
        if not prefix[0].lower().startswith("doi:"):
            doi = unquote(doi)
    if re.fullmatch(r"10\.\d{4,9}/[^\s\x00-\x1f\x7f]+", doi):
        return doi.lower()
    return None


def doi_url(doi: str) -> str:
    return f"https://doi.org/{quote(doi, safe='/')}"


def text_words(text: str) -> list[str]:
    normalized = unicodedata.normalize("NFKC", text).casefold()
    return re.findall(r"[^\W_]+", normalized)
