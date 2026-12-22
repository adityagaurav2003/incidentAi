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

    from app.services.knowledge import ingest_file
    from evaluation import run_eval

    for path in Path('sample_docs').glob('*.md'):
        ingest_file(db, path)
    monkeypatch.setattr(run_eval, 'Session', lambda *args: nullcontext(db))
    output = tmp_path / 'nested' / 'results.json'
    monkeypatch.setenv('EVAL_OUTPUT', str(output))
    result = run_eval.evaluate()
    assert result['mode'] == 'live_openai_pgvector'
    assert result['labeled_examples'] == 31
    assert result['negative_examples'] == len(result['unmatched_examples']) == 6
    assert result['recall_at_3'] == round(result['hits'] / 31, 4)
    assert set(result['by_style']) == {'direct', 'real_log', 'paraphrase'}
    assert 0 <= result['mrr'] <= result['recall_at_3']
    assert json.loads(output.read_text()) == result
