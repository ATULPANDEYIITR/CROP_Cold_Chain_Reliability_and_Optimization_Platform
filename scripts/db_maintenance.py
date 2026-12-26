"""Offline SQLite maintenance commands for CROP."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from src.crop_platform.config import Settings
from src.crop_platform.maintenance import backup_database, restore_database, verify_database


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Back up, verify, or restore the CROP SQLite database."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    backup = subparsers.add_parser("backup", help="Create a verified non-overwriting snapshot.")
    backup.add_argument("--source", type=Path, help="Live database (defaults to CROP_DATABASE_PATH).")
    backup.add_argument("--destination", type=Path, required=True, help="New snapshot path.")

    verify = subparsers.add_parser("verify", help="Check SQLite integrity and foreign keys.")
    verify.add_argument("--database", type=Path, help="Database path (defaults to CROP_DATABASE_PATH).")

    restore = subparsers.add_parser("restore", help="Restore a verified snapshot while offline.")
    restore.add_argument("--snapshot", type=Path, required=True, help="Verified snapshot to restore.")
    restore.add_argument(
        "--destination", type=Path, help="Target database (defaults to CROP_DATABASE_PATH)."
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    default_database = Settings.from_env().database_path

    if args.command == "backup":
        result = backup_database(args.source or default_database, args.destination)
    elif args.command == "verify":
        result = verify_database(args.database or default_database)
    else:
        result = restore_database(args.snapshot, args.destination or default_database)

    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
