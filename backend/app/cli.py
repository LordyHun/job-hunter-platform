"""Setup commands. See README.md."""

import argparse
import getpass
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app import cv_profile
from app.auth import password_hash
from app.db import SessionLocal
from app.importer import import_prompt, import_tracker
from app.models import User


def create_user(db, args) -> None:
    if db.scalar(select(User.id)):
        sys.exit(
            "There is already a user. Scout runs use that person's own Claude and ChatGPT "
            "logins, which may not run other people's searches. More users need API keys first."
        )
    ZoneInfo(args.timezone)
    password = getpass.getpass("Choose a password: ")
    if len(password) < 10:
        sys.exit("Use at least 10 characters")
    db.add(
        User(
            username=args.username,
            password_hash=password_hash.hash(password),
            timezone=args.timezone,
        )
    )
    db.commit()
    print(f"Created {args.username}")


def import_folder(db, args) -> None:
    user = db.scalar(select(User))
    if not user:
        sys.exit("Create a user first")
    trackers = sorted(args.folder.glob("*.xlsx"), key=lambda p: p.stat().st_mtime)
    if trackers:
        for line in import_tracker(db, user, trackers[-1]):
            print("-", line)
    for prompt in args.folder.glob("*.md"):
        print("-", import_prompt(db, user, prompt, args.feed_keywords))


def import_cv(db, args) -> None:
    user = db.scalar(select(User))
    if not user:
        sys.exit("Create a user first")
    try:
        imported = cv_profile.from_folder(args.folder)
        if not args.dry_run:
            cv_profile.save(db, user, imported.profile)
    except cv_profile.ProfileProblem as e:
        sys.exit(str(e))
    profile = imported.profile
    print(
        f"{'Would import' if args.dry_run else 'Imported'} {len(profile.jobs)} jobs and "
        f"{len(profile.roles)} templates ({', '.join(profile.roles) or 'none'})"
    )
    for note in imported.notes:
        print("-", note)


def main() -> None:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(required=True)

    create = commands.add_parser("create-user")
    create.add_argument("username")
    create.add_argument("--timezone", default="UTC")
    create.set_defaults(run=create_user)

    import_ = commands.add_parser("import", help="import a folder with the old tracker and prompt")
    import_.add_argument("folder", type=Path)
    import_.add_argument("--feed-keywords", default="")
    import_.set_defaults(run=import_folder)

    cv = commands.add_parser(
        "import-cv", help="replace the detailed profile with cv-gen's main.json, jobs and roles"
    )
    cv.add_argument("folder", type=Path)
    cv.add_argument("--dry-run", action="store_true", help="check and count, but save nothing")
    cv.set_defaults(run=import_cv)

    args = parser.parse_args()
    with SessionLocal() as db:
        args.run(db, args)


if __name__ == "__main__":
    main()
