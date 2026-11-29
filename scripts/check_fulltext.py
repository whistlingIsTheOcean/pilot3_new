"""Live full-text smoke test; uses configured API without printing credentials."""
import json
import os
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace
from datetime import datetime, timezone

from pilot_search.evidence.paper_tools import PaperTools
from pilot_search.models import Paper
from pilot_search.query.completion import JsonCompletion
from pilot_search.workflow import ResearchService


def main():
    client = JsonCompletion.from_environment()
    if client is None:
        raise RuntimeError('Configure the model API before the live test.')
    paper = Paper('arxiv:1706.03762', 'Attention Is All You Need', authors=('Ashish Vaswani',),
                  url='https://arxiv.org/abs/1706.03762', abstract='We propose the Transformer architecture.')
    storage = Path(os.environ.get('PILOT_SEARCH_DATA', Path.home()/'.pilot-search'))/'paper-text'
    service = ResearchService(complete=client, paper_tools=PaperTools(storage))
    run = SimpleNamespace(pool=SimpleNamespace(papers=(paper,)), acemap_results=(paper,), multi_hop_results=())
    question = '这篇论文训练时使用什么优化器？学习率如何变化，warmup 是多少步？请依据原文回答。'
    result = service.answer(run, question, (paper.id,))
    record = {'question': question, 'answer': asdict(result)}
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    path = storage / f'validation-attention-{stamp}.json'
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'record': str(path), 'answer': result.text, 'extractive': result.extractive,
                      'tools': result.tool_trace, 'sections': [s.section_title for s in result.citations]}, ensure_ascii=True))
    if result.extractive or not any(s.kind == 'full_text' for s in result.citations):
        raise RuntimeError('Live answer did not produce a cited full-text response; inspect saved record.')


if __name__ == '__main__':
    main()
