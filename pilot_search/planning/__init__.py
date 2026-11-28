import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from difflib import SequenceMatcher

from pilot_search.identity import text_words
from pilot_search.models import AuthorSelection, QueryIntent, SearchPlan
from pilot_search.planning.methods import discover
from pilot_search.query.research import AUTHOR_NAME_ALIASES
from pilot_search.transport import DataSourceError


AUTHOR_NOTICE = "作者条件仅用于 Acemap 主结果。多跳论文可能不包含指定作者，也可能包含被排除的作者。"
TOPIC_ALIASES = {"vla": "vision-language-action"}


def _lookup(name, acemap):
    words = text_words(name)
    if not words:
        return ()
    aliases = tuple(dict.fromkeys(full for full in AUTHOR_NAME_ALIASES.values()
                                  if len(words) == 1 and text_words(full)[-1] == words[0]))
    unique = {}
    for term in (*aliases, name):
        for author in acemap.find_authors(term):
            unique.setdefault(author.id, author)
    exact = [author for author in unique.values() if matching_author_name(words, text_words(author.name))]
    if exact:
        return tuple(exact)
    if len(words) == 1:
        return ()

    target = " ".join(words)
    ranked = [
        (SequenceMatcher(None, target, " ".join(text_words(author.name))).ratio(), author)
        for author in unique.values()
    ]
    best = max((score for score, _ in ranked), default=0)
    if best < 0.78:
        return ()
    return tuple(author for score, author in ranked if score >= max(0.78, best - 0.03))


def matching_author_name(first, second):
    if first == second:
        return True
    if len(first) == 1:
        return first[0] in second
    shorter, longer = sorted((first, second), key=len)
    return len(shorter) == 2 and len(longer) == 3 and len(longer[1]) == 1 and shorter == longer[::2]


def _representative(acemap, author):
    try:
        papers = acemap.search("", 1, author_ids=(author.id,), latest=True)
    except DataSourceError:
        return author
    paper = next((paper for paper in papers if author.id in paper.author_ids), None)
    return replace(author, work_title=paper.title, work_url=paper.url) if paper else author


def create_plan(intent: QueryIntent, acemap, choices: dict[str, str], *, semantic=True) -> SearchPlan:
    include_ids, exclude_ids, selections, notices = [], [], [], []
    if intent.authors:
        notices.append(AUTHOR_NOTICE)
    for index, mention in enumerate(intent.authors):
        options = _lookup(mention.name, acemap)
        selected = choices.get(str(index))
        if selected and not any(author.id == selected for author in options):
            raise ValueError(f"作者选择不在「{mention.name}」的候选中")
        if len(options) == 1 and matching_author_name(text_words(mention.name), text_words(options[0].name)):
            selected = options[0].id
        if not selected:
            if options:
                with ThreadPoolExecutor(max_workers=4) as pool:
                    options = tuple(pool.map(lambda author: _representative(acemap, author), options))
            else:
                notices.append(f"找不到可核验的作者「{mention.name}」，请修改姓名后再检索。")
            selections.append(AuthorSelection(index, mention, options))
            continue
        destination = include_ids if mention.role == "include" else exclude_ids
        destination.append(selected)

    queries = ()
    paths = ()
    if not selections:
        topic = intent.topic
        for alias, expanded in TOPIC_ALIASES.items():
            topic = re.sub(rf"\b{alias}\b", expanded, topic, flags=re.I)
        if intent.kind == "method_discovery":
            queries, paths, graph_notices = discover(intent.task or topic, semantic=semantic)
            notices.extend(graph_notices)
        elif topic or include_ids:
            queries = (topic,)
        else:
            raise ValueError("请提供主题或要查找作品的作者")

    return SearchPlan(
        queries, intent.date_from, intent.date_to, tuple(include_ids), tuple(exclude_ids),
        intent.sort, tuple(selections), paths, tuple(notices),
    )
