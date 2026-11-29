from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from app.ai.parsing import analyze
from app.ai.reporting import generate, verify
from app.core.config import get_settings
from app.ai.tracing import trace_metadata


class State(TypedDict, total=False):
    logs: str
    owner_id: str
    investigation_id: str
    analysis: dict
    internal: list
    external: list
    sufficient: bool
    insufficient: bool
    retried: bool
    allow_external_search: bool
    report: dict
    previous_report: dict | None
    feedback: str


def build_graph(retrieve, save, web_search=None):
    def analyze_logs(state):
        return {'analysis': analyze(state['logs'])}

    def retrieve_internal_evidence(state):
        analysis = state['analysis']
        query = ' '.join(analysis['technical_terms'] + analysis['errors']) or state['logs'][:1000]
        return {'internal': retrieve(query), 'retried': False, 'external': []}

    def check_evidence_quality(state):
        sufficient = any(item['score'] >= get_settings().relevance_threshold for item in state['internal'])
        trace_metadata(evidence_sufficient=sufficient, external_search_allowed=bool(state.get('allow_external_search')))
        return {'sufficient': sufficient, 'insufficient': not sufficient}

    def retry_internal_retrieval(state):
        terms = state['analysis']['technical_terms']
        query = terms[0] if terms else ' '.join(state['analysis']['errors']) or state['logs'][:300]
        return {'internal': retrieve(query), 'retried': True}

    def route(state):
        if state['sufficient']:
            return 'investigate_root_cause'
        if not state['retried']:
            return 'retry_internal_retrieval'
        if web_search and state.get('allow_external_search') and get_settings().web_search_enabled and not get_settings().demo_mode:
            return 'search_external_documentation'
        return 'investigate_root_cause'

    def investigate_root_cause(state):
        return {'report': generate(state).model_dump(mode='json')}

    def verify_evidence(state):
        from app.schemas.investigation import Report
        return {'report': verify(Report.model_validate(state['report']), state).model_dump(mode='json')}

    def save_report(state):
        save(state['report'])
        return {}

    graph = StateGraph(State)
    for name, fn in [('analyze_logs', analyze_logs), ('retrieve_internal_evidence', retrieve_internal_evidence), ('check_evidence_quality', check_evidence_quality), ('retry_internal_retrieval', retry_internal_retrieval), ('investigate_root_cause', investigate_root_cause), ('verify_evidence', verify_evidence), ('save_report', save_report)]:
        graph.add_node(name, fn)
    targets = ['investigate_root_cause', 'retry_internal_retrieval']
    if web_search:
        graph.add_node('search_external_documentation', lambda state: {'external': web_search(state['analysis'])})
        graph.add_edge('search_external_documentation', 'investigate_root_cause')
        targets.append('search_external_documentation')
    graph.add_edge(START, 'analyze_logs')
    graph.add_edge('analyze_logs', 'retrieve_internal_evidence')
    graph.add_edge('retrieve_internal_evidence', 'check_evidence_quality')
    graph.add_conditional_edges('check_evidence_quality', route, targets)
    graph.add_edge('retry_internal_retrieval', 'check_evidence_quality')
    graph.add_edge('investigate_root_cause', 'verify_evidence')
    graph.add_edge('verify_evidence', 'save_report')
    graph.add_edge('save_report', END)
    return graph.compile()
