"""Benchmark-only Celery application; never imported by production settings."""
import json
from pathlib import Path
from celery import Celery
from apps.intelligence.contracts import EvidenceItem
from apps.intelligence.runtime import ExecutionBudget, LexicalRetriever, build_benchmark_graph

app = Celery('ecotrace_benchmark', broker='redis://redis:6379/15', backend='redis://redis:6379/15')
app.conf.update(task_default_queue='ecotrace', task_serializer='json', result_serializer='json', accept_content=['json'], worker_prefetch_multiplier=1, task_acks_late=False)

class MockProvider:
    def complete(self, role, prompt, *, max_tokens): return 'synthetic result'

@app.task(name='benchmark.synthetic_analysis')
def synthetic_analysis(number: int) -> dict:
    from langgraph.checkpoint.memory import MemorySaver
    from langgraph.types import Command
    data = json.loads(Path('benchmark/corpus.json').read_text())
    corpus = tuple(EvidenceItem(source=x['source'], document_id=x['document_id'], page=x['page'], excerpt=x['excerpt']) for x in data)
    budget = ExecutionBudget(); budget.begin()
    graph = build_benchmark_graph(MockProvider(), LexicalRetriever(corpus), budget, checkpointer=MemorySaver())
    config = {'configurable': {'thread_id': f'worker-{number}'}}
    graph.invoke({'request_text': 'synthetic water pollution evidence'}, config=config)
    decision = 'revise' if number % 2 else 'approve'
    state = graph.invoke(Command(resume={'decision': decision}), config=config)
    if decision == 'revise': state = graph.invoke(Command(resume={'decision': 'approve'}), config=config)
    return {'approval': state['approval_status'], 'calls': budget.provider_calls, 'request_text': state['request_text']}
