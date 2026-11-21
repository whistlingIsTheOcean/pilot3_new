from datetime import date


def publication_span(value: str | None):
    if not isinstance(value, str) or not value:
        return None
    try:
        if len(value) == 4 and value.isdecimal():
            year = int(value)
            return date(year, 1, 1).isoformat(), date(year, 12, 31).isoformat()
        exact = date.fromisoformat(value).isoformat()
        return exact, exact
    except ValueError:
        return None


def date_status(paper, plan):
    if not (plan.date_from or plan.date_to):
        return True
    span = publication_span(paper.publication_date)
    if span is None:
        return None
    first, last = span
    if (plan.date_from and last < plan.date_from) or (plan.date_to and first > plan.date_to):
        return False
    if (plan.date_from and first < plan.date_from) or (plan.date_to and last > plan.date_to):
        return None
    return True


def author_status(paper, plan):
    ids = set(paper.author_ids)
    if ids.intersection(plan.exclude_ids):
        return False
    if plan.exclude_ids and not paper.authorship_complete:
        return None
    if not ids.issuperset(plan.include_ids):
        return False if paper.authorship_complete else None
    return True


def publication_order(paper):
    span = publication_span(paper.publication_date)
    return span[0] if span else ""
