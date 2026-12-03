import json
from pathlib import Path

import pytest


def test_evaluation_requires_indexed_runbooks(db, monkeypatch):
    from contextlib import nullcontext
    from evaluation import run_eval
    monkeypatch.setattr(run_eval, 'Session', lambda *args: nullcontext(db))
    with pytest.raises(ValueError, match='No runbooks'):
        run_eval.evaluate()


def test_evaluation_writes_measured_results(db, monkeypatch, tmp_path):
    from contextlib import nullcontext
    from evaluation import run_eval
    from app.services.knowledge import ingest_file
    for path in Path('sample_docs').glob('*.md'):
        ingest_file(db, path)
    monkeypatch.setattr(run_eval, 'Session', lambda *args: nullcontext(db))
    output = tmp_path / 'nested' / 'results.json'
    monkeypatch.setenv('EVAL_OUTPUT', str(output))
    result = run_eval.evaluate()
    assert result['mode'] == 'live_openai_pgvector'
    assert result['labeled_examples'] == 10
    assert len(result['unmatched_examples']) == 2
    assert result['recall_at_3'] == result['hits'] / 10
    assert json.loads(output.read_text()) == result
