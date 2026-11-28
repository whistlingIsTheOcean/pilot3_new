from pilot_search.planning.methods import discover
from pilot_search.query import analyze


def main():
    date_result = analyze("transformer papers published March 2024")
    intent = date_result.intent
    if date_result.slots != "spacy" or (intent.date_from, intent.date_to) != (
        "2024-03-01", "2024-03-31",
    ):
        raise RuntimeError("spaCy smoke test did not extract the March 2024 date range.")
    print("spaCy: month extraction passed.", flush=True)

    query = "I need a technique to predict the next readings from a sensor stream."
    method_result = analyze(query, router="bart")
    if method_result.router != "bart" or method_result.intent.kind != "method_discovery":
        raise RuntimeError("BART smoke test did not route the query to method discovery.")
    print("BART: intent routing passed.", flush=True)

    # The expanded catalog distinguishes forecasting from individual application domains.
    task_description = "forecasting future measurements from a chronological sequence of past observations"
    _, paths, notices = discover(task_description)
    if "CS-KG 2.0 任务锚定方式：文本向量。" not in notices or not paths:
        raise RuntimeError("BGE smoke test did not return a vector-anchored task.")
    if paths[0].task_id != "time_series_forecasting":
        raise RuntimeError("BGE smoke test did not find time series forecasting.")
    print("BGE: task anchoring with CS-KG evidence passed.", flush=True)


if __name__ == "__main__":
    main()
