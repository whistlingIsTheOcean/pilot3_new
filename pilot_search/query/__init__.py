import calendar
import re
from datetime import date, datetime
from time import perf_counter

from pilot_search.models import Analysis, AuthorMention, QueryIntent
from pilot_search.query.experiments import ModelUnavailable, classify, named_entities


DEFAULT_SLOTS = "spacy"
DEFAULT_ROUTER = "rules"


DATE_CLAUSE = re.compile(
    r"\b(?:(?:published|released)\s+)?(after|before|since|until|through|in|from|to)\s+"
    r"((?:[12]\d{3})(?:-\d{2}-\d{2})?)(?![\w-])", re.I,
)
SORT_CLAUSE = re.compile(r"\b(?:latest|newest|most recent)\b", re.I)
AUTHOR_CLAUSE = re.compile(
    r"\b(?P<excluded>not\s+(?:authored\s+|written\s+)?(?:by|from)|excluding)"
    r"\s+|\b(?:authored by|written by|by|(?:papers|works|publications)\s+of)\s+", re.I,
)
METHOD_ACTION = re.compile(
    r"^how (?:can|do|does|should|could) (.+?) "
    r"(?:deal with|handle|process|model|predict|forecast|segment|solve|address) (.+)$", re.I,
)
METHOD_REQUEST = re.compile(
    r"^(?:what|which)\s+(?:deep learning\s+)?(?:methods?|techniques?|models?|approaches?)\b"
    r".*?\b(?:for|used (?:to|in)|to (?:handle|solve|perform))\s+(.+)$", re.I,
)
EXPLORATORY_CUE = re.compile(
    r"^(?:how\s+(?:can|could|do|does|should|would|is|are|to)\s+\S+"
    r"|(?:what|which)\s+(?:[\w-]+\s+){0,4}(?:methods?|techniques?|approaches?|algorithms?|architectures?|models?)\b"
    r"|(?:i\s+(?:need|want|am looking for)|suggest|recommend|find)\s+"
    r"(?:an?\s+|some\s+)?(?:methods?|techniques?|approaches?|algorithms?|architectures?|models?)\b)",
    re.I,
)
PAPER_PREFIX = re.compile(
    r"^(?:(?:please\s+)?(?:find|show me|search for|list)\s+)?"
    r"(?:papers?|works|publications|research)\s+(?:on|about|for)\s+", re.I,
)
MONTH = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"


def normalize_query(text: str) -> str:
    query = text.strip()
    if not query:
        raise ValueError("请输入搜索内容")
    return query


def analyze(text: str, *, slots: str = DEFAULT_SLOTS, router: str = DEFAULT_ROUTER) -> Analysis:
    if slots not in ("rules", "spacy") or router not in ("rules", "bart"):
        raise ValueError("未知的槽位抽取或意图分类选项")
    start = perf_counter()
    query = normalize_query(text)
    notices = []
    entities = ()
    if slots == "spacy":
        try:
            entities = named_entities(query)
        except ModelUnavailable as error:
            notices.append(str(error))
            slots = "rules"

    date_from, date_to, spans = _date_slots(query, entities)
    sorts = list(SORT_CLAUSE.finditer(query))
    spans.extend(match.span() for match in sorts)
    remaining = _remove_spans(query, spans)
    authors, topic = _author_slots(remaining, query, entities)
    topic = PAPER_PREFIX.sub("", topic).strip()
    if spans or authors:
        topic = " ".join(topic.split())
    method_action = METHOD_ACTION.fullmatch(topic)
    method_request = METHOD_REQUEST.fullmatch(topic)
    if method_action or method_request:
        kind = "method_discovery"
    elif not topic and any(author.role == "include" for author in authors):
        kind = "author_works"
    else:
        kind = "paper_search"

    bart_scores = {}
    bart_intent = None
    if router == "bart":
        try:
            bart_scores = classify(query)
            bart_intent = max(bart_scores, key=bart_scores.__getitem__)
            if (
                kind == "paper_search"
                and bart_intent == "method_discovery"
                and not PAPER_PREFIX.match(remaining)
                and EXPLORATORY_CUE.match(topic)
            ):
                kind = "method_discovery"
            if bart_intent != kind:
                notices.append(
                    f"BART 建议「{bart_intent}」，根据查询中的明确表达，实际按「{kind}」执行。"
                )
        except ModelUnavailable as error:
            notices.append(str(error))
            router = "rules"

    task = None
    method_hint = None
    if kind == "method_discovery":
        if method_action:
            method_hint, task = method_action.groups()
        elif method_request:
            task = method_request[1]
        else:
            task = topic or query
    return Analysis(
        QueryIntent(query, kind, topic, date_from, date_to, authors, "latest" if sorts else "relevance", task, method_hint),
        slots,
        router,
        round((perf_counter() - start) * 1000, 1),
        tuple((label, query[first:last]) for label, first, last in entities),
        tuple(notices),
        bart_intent,
        {label: round(score, 4) for label, score in bart_scores.items()},
    )


def _date_slots(query, entities):
    lower, upper, spans = [], [], []
    for match in DATE_CLAUSE.finditer(query):
        operator, value = match[1].lower(), match[2]
        if len(value) == 4:
            first, last = f"{value}-01-01", f"{value}-12-31"
        else:
            try:
                first = last = date.fromisoformat(value).isoformat()
            except ValueError as error:
                raise ValueError(f"无效的日期：{value}") from error
        if operator in ("after", "since", "from", "in"):
            lower.append(first)
        if operator in ("before", "until", "through", "to", "in"):
            upper.append(last)
        spans.append(match.span())

    for label, start, end in entities:
        if label != "DATE":
            continue
        prefix = re.search(r"\b(published(?:\s+in)?|in|after|before)\s*$", query[:start], re.I)
        month = re.fullmatch(rf"({MONTH})\s+([12]\d{{3}})", query[start:end], re.I)
        if not prefix or not month:
            continue
        first = datetime.strptime(f"{month[1][:3]} {month[2]}", "%b %Y").date()
        last = first.replace(day=calendar.monthrange(first.year, first.month)[1])
        operator = prefix[1].lower()
        if operator != "before":
            lower.append(first.isoformat())
        if operator != "after":
            upper.append(last.isoformat())
        spans.append((prefix.start(), end))

    date_from = max(lower, default=None)
    date_to = min(upper, default=None)
    if date_from and date_to and date_from > date_to:
        raise ValueError("发表日期的起点晚于终点")
    return date_from, date_to, spans


def _remove_spans(text, spans):
    for start, end in sorted(spans, reverse=True):
        text = text[:start] + " " * (end - start) + text[end:]
    return text.strip(" ,.!?")


def _author_slots(text, raw, entities):
    clauses = list(AUTHOR_CLAUSE.finditer(text))
    if clauses:
        authors, suffixes = [], []
        for index, match in enumerate(clauses):
            end = clauses[index + 1].start() if index + 1 < len(clauses) else len(text)
            clause = re.sub(r"\s+and\s*$", "", text[match.end():end], flags=re.I)
            parts = re.split(r"\s+(?:on|about)\s+", clause, maxsplit=1, flags=re.I)
            mention = parts[0].strip(" ,.!?")
            if not mention:
                raise ValueError("作者条件中缺少姓名")
            authors.append(AuthorMention("exclude" if match["excluded"] else "include", mention))
            suffixes.extend(parts[1:])
        topic = text[:clauses[0].start()].strip()
        if re.fullmatch(r"(?:(?:show me|find|list)\s+)?(?:papers?|works|publications)", topic, re.I):
            topic = ""
        return tuple(authors), " ".join((topic, *suffixes)).strip()

    for label, start, end in entities:
        if label != "PERSON":
            continue
        name = raw[start:end]
        assisted = re.search(rf"\b(with|leaving out)\s+{re.escape(name)}(?:\s+as an author)?$", text, re.I)
        if assisted and (
            assisted[1].lower() == "leaving out" or assisted[0].lower().endswith("as an author")
        ):
            role = "include" if assisted[1].lower() == "with" else "exclude"
            return (AuthorMention(role, name),), text[:assisted.start()].strip()
    return (), text
