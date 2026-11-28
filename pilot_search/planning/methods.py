import csv
import json
from functools import lru_cache
from pathlib import Path

from pilot_search.identity import text_words
from pilot_search.models import MethodPath
from pilot_search.query.experiments import ModelUnavailable, encode


DATA = Path(__file__).with_name("cskg_tasks.json")
METHODS_CSV = DATA.with_name("cskg_methods.csv")
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
MIN_TASK_SIMILARITY = 0.62
MIN_TASK_MARGIN = 0.035
TASK_VECTOR_BATCH = 32


@lru_cache(maxsize=1)
def task_records():
    curated = json.loads(DATA.read_text(encoding="utf-8"))["tasks"]
    tasks = {task["id"]: task for task in curated}
    seen_statements = {edge["statement"] for task in curated for edge in task["methods"]}
    methods_by_task = {task["id"]: {edge["id"] for edge in task["methods"]} for task in curated}
    with METHODS_CSV.open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            task_id, method_id = row["task_id"], row["method_id"]
            task = tasks.setdefault(task_id, {
                "id": task_id,
                "name": _label(task_id),
                "description": "",
                "aliases": [],
                "methods": [],
            })
            alias = _label(row["source_task_id"])
            if alias != task["name"] and alias not in task["aliases"]:
                task["aliases"].append(alias)
            methods = methods_by_task.setdefault(task_id, set())
            if method_id in methods or row["statement_id"] in seen_statements:
                continue
            methods.add(method_id)
            seen_statements.add(row["statement_id"])
            task["methods"].append({
                "id": method_id, "name": _label(method_id), "relation": row["relation"],
                "statement": row["statement_id"], "paper": row["paper_id"],
                "source_member": row["source_member"],
            })
    return tuple(task for task in tasks.values() if task["methods"])


@lru_cache(maxsize=1)
def task_vectors():
    import torch

    labels = tuple(
        ": ".join(part for part in (task["name"], task["description"]) if part)
        for task in task_records()
    )
    return torch.cat(tuple(
        encode(labels[start:start + TASK_VECTOR_BATCH])
        for start in range(0, len(labels), TASK_VECTOR_BATCH)
    ))


def _label(identifier):
    known_acronyms = {"cnn", "rnn", "lstm", "glu", "gru", "gcn", "gnn", "mlp", "bert", "yolo", "ecg", "eeg"}
    return " ".join(word.upper() if word in known_acronyms else word for word in identifier.split("_"))


def _semantic_scores(text):
    vector = encode((QUERY_PREFIX + text,))[0]
    return (task_vectors() @ vector).tolist()


def _keyword_scores(text, tasks):
    words = set(text_words(text))
    return [
        max(
            (len(words & terms) / len(words | terms) for terms in map(
                lambda phrase: set(text_words(phrase)), (task["name"], *task["aliases"]),
            )),
            default=0,
        )
        for task in tasks
    ]


def discover(text, *, semantic=True):
    tasks = task_records()
    notices = []
    exact_task = _exact_task(text, tasks)
    if exact_task is not None:
        task, mode = exact_task, "关键词"
    else:
        try:
            task, mode = _rank_task(text, tasks, semantic)
        except (ModelUnavailable, ImportError):
            notices.append("本地文本向量不可用，改用关键词匹配。")
            task, mode = _rank_task(text, tasks, False)
    if task is None:
        notices.append(f"{mode}锚定未在当前 CS-KG 2.0 子集中找到匹配任务。已用任务描述检索论文。")
        return (text,), (), tuple(notices)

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


def _rank_task(text, tasks, semantic):
    if semantic:
        scores = _semantic_scores(text)
        minimum_score = MIN_TASK_SIMILARITY
        mode = "文本向量"
    else:
        scores = _keyword_scores(text, tasks)
        minimum_score = 0.60
        mode = "关键词"

    ranked = sorted(range(len(tasks)), key=scores.__getitem__, reverse=True)
    index = ranked[0]
    ambiguous = semantic and len(ranked) > 1 and scores[index] - scores[ranked[1]] < MIN_TASK_MARGIN
    return (None if scores[index] < minimum_score or ambiguous else tasks[index]), mode


def _exact_task(text, tasks):
    query = text_words(text)
    if not query:
        return None
    named = [task for task in tasks if text_words(task["name"]) == query]
    if len(named) == 1:
        return named[0]
    aliases = [task for task in tasks if any(text_words(alias) == query for alias in task["aliases"])]
    return aliases[0] if not named and len(aliases) == 1 else None
