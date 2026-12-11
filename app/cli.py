"""Command line: create users, reset passwords, load the demo data.

    python -m app.cli seed-demo [--count N] [--if-empty]
    python -m app.cli create-user USERNAME --name "Full Name" [--role admin|staff] [--clients 1,2]
    python -m app.cli reset-password USERNAME
"""

import argparse
import csv
import getpass
import sys
from pathlib import Path

from sqlalchemy import func, select

from app.accounts import hash_password, password_problem
from app.config import get_settings
from app.db import init_db, make_engine, make_session_factory
from app.main import seed_sample_clients
from app.models import Client, User, UserClient, UserRole
from app.services.ingest import ingest_files
from app.services.ocr import build_ocr_engine
from app.services.pipeline import build_pipeline

SAMPLES = Path(__file__).resolve().parent.parent / "samples"

# Demo accounts for the sample data only. Change or deactivate them before real use.
DEMO_USERS = [
    ("admin", "Admin User", UserRole.ADMIN, "Admin@demo1", []),
    ("asha", "Asha Menon", UserRole.STAFF, "Asha@demo1", ["Kaveri", "Sabarmati"]),
    ("ravi", "Ravi Kulkarni", UserRole.STAFF, "Ravi@demo1", ["Deccan"]),
]


def _session_factory():
    settings = get_settings()
    engine = make_engine(settings.database_url)
    init_db(engine)
    return settings, make_session_factory(engine)


def _create(session, username: str, name: str, role: str, password: str, client_ids: list[int]) -> User:
    user = User(username=username.lower(), full_name=name, role=role, password_hash=hash_password(password))
    session.add(user)
    session.flush()
    session.add_all(UserClient(user_id=user.id, client_id=c) for c in client_ids)
    return user


def create_user(args) -> int:
    _, factory = _session_factory()
    password = args.password or getpass.getpass("Password: ")
    if problem := password_problem(password):
        print(problem)
        return 1
    with factory() as session:
        if session.scalar(select(User).where(func.lower(User.username) == args.username.lower())):
            print(f"{args.username} already exists.")
            return 1
        ids = [int(c) for c in args.clients.split(",") if c.strip()] if args.clients else []
        _create(session, args.username, args.name, args.role, password, ids)
        session.commit()
    print(f"Created {args.username} ({args.role}).")
    return 0


def reset_password(args) -> int:
    _, factory = _session_factory()
    password = getpass.getpass("New password: ")
    if problem := password_problem(password):
        print(problem)
        return 1
    with factory() as session:
        user = session.scalar(select(User).where(func.lower(User.username) == args.username.lower()))
        if user is None:
            print(f"No user called {args.username}.")
            return 1
        user.password_hash = hash_password(password)
        session.commit()
    print("Password changed.")
    return 0


def seed_demo(args) -> int:
    settings, factory = _session_factory()
    with factory() as session:
        if args.if_empty and session.scalar(select(func.count(User.id))):
            return 0
        seed_sample_clients(session)
        clients = {c.gstin: c for c in session.scalars(select(Client))}
        users = {u.username: u for u in session.scalars(select(User))}
        for username, name, role, password, firms in DEMO_USERS:
            if username not in users:
                ids = [c.id for c in clients.values() if any(f in c.name for f in firms)]
                users[username] = _create(session, username, name, role, password, ids)
                print(f"  user {username} / {password} ({role})")
        session.commit()
        uploader = users["admin"].id

        manifest = SAMPLES / "manifest.csv"
        if not manifest.exists():
            print("No samples/ folder, so no sample invoices were loaded.")
            return 0
        rows = list(csv.DictReader(manifest.open(encoding="utf-8")))
        rows = rows[: args.count]
        ocr = build_ocr_engine(settings.ocr_engine, settings.tesseract_cmd, settings.liteparse_model_dir)
        pipeline = build_pipeline(settings, ocr)
        print(f"Reading {len(rows)} sample invoices ({pipeline.description}) ...", flush=True)
        by_client: dict[str, list[tuple[str, bytes]]] = {}
        for row in rows:
            path = SAMPLES / row["file"]
            by_client.setdefault(row["client_gstin"], []).append((path.name, path.read_bytes()))
        loaded = 0
        for gstin, files in by_client.items():
            client = clients.get(gstin)
            if client is None:
                continue
            results, rejected = ingest_files(session, client=client, files=files, upload_dir=settings.upload_dir,
                                             max_bytes=settings.max_upload_bytes, pipeline=pipeline, user_id=uploader)
            loaded += sum(1 for r in results if r.invoice and not r.already_uploaded)
            print(f"  {client.name}: {len(results)} documents", flush=True)
            for message in rejected:
                print("  skipped:", message)
    print(f"Done: {loaded} invoices loaded.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    demo = sub.add_parser("seed-demo", help="demo users, the sample clients and sample invoices")
    demo.add_argument("--count", type=int, default=150, help="how many sample invoices to load (default: all 150)")
    demo.add_argument("--if-empty", action="store_true", help="do nothing when users already exist")
    demo.set_defaults(run=seed_demo)

    create = sub.add_parser("create-user")
    create.add_argument("username")
    create.add_argument("--name", required=True)
    create.add_argument("--role", choices=["admin", "staff"], default="staff")
    create.add_argument("--clients", help="comma separated client ids a staff member can see")
    create.add_argument("--password", help="omit to be asked")
    create.set_defaults(run=create_user)

    reset = sub.add_parser("reset-password")
    reset.add_argument("username")
    reset.set_defaults(run=reset_password)

    args = parser.parse_args()
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
