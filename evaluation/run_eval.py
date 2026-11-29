"""Actual Recall@3. Reports the retrieval mode; never substitutes demo for live."""
import json
import os
import sys
from pathlib import Path
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy.orm import Session
from app.core.config import get_settings
from app.db.session import get_engine
from app.models import KnowledgeDocument
from app.services.knowledge import retrieve


def source_name(source: str) -> str:
    # A shared DB may be seeded on Windows and evaluated in a Linux container.
    return source.replace('\\', '/').rsplit('/', 1)[-1]


def evaluate():
    examples = [json.loads(line) for line in Path('evaluation/dataset.jsonl').read_text().splitlines()]
    hits = total = 0
    misses = []
    unmatched = []
    with Session(get_engine()) as db:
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
    result = {'mode': 'demo_lexical' if get_settings().demo_mode else 'live_openai_pgvector', 'recall_at_3': hits / total, 'hits': hits, 'labeled_examples': total, 'misses': misses, 'unmatched_examples': unmatched}
    Path(os.environ.get('EVAL_OUTPUT', 'evaluation/results.json')).write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))
    return result


if __name__ == '__main__':
    evaluate()
