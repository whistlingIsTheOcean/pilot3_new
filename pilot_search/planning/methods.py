import json
from functools import lru_cache
from pathlib import Path

from pilot_search.identity import text_words
from pilot_search.models import MethodPath
from pilot_search.query.experiments import ModelUnavailable, encode


DATA = Path(__file__).with_name("cskg_tasks.json")
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


@lru_cache(maxsize=1)
def task_records():
    return json.loads(DATA.read_text(encoding="utf-8"))["tasks"]


@lru_cache(maxsize=1)
def task_vectors():
    return encode(tuple(f'{task["name"]}: {task["description"]}' for task in task_records()))


def _keyword_scores(text, tasks):
    words = set(text_words(text))
    return [
        max(
            (len(words & terms) / len(terms) for terms in map(
                lambda phrase: set(text_words(phrase)), (task["name"], *task["aliases"]),
            )),
            default=0,
        )
        for task in tasks
    ]


def discover(text, *, semantic=True):
    tasks = task_records()
    notices = []
    mode = "文本向量"
    if semantic:
        try:
            vector = encode((QUERY_PREFIX + text,))[0]
            scores = (task_vectors() @ vector).tolist()
            minimum_score = 0.50
        except ModelUnavailable as error:
            notices.append(str(error))
            semantic = False
    if not semantic:
        scores = _keyword_scores(text, tasks)
        minimum_score = 0.60
        mode = "关键词"

    index = max(range(len(tasks)), key=scores.__getitem__)
    if scores[index] < minimum_score:
        notices.append(f"{mode}锚定未在当前 CS-KG 2.0 子集中找到匹配任务。已用任务描述检索论文。")
        return (text,), (), tuple(notices)

    task = tasks[index]
    notices.append(f"CS-KG 2.0 任务锚定方式：{mode}。")
    paths = tuple(
        MethodPath(
            task["name"], task["id"], edge["name"], edge["id"], edge["relation"],
            edge["statement"], f'https://openalex.org/{edge["paper"]}',
        )
        for edge in task["methods"]
    )
    queries = (task["name"], *(f"{path.method} {task['name']}" for path in paths[:2]))
    return queries, paths, tuple(notices)
