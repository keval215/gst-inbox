import os
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.accounts import verify_password
from app.models import Client, Invoice, User, UserClient

ROOT = Path(__file__).resolve().parent.parent


def cli(tmp_path, *args, stdin=None):
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{tmp_path / 'cli.db'}", "UPLOAD_DIR": str(tmp_path / "uploads"),
           "EXTRACTOR": "local", "PYTHONIOENCODING": "utf-8"}
    return subprocess.run([sys.executable, "-m", "app.cli", *args], cwd=ROOT, env=env, input=stdin,
                          capture_output=True, text=True, timeout=300)


def test_seed_demo_creates_the_logins_clients_and_invoices_and_is_safe_to_repeat(tmp_path):
    done = cli(tmp_path, "seed-demo", "--count", "6")
    assert done.returncode == 0, done.stderr
    assert "Admin@demo1" in done.stdout
    engine = create_engine(f"sqlite:///{tmp_path / 'cli.db'}")
    with Session(engine) as s:
        users = {u.username: u for u in s.scalars(select(User))}
        assert set(users) == {"admin", "asha", "ravi"} and users["admin"].role == "admin"
        assert verify_password("Asha@demo1", users["asha"].password_hash)
        assert s.scalar(select(func.count(Client.id))) == 3
        seen = {link.client_id for link in s.scalars(select(UserClient).where(UserClient.user_id == users["asha"].id))}
        assert len(seen) == 2
        loaded = s.scalar(select(func.count(Invoice.id)))
        assert loaded >= 1
    again = cli(tmp_path, "seed-demo", "--count", "6", "--if-empty")
    assert again.returncode == 0 and "Done" not in again.stdout
    with Session(engine) as s:
        assert s.scalar(select(func.count(Invoice.id))) == loaded and s.scalar(select(func.count(User.id))) == 3
    engine.dispose()


def test_create_user_checks_the_password_and_the_name(tmp_path):
    ok = cli(tmp_path, "create-user", "Meera", "--name", "Meera Shah", "--password", "Meera-pass1")
    assert ok.returncode == 0 and "Created Meera" in ok.stdout
    assert cli(tmp_path, "create-user", "meera", "--name", "Again", "--password", "Meera-pass1").returncode == 1
    weak = cli(tmp_path, "create-user", "ravi", "--name", "Ravi", "--password", "short")
    assert weak.returncode == 1 and "at least 8" in weak.stdout
    engine = create_engine(f"sqlite:///{tmp_path / 'cli.db'}")
    with Session(engine) as s:
        assert s.scalar(select(User.username)) == "meera"
    engine.dispose()
