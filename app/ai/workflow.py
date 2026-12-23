from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from app.ai.parsing import analyze
from app.ai.reporting import generate, verify
from app.ai.tracing import trace_metadata
from app.config import get_settings


class State(TypedDict, total=False):
    incident: dict
    logs: str
    investigation_id: str
    analysis: dict
    internal: list
    external: list
    sufficient: bool
    insufficient: bool
    retried: bool
    allow_external_search: bool
    search_status: str
    report: dict
    previous_report: dict | None
    feedback: str


def build_graph(retrieve, save, web_search=None):
    def analyze_logs(state):
        return {'analysis': analyze(state['logs'])}

    def retrieve_internal_evidence(state):
        # First pass: labelled categories, error identifiers and the top failure lines.
        analysis = state['analysis']
        parts = analysis['technical_terms'] + analysis['errors'] + analysis.get('error_lines', [])[:3]
        query = ' '.join(parts) or state['logs'][:1000]
        return {'internal': retrieve(query), 'retried': False, 'external': []}

    def check_evidence_quality(state):
        settings = get_settings()
        # Past investigations share log formatting with any new incident, and without a recognised error
        # category a runbook can match on generic words; both then need a strong score. Evidence below
        # its bar is dropped so the model cannot cite unrelated documents.
        runbook_bar = (
            settings.relevance_threshold
            if state['analysis']['technical_terms']
            else settings.history_relevance_threshold
        )
        internal = [
            item
            for item in state['internal']
            if item['score'] >= (settings.history_relevance_threshold if item.get('kind') == 'history' else runbook_bar)
        ]
        sufficient = bool(internal)
        trace_metadata(evidence_sufficient=sufficient, external_search_allowed=bool(state.get('allow_external_search')))
        return {'internal': internal, 'sufficient': sufficient, 'insufficient': not sufficient}

    def retry_internal_retrieval(state):
        # Second pass uses a different signal: the failure lines as natural text,
        # falling back to the end of the log, where the fatal error usually is.
        lines = state['analysis'].get('error_lines', [])
        query = '\n'.join(lines) if lines else state['logs'][-1500:]
        merged = {item['chunk_id']: item for item in state['internal']}
        for item in retrieve(query):
            if item['chunk_id'] not in merged or item['score'] > merged[item['chunk_id']]['score']:
                merged[item['chunk_id']] = item
        best = sorted(merged.values(), key=lambda item: -item['score'])[: get_settings().rag_top_k]
        return {'internal': best, 'retried': True}

    def route(state):
        if state['sufficient']:
            return 'investigate_root_cause'
        if not state['retried']:
            return 'retry_internal_retrieval'
        if web_search and state.get('allow_external_search') and get_settings().web_search_enabled:
            return 'search_external_documentation'
        return 'investigate_root_cause'

    def investigate_root_cause(state):
        return {'report': generate(state).model_dump(mode='json')}

    def search_status(state):
        # Why external references are (or are not) present; reported to the reader.
        if state.get('search_status'):
            return state['search_status']
        if not state.get('insufficient'):
            return 'not_needed'
        if web_search and not state.get('allow_external_search'):
            return 'not_allowed'
        return 'disabled'

    def verify_evidence(state):
        from app.schemas import Report

        report = verify(Report.model_validate(state['report']), {**state, 'search_status': search_status(state)})
        return {'report': report.model_dump(mode='json')}

    def search_external_documentation(state):
        results = web_search(state['analysis'])
        return {'external': results, 'search_status': 'used' if results else 'no_results'}

    def save_report(state):
        save(state['report'])
        return {}

    graph = StateGraph(State)
    for name, fn in [
        ('analyze_logs', analyze_logs),
        ('retrieve_internal_evidence', retrieve_internal_evidence),
        ('check_evidence_quality', check_evidence_quality),
        ('retry_internal_retrieval', retry_internal_retrieval),
        ('investigate_root_cause', investigate_root_cause),
        ('verify_evidence', verify_evidence),
        ('save_report', save_report),
    ]:
        graph.add_node(name, fn)
    targets = ['investigate_root_cause', 'retry_internal_retrieval']
    if web_search:
        graph.add_node('search_external_documentation', search_external_documentation)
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
