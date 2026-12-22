"""Explicit live retrieval evaluation, with optional private LangSmith traces.

Metrics
- recall@1 / recall@3 / MRR over labeled queries, overall and per query style
  (direct = close to runbook wording, real_log = realistic log line,
  paraphrase = human description with little shared vocabulary).
- negative rejection: share of queries with no matching runbook whose top score
  stays below RELEVANCE_THRESHOLD, i.e. the workflow would correctly treat the
  evidence as insufficient instead of citing an unrelated runbook.
"""

import json
import os
import sys
from collections import defaultdict
from pathlib import Path
from uuid import UUID, uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from langsmith import traceable
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.tracing import investigation_tracing, trace_metadata
from app.config import get_settings
from app.db import get_engine
from app.models import KnowledgeDocument
from app.services.knowledge import retrieve


def source_name(source: str) -> str:
    # A shared DB may be seeded on Windows and evaluated in a Linux container.
    return source.replace('\\', '/').rsplit('/', 1)[-1]


def _ratio(numerator: float, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


@traceable(name='retrieval_evaluation', run_type='chain')
def evaluate():
    dataset = Path(__file__).with_name('dataset.jsonl')
    examples = [json.loads(line) for line in dataset.read_text(encoding='utf-8').splitlines() if line.strip()]
    threshold = get_settings().relevance_threshold
    by_style = defaultdict(lambda: {'total': 0, 'hit_at_1': 0, 'hit_at_3': 0, 'reciprocal_rank': 0.0})
    misses, negatives = [], []
    with Session(get_engine()) as db:
        if not db.scalar(
            select(func.count()).select_from(KnowledgeDocument).where(KnowledgeDocument.incident_id.is_(None))
        ):
            raise ValueError('No runbooks indexed. Run scripts/seed_runbooks.py first.')
        for example in examples:
            results = retrieve(db, example['query'], k=3, runbooks_only=True)
            sources = [source_name(db.get(KnowledgeDocument, UUID(item['document_id'])).source) for item in results]
            top_score = round(results[0]['score'], 4) if results else 0.0
            if example['expected_source'] is None:
                negatives.append(
                    {
                        'query': example['query'],
                        'top_score': top_score,
                        'sources': sources,
                        'rejected': top_score < threshold,
                    }
                )
                continue
            stats = by_style[example.get('style', 'unspecified')]
            stats['total'] += 1
            expected = example['expected_source']
            # Several chunks of one document can rank; the rank is its first appearance.
            ranked = list(dict.fromkeys(sources))
            if expected in ranked:
                rank = ranked.index(expected) + 1
                stats['hit_at_1'] += rank == 1
                stats['hit_at_3'] += 1
                stats['reciprocal_rank'] += 1 / rank
            else:
                misses.append({'query': example['query'], 'expected': expected, 'got': ranked, 'top_score': top_score})
    total = sum(s['total'] for s in by_style.values())
    if not total:
        raise ValueError('Evaluation dataset needs at least one labeled example')
    hit1 = sum(s['hit_at_1'] for s in by_style.values())
    hit3 = sum(s['hit_at_3'] for s in by_style.values())
    rr = sum(s['reciprocal_rank'] for s in by_style.values())
    rejected = sum(n['rejected'] for n in negatives)
    result = {
        'mode': 'live_openai_pgvector',
        'embedding_model': get_settings().embedding_model,
        'relevance_threshold': threshold,
        'labeled_examples': total,
        'hits': hit3,
        'recall_at_1': _ratio(hit1, total),
        'recall_at_3': _ratio(hit3, total),
        'mrr': _ratio(rr, total),
        'by_style': {
            style: {
                'examples': s['total'],
                'recall_at_1': _ratio(s['hit_at_1'], s['total']),
                'recall_at_3': _ratio(s['hit_at_3'], s['total']),
                'mrr': _ratio(s['reciprocal_rank'], s['total']),
            }
            for style, s in sorted(by_style.items())
        },
        'negative_examples': len(negatives),
        'negative_rejection_rate': _ratio(rejected, len(negatives)),
        'misses': misses,
        'unmatched_examples': negatives,
    }
    trace_metadata(
        recall_at_3=result['recall_at_3'],
        mrr=result['mrr'],
        negative_rejection_rate=result['negative_rejection_rate'],
        labeled_examples=total,
    )
    output = Path(os.environ.get('EVAL_OUTPUT', str(Path(__file__).with_name('results.json'))))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result, indent=2))
    return result


if __name__ == '__main__':
    with investigation_tracing('evaluation-' + str(uuid4())):
        evaluate()
