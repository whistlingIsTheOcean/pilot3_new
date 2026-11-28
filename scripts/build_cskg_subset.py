"""Extract reproducible, paper-backed task-to-method records from CS-KG 2.0."""

import argparse
import csv
import io
import re
import zipfile
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path


PROJECT = Path(__file__).resolve().parents[1]
CATALOG = Path(__file__).with_name("cskg_task_catalog.txt")
OUTPUT = PROJECT / "pilot_search" / "planning" / "cskg_methods.csv"
SOURCE_MEMBER = re.compile(r"csv_release/cskg_data_\d+\.csv")
PAPER_ID = re.compile(r"'(W\d+)'")
NEURAL_METHOD = re.compile(
    r"(?:^|_)(?:cnn|rnn|lstm|lstms|gru|gcn|gnn|gat|mlp|unet|u_net|"
    r"resnet\d*|vgg\d*|yolo\w*|bert\w*|roberta|"
    r"transformers?|attention(?:_mechanism)?|autoencoders?|"
    r"neural|convolutional|deep_learning|deep_reinforcement_learning|"
    r"generative_adversarial_networks?|diffusion_models?|word2vec)(?:_|$)"
)
GENERIC_METHODS = frozenset({
    "attention", "attention_mechanism", "cnn", "deep_learning", "deep_learning_approach",
    "deep_learning_based_approach", "deep_learning_based_method", "deep_learning_method", "neural_network",
})
FIELDS = (
    "task_id", "task_family", "source_task_id", "method_id", "relation",
    "statement_id", "paper_id", "support", "source_member",
)


def read_catalog(path):
    family = ""
    tasks = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            family = line[1:-1]
            continue
        canonical, *alternates = line.split("|")
        for source_key in (canonical, *alternates):
            if not family or source_key in tasks:
                raise ValueError(f"Invalid or repeated task catalog key: {source_key}")
            tasks[source_key] = canonical, family
    return tasks


def collect_records(files, catalog, *, per_task_limit=12):
    by_task = defaultdict(dict)
    for member, rows in files:
        for row in rows:
            relation = row["obj_prop"]
            if relation == "usesMethod":
                task, method = row["subj"], row["obj"]
            elif relation == "solvesTask":
                method, task = row["subj"], row["obj"]
            else:
                continue
            if task not in catalog or method == task or len(method) > 105 or not NEURAL_METHOD.search(method):
                continue
            paper_ids = PAPER_ID.findall(row["wasDerivedFrom"])
            if not paper_ids or not row["triple_id"].isdigit() or not row["support"].isdigit():
                continue
            task_id, family = catalog[task]
            support = int(row["support"])
            record = (task_id, family, task, method, relation, row["triple_id"], min(paper_ids), support, member)
            previous = by_task[task_id].get(method)
            if previous is None or preference(record) < preference(previous):
                by_task[task_id][method] = record
    return tuple(
        record for task in sorted(by_task)
        for record in sorted(by_task[task].values(), key=preference)[:per_task_limit]
    )


def preference(record):
    method, relation, statement, support = record[3], record[4], record[5], record[7]
    return method in GENERIC_METHODS, -support, relation != "solvesTask", len(method), method, int(statement)


def archive_rows(archive, members):
    for member in members:
        with archive.open(member) as stream:
            yield member, csv.DictReader(io.TextIOWrapper(stream, encoding="utf-8", newline=""))


@contextmanager
def source_rows(archive_path, shards, extracted_dir):
    members = tuple(f"csv_release/cskg_data_{index}.csv" for index in shards)
    if archive_path:
        with zipfile.ZipFile(archive_path) as archive:
            if not members:
                members = tuple(sorted(name for name in archive.namelist() if SOURCE_MEMBER.fullmatch(name)))
            yield archive_rows(archive, members)
        return
    if not members:
        raise ValueError("Specify the original shard numbers for extracted CSV files.")

    def extracted_rows():
        for member in members:
            with (extracted_dir / Path(member).name).open(encoding="utf-8", newline="") as stream:
                yield member, csv.DictReader(stream)

    yield extracted_rows()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--archive", type=Path)
    source.add_argument("--extracted-dir", type=Path)
    parser.add_argument("--shards", type=int, nargs="*", default=[])
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--per-task-limit", type=int, default=12)
    args = parser.parse_args()
    if not 1 <= args.per_task_limit <= 30:
        parser.error("--per-task-limit must be between 1 and 30")
    csv.field_size_limit(10_000_000)
    with source_rows(args.archive, args.shards, args.extracted_dir) as files:
        records = collect_records(files, read_catalog(CATALOG), per_task_limit=args.per_task_limit)
    if not records:
        parser.error("No matching paper-backed task–method relations were found")
    with args.output.open("w", newline="", encoding="utf-8") as output:
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(FIELDS)
        writer.writerows(records)
    print(f"{len({row[0] for row in records})} task keys, {len(records)} relations")


if __name__ == "__main__":
    main()
