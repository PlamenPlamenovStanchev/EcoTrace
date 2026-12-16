"""Focused dependency-free assertion runner for the isolated graph image."""
from apps.intelligence.contracts import EvidenceItem
from apps.intelligence.runtime import ExecutionBudget, LexicalRetriever, build_benchmark_graph
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

class Provider:
    def complete(self, role, prompt, *, max_tokens): return 'synthetic result'

def run(decision):
    budget = ExecutionBudget(); budget.begin()
    graph = build_benchmark_graph(Provider(), LexicalRetriever((EvidenceItem('synthetic', 'evidence', 'doc', 1),)), budget, checkpointer=MemorySaver())
    config = {'configurable': {'thread_id': decision}}
    graph.invoke({'request_text': 'synthetic evidence'}, config=config)
    state = graph.invoke(Command(resume={'decision': decision}), config=config)
    if decision == 'revise': state = graph.invoke(Command(resume={'decision': 'approve'}), config=config)
    assert state['approval_status'] == 'approved'
    assert state['request_text'] == 'synthetic evidence'
    assert isinstance(state['evidence'][0], dict)
    assert budget.provider_calls == (4 if decision == 'revise' else 3)

run('approve'); run('revise')
print('runtime_checks=passed')
