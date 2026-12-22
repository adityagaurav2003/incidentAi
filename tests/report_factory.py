"""Synthetic report factory for tests only; the application always calls OpenAI."""

from app.schemas import Report


def sample_report():
    return Report(
        mode='live',
        incident_summary='Synthetic timeout investigation',
        detected_errors=['Connection timeout'],
        potential_root_causes=['Hypothesis: pool exhaustion'],
        observations=[],
        hypotheses=['Check connection pool metrics'],
        internal_evidence=[],
        external_references=[],
        confidence='low',
        confidence_explanation='Synthetic test response',
        diagnostic_actions=['Check metrics'],
        suggested_remediation=['Review pool configuration'],
        missing_information=['Metrics'],
    )
