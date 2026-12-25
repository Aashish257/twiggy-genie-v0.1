"""Validate the official dataset and seed the database configured by DATABASE_URL.

Run the migrations first. Use --check to validate the files without a database.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.exc import SQLAlchemyError  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.dataset import DatasetError, load_dataset  # noqa: E402
from app.seed import SeedError, seed  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="validate the files only")
    arguments = parser.parse_args()
    try:
        dataset = load_dataset()
        print(
            f"Dataset valid: {len(dataset.restaurants)} restaurants, "
            f"{len(dataset.dishes)} dishes, {len(dataset.intents)} intents"
        )
        if arguments.check:
            return 0
        engine = create_engine(get_settings().database_url)
        with Session(engine) as session, session.begin():
            result = seed(session, dataset)
    except (DatasetError, SeedError, SQLAlchemyError) as error:
        # The database's own message, without the thousands of bound values.
        reason = getattr(error, "orig", None) or error
        print(f"Seeding failed, nothing was changed:\n{reason}", file=sys.stderr)
        return 1
    print(
        f"Database verified: {result.inserted} inserted, {result.updated} updated, "
        f"{result.unchanged} unchanged"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
