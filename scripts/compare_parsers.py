import json
from dataclasses import asdict
from pathlib import Path
from statistics import median

from pilot_search.planning.methods import discover
from pilot_search.query import analyze
from pilot_search.query.experiments import encode


FIXTURE = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "v2_queries.json"


def main():
    cases = json.loads(FIXTURE.read_text(encoding="utf-8"))
    comparisons = []
    for slots, router in (("rules", "rules"), ("spacy", "rules"), ("rules", "bart"), ("spacy", "bart")):
        # Load the selected models before measuring warm inference.
        warmup = analyze("Papers on image segmentation", slots=slots, router=router)
        if (warmup.slots, warmup.router) != (slots, router):
            raise RuntimeError(" ".join(warmup.notices))
        rows = []
        for case in cases["parser"]:
            result = analyze(case["query"], slots=slots, router=router)
            observed = json.loads(json.dumps(asdict(result.intent)))
            rows.append({
                "query": case["query"],
                "kind": observed["kind"],
                "kind_matches": observed["kind"] == case["kind"],
                "bart_intent": result.bart_intent,
                "bart_matches": result.bart_intent == case["kind"] if result.bart_intent else None,
                "slots_match": all(observed[key] == value for key, value in case["slots"].items()),
                "elapsed_ms": result.elapsed_ms,
            })
        comparisons.append({
            "slots": slots,
            "router": router,
            "kind_matches": sum(row["kind_matches"] for row in rows),
            "raw_bart_matches": (
                sum(row["bart_matches"] for row in rows) if router == "bart" else None
            ),
            "slots_match": sum(row["slots_match"] for row in rows),
            "median_elapsed_ms": median(row["elapsed_ms"] for row in rows),
            "cases": rows,
        })

    encode(("warm up the task encoder",))
    task_anchors = []
    for case in cases["task_anchors"]:
        row = dict(case)
        for name, semantic in (("keywords", False), ("encoder", True)):
            _, paths, _ = discover(case["task"], semantic=semantic)
            row[name] = paths[0].task_id if paths else None
        task_anchors.append(row)
    print(json.dumps({"parsers": comparisons, "task_anchors": task_anchors}, indent=2))


if __name__ == "__main__":
    main()
