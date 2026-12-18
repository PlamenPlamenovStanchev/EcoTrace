import pytest

from apps.intelligence.contracts import EvidenceItem
from apps.intelligence.runtime import ExecutionBudget, LexicalRetriever, RuntimeLimitExceeded, checkpoint_citations


def test_lexical_retrieval_preserves_stable_citations():
    item = EvidenceItem(source='synthetic', document_id='doc-v1', page=3, excerpt='Water pollution evidence.')
    result = LexicalRetriever((item,)).retrieve('water pollution', top_k=1)
    assert result == (item,)
    assert result[0].document_id == 'doc-v1'
    assert checkpoint_citations(result) == [{'source': 'synthetic', 'excerpt': 'Water pollution evidence.', 'document_id': 'doc-v1', 'page': 3}]


def test_budget_rejects_fifth_provider_call():
    class Provider:
        def complete(self, role, prompt, *, max_tokens): return 'ok'
    budget = ExecutionBudget(); budget.begin()
    for _ in range(4): budget.call(Provider(), 'report', 'synthetic')
    with pytest.raises(RuntimeLimitExceeded, match='PROVIDER_CALL_LIMIT'):
        budget.call(Provider(), 'report', 'synthetic')


def test_graph_passes_observation_and_analysis_context_to_provider_prompts(monkeypatch):
    monkeypatch.setenv('LANGGRAPH_STRICT_MSGPACK', 'true')
    pytest.importorskip('langgraph')
    from apps.intelligence.runtime import build_benchmark_graph

    observation = 'Dense grey haze observed near the urban river at 08:00.'

    class RecordingProvider:
        def __init__(self):
            self.calls = []

        def complete(self, role, prompt, *, max_tokens):
            self.calls.append((role, prompt))
            return f'{role} provider output'

    provider = RecordingProvider()
    budget = ExecutionBudget(); budget.begin()
    graph = build_benchmark_graph(
        provider,
        LexicalRetriever((EvidenceItem('synthetic', 'haze evidence', 'doc', 1),)),
        budget,
        durable_review=True,
    )

    graph.invoke({'request_text': observation})

    prompts = dict(provider.calls)
    assert len(provider.calls) == 3
    assert observation in prompts['environmental_research']
    assert observation in prompts['classification']
    assert observation in prompts['report']
    assert 'environmental_research provider output' in prompts['report']
    assert 'classification provider output' in prompts['report']
    assert 'Deterministic citation review completed.' in prompts['report']
    assert budget.provider_calls == 3


def test_graph_interrupt_resume_with_mock_provider(monkeypatch):
    monkeypatch.setenv('LANGGRAPH_STRICT_MSGPACK', 'true')
    pytest.importorskip('langgraph')
    from langgraph.checkpoint.memory import MemorySaver
    from langgraph.types import Command
    from apps.intelligence.runtime import build_benchmark_graph
    class Provider:
        def complete(self, role, prompt, *, max_tokens): return 'synthetic result'
    budget = ExecutionBudget(); budget.begin()
    graph = build_benchmark_graph(Provider(), LexicalRetriever((EvidenceItem('synthetic', 'evidence', 'doc', 1),)), budget, checkpointer=MemorySaver())
    config = {'configurable': {'thread_id': 'test'}}
    graph.invoke({'request_text': 'synthetic water pollution evidence'}, config=config)
    final = graph.invoke(Command(resume={'decision': 'approve'}), config=config)
    assert final['approval_status'] == 'approved'
    assert final['request_text'] == 'synthetic water pollution evidence'
    assert final['evidence'][0]['document_id'] == 'doc'
    assert isinstance(final['evidence'][0], dict)
    assert budget.provider_calls == 3


def test_graph_reserves_fourth_call_for_one_revision(monkeypatch):
    monkeypatch.setenv('LANGGRAPH_STRICT_MSGPACK', 'true')
    pytest.importorskip('langgraph')
    from langgraph.checkpoint.memory import MemorySaver
    from langgraph.types import Command
    from apps.intelligence.runtime import build_benchmark_graph
    class Provider:
        def complete(self, role, prompt, *, max_tokens): return 'synthetic result'
    budget = ExecutionBudget(); budget.begin()
    graph = build_benchmark_graph(Provider(), LexicalRetriever((EvidenceItem('synthetic', 'evidence', 'doc', 1),)), budget, checkpointer=MemorySaver())
    config = {'configurable': {'thread_id': 'revision'}}
    graph.invoke({'request_text': 'synthetic evidence'}, config=config)
    graph.invoke(Command(resume={'decision': 'revise'}), config=config)
    final = graph.invoke(Command(resume={'decision': 'approve'}), config=config)
    assert final['approval_status'] == 'approved'
    assert isinstance(final['evidence'][0], dict)
    assert budget.provider_calls == 4
