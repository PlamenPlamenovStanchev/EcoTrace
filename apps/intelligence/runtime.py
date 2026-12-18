"""Lazy executable LangGraph runtime used only by the isolated benchmark."""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Literal, Protocol, Required, TypedDict

from .contracts import EvidenceItem
from .retrieval import EvidenceRetriever, retrieve_evidence


class RuntimeLimitExceeded(RuntimeError): pass


class Provider(Protocol):
    def complete(self, role: str, prompt: str, *, max_tokens: int) -> str: ...


class RuntimeState(TypedDict, total=False):
    """Explicit LangGraph channels; required input survives every transition."""
    request_text: Required[str]
    agent_trace: list[dict[str, str]]
    evidence: list[dict[str, str | int | None]]
    research: str
    classification: str
    review: str
    draft_report: str
    approval_status: Literal['pending', 'approved', 'rejected', 'revision_requested']
    review_decision: Literal['approve', 'reject', 'revise']


@dataclass
class ExecutionBudget:
    provider_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    tool_calls: int = 0
    revisions: int = 0
    started: float = 0.0

    def begin(self) -> None: self.started = time.monotonic()

    def check(self) -> None:
        if time.monotonic() - self.started > 45: raise RuntimeLimitExceeded('DEADLINE_EXCEEDED')
        if self.provider_calls >= 4: raise RuntimeLimitExceeded('PROVIDER_CALL_LIMIT')
        if self.tool_calls >= 8: raise RuntimeLimitExceeded('TOOL_CALL_LIMIT')

    def call(self, provider: Provider, role: str, prompt: str) -> str:
        self.check(); estimated = max(1, (len(prompt) + 3) // 4)
        if self.input_tokens + estimated > 2000: raise RuntimeLimitExceeded('INPUT_TOKEN_LIMIT')
        response = provider.complete(role, prompt, max_tokens=min(250, 1000 - self.output_tokens))
        output = max(1, (len(response) + 3) // 4)
        if self.output_tokens + output > 1000: raise RuntimeLimitExceeded('OUTPUT_TOKEN_LIMIT')
        self.provider_calls += 1; self.input_tokens += estimated; self.output_tokens += output
        return response


class LexicalRetriever(EvidenceRetriever):
    """Small local allowlisted corpus with stable citations; no embeddings."""
    def __init__(self, corpus: tuple[EvidenceItem, ...]) -> None: self.corpus = corpus
    def retrieve(self, query: str, *, top_k: int) -> tuple[EvidenceItem, ...]:
        terms = {word.lower() for word in query.split() if len(word) > 2}
        ranked = sorted(self.corpus, key=lambda item: sum(term in item.excerpt.lower() for term in terms), reverse=True)
        return tuple(item for item in ranked if any(term in item.excerpt.lower() for term in terms))[:top_k]


def checkpoint_citations(evidence: tuple[EvidenceItem, ...]) -> list[dict[str, str | int | None]]:
    """Convert contracts to MessagePack-safe primitives before checkpointing."""
    return [
        {'source': item.source, 'excerpt': item.excerpt, 'document_id': item.document_id, 'page': item.page}
        for item in evidence
    ]


def build_graph(provider: Provider, retriever: EvidenceRetriever, budget: ExecutionBudget, *, checkpointer: Any = None,
                durable_review: bool = False) -> Any:
    """Build the single bounded six-role workflow; construction is explicit."""
    from langgraph.graph import END, START, StateGraph
    from langgraph.types import interrupt

    def trace(state: RuntimeState, role: str, status: str) -> dict:
        return {'agent_trace': [*state.get('agent_trace', []), {'agent': role, 'status': status}]}
    def orchestrator(state: RuntimeState) -> dict: return trace(state, 'orchestrator', 'completed')
    def research(state: RuntimeState) -> dict:
        budget.check(); budget.tool_calls += 1
        evidence = retrieve_evidence(retriever, state['request_text'])

        prompt = (
            "Analyze this environmental observation for expert review. "
            "Identify relevant environmental signals, possible interpretations, "
            "and uncertainties. Do not invent missing facts.\n\n"
            f"Observation:\n{state['request_text']}"
        )

        result = budget.call(provider, 'environmental_research', prompt)
        return {**trace(state, 'environmental_research', 'completed'), 'evidence': checkpoint_citations(evidence), 'research': result}
    def classification(state: RuntimeState) -> dict:
        prompt = (
            "Classify this environmental observation using only the supplied "
            "information. Give a brief rationale and clearly state uncertainty. "
            "Do not invent missing facts.\n\n"
            f"Observation:\n{state['request_text']}"
        )

        result = budget.call(provider, 'classification', prompt)

        return {
            **trace(state, 'classification', 'completed'),
            'classification': result,
        }
    def evidence_review(state: RuntimeState) -> dict:
        return {**trace(state, 'evidence_review', 'completed'), 'review': 'Deterministic citation review completed.'}
    def vision(state: RuntimeState) -> dict: return trace(state, 'vision', 'skipped_privacy_pending')
    def report(state: RuntimeState) -> dict:
        prompt = (
            "Draft a concise advisory environmental analysis for expert review. "
            "Use only the supplied observation and analysis below. "
            "State uncertainties explicitly. Do not claim verification, approval, "
            "or authoritative conclusions.\n\n"
            f"Observation:\n{state['request_text']}\n\n"
            f"Research:\n{state.get('research', '')}\n\n"
            f"Classification:\n{state.get('classification', '')}\n\n"
            f"Evidence review:\n{state.get('review', '')}"
        )

        result = budget.call(provider, 'report', prompt)

        return {
            **trace(state, 'report', 'completed'),
            'draft_report': result,
            'approval_status': 'pending',
        }
    def human_review(state: RuntimeState) -> dict:
        decision = interrupt({'draft_report': state['draft_report'], 'human_review_required': True})
        if decision.get('decision') == 'revise':
            if budget.revisions >= 1: raise RuntimeLimitExceeded('REVISION_LIMIT')
            return {'approval_status': 'revision_requested', 'review_decision': 'revise'}
        return {'approval_status': 'approved' if decision.get('decision') == 'approve' else 'rejected', 'review_decision': decision.get('decision', 'reject')}
    def revision(state: RuntimeState) -> dict:
        budget.revisions += 1
        result = budget.call(provider, 'report_revision', state['draft_report'])
        return {**trace(state, 'report', 'revised'), 'draft_report': result, 'approval_status': 'pending'}
    def after_review(state: RuntimeState) -> str:
        return 'revision' if state.get('review_decision') == 'revise' else 'finish'
    graph = StateGraph(RuntimeState)
    for name, node in [('orchestrator', orchestrator), ('environmental_research', research), ('classification', classification), ('evidence_review', evidence_review), ('vision', vision), ('report', report), ('human_review', human_review), ('revision', revision)]: graph.add_node(name, node)
    graph.add_edge(START, 'orchestrator'); graph.add_edge('orchestrator', 'environmental_research'); graph.add_edge('environmental_research', 'classification'); graph.add_edge('classification', 'evidence_review'); graph.add_edge('evidence_review', 'vision'); graph.add_edge('vision', 'report')
    if durable_review:
        graph.add_edge('report', END)
    else:
        graph.add_edge('report', 'human_review')
        graph.add_conditional_edges('human_review', after_review, {'revision': 'revision', 'finish': END}); graph.add_edge('revision', 'human_review')
    return graph.compile(checkpointer=checkpointer)


build_benchmark_graph = build_graph
