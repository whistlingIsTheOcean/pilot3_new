def normalize_query(text: str) -> str:
    query = text.strip()
    if not query:
        raise ValueError("请输入搜索内容")
    return query
