"""Run from repository root: python scripts/seed_runbooks.py."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy.orm import Session
from app.db.session import get_engine
from app.services.knowledge import ingest_file


def seed():
    with Session(get_engine()) as db:
        for path in sorted(Path('sample_docs').glob('*.md')):
            ingest_file(db, path)
        db.commit()
    print('Indexed 10 runbooks (deduplicated). Demo mode uses local lexical retrieval; live mode generates OpenAI embeddings.')


if __name__ == '__main__':
    seed()
