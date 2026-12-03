"""Explicit live retrieval evaluation, with optional private LangSmith traces."""
import json
import os
import sys
from pathlib import Path
from uuid import UUID, uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy.orm import Session
from sqlalchemy import select, func
from langsmith import traceable
from app.ai.tracing import investigation_tracing, trace_metadata
from app.core.config import get_settings
from app.db.session import get_engine
from app.models import KnowledgeDocument
from app.services.knowledge import retrieve


def source_name(source: str) -> str:
    # A shared DB may be seeded on Windows and evaluated in a Linux container.
    return source.replace('\\', '/').rsplit('/', 1)[-1]


@traceable(name='retrieval_evaluation', run_type='chain')
def evaluate():
    dataset = Path(__file__).with_name('dataset.jsonl')
    examples = [json.loads(line) for line in dataset.read_text().splitlines() if line.strip()]
    hits = total = 0
    misses = []
    unmatched = []
    with Session(get_engine()) as db:
        if not db.scalar(select(func.count()).select_from(KnowledgeDocument).where(KnowledgeDocument.owner_id.is_(None))):
            raise ValueError('No runbooks indexed. Run scripts/seed_runbooks.py first.')
        for example in examples:
            results = retrieve(db, example['query'], UUID(int=0), k=3, runbooks_only=True)
            sources = [source_name(db.get(KnowledgeDocument, UUID(item['document_id'])).source) for item in results]
            if example['expected_source'] is None:
                unmatched.append({'query': example['query'], 'top_score': results[0]['score'] if results else 0, 'sources': sources})
                continue
            total += 1
            if example['expected_source'] in sources:
                hits += 1
            else:
                misses.append(example['expected_source'])
    if not total:
        raise ValueError('Evaluation dataset needs at least one labeled example')
    result = {'mode': 'live_openai_pgvector', 'recall_at_3': hits / total, 'hits': hits, 'labeled_examples': total, 'misses': misses, 'unmatched_examples': unmatched}
    trace_metadata(recall_at_3=hits / total, evaluation_hits=hits, labeled_examples=total)
    output = Path(os.environ.get('EVAL_OUTPUT', str(Path(__file__).with_name('results.json'))))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))
    return result


if __name__ == '__main__':
    with investigation_tracing('evaluation-' + str(uuid4())):
        evaluate()
