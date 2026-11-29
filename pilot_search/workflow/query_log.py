import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock


class QueryLog:
    """Keep a local chronological record for replaying retrieval and routing failures."""

    def __init__(self, path: Path):
        self.path = path
        self.lock = Lock()

    def record(self, action, payload, trace, *, result=None, error=None):
        entry = {
            "time": datetime.now(timezone.utc).isoformat(),
            "entrypoint": action,
            "session_id": payload.get("session_id"),
            "input_run_id": payload.get("run_id"),
            "query": payload.get("query"),
            **trace,
        }
        if error:
            entry["error"] = error
        if result:
            if run := result.get("run"):
                entry.update(run_id=run["run_id"], plan=run["plan"], attempted_terms=run["attempted_terms"],
                             notices=run["notices"],
                             candidates={name: len(papers) for name, papers in run["pool"]["channels"].items()})
                for name in ("acemap_results", "multi_hop_results"):
                    entry[name] = [{key: paper.get(key) for key in ("id", "title", "publication_date")}
                                   for paper in run[name]]
            if answer := result.get("answer"):
                entry.update(answer_run_id=result.get("answer_run_id"),
                             tool_trace=answer.get("tool_trace", ()),
                             cited_paper_ids=tuple(dict.fromkeys(item["paper_id"] for item in answer["citations"])),
                             missing_evidence=answer["missing_evidence"], extractive=answer["extractive"])
            if result.get("reply"):
                entry["reply"] = result["reply"]
        try:
            with self.lock, self.path.open("a", encoding="utf-8") as output:
                output.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError as failure:
            logging.getLogger(__name__).warning("Could not save local search log (%s)", type(failure).__name__)
