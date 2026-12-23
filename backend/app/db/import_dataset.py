"""CLI entrypoint for importing the official Twiggy Genie dataset.

Usage (from backend/):
    python -m app.db.import_dataset --format json
    python -m app.db.import_dataset --format csv
"""

import argparse
import json
from pathlib import Path
import sys

from app.core.config import PROJECT_ROOT
from app.db.session import get_session_factory
from app.services.dataset_importer import import_dataset


def main() -> int:
    parser = argparse.ArgumentParser(description="Import Twiggy Genie dataset into DB")
    parser.add_argument(
        "--dataset-dir",
        type=Path,
        default=PROJECT_ROOT / "data" / "raw" / "twiggy_genie_v1",
        help="Path to extracted twiggy_genie_v1 directory",
    )
    parser.add_argument(
        "--format",
        choices=("auto", "json", "csv"),
        default="auto",
        help="Source file format to import",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=PROJECT_ROOT / "data" / "processed" / "import_report.json",
        help="Output path for JSON import report",
    )
    args = parser.parse_args()

    session_factory = get_session_factory()
    with session_factory() as db:
        report = import_dataset(
            db,
            args.dataset_dir,
            source_format=args.format,
            report_path=args.report,
        )

    print(json.dumps(report.to_dict(), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
