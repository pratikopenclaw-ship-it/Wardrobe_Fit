"""FORK: scripts/backup.sh and scripts/restore.sh against a real Postgres (spec §1).

They need pg_dump, psql and rsync, so they only run with BACKUP_SCRIPT_TESTS=1.
"""

import os
import shutil
import subprocess
import uuid
from pathlib import Path
from urllib.parse import urlsplit

import pytest

SCRIPTS = Path(
    os.environ.get("BACKUP_SCRIPTS_DIR", Path(__file__).resolve().parents[2] / "scripts")
)
pytestmark = pytest.mark.skipif(
    os.environ.get("BACKUP_SCRIPT_TESTS") != "1"
    or not all(shutil.which(tool) for tool in ("pg_dump", "pg_restore", "psql", "rsync")),
    reason="needs BACKUP_SCRIPT_TESTS=1, pg_dump, psql and rsync",
)

SCHEMA = """
create table alembic_version (version_num text);
insert into alembic_version values ('a5d6e7f8a9b0');
create table users (id int);
create table clothing_items (id int, image_path text, thumbnail_path text, medium_path text,
                             original_image_path text);
create table item_images (id int, image_path text, thumbnail_path text, medium_path text);
create table outfits (id int);
create table wash_history (id int);
create table store_checks (id int);
insert into users values (1);
insert into clothing_items values (1, 'u/a.jpg', 'u/a_t.jpg', null, null);
insert into item_images values (1, 'u/b.jpg', null, null);
insert into outfits values (1), (2);
"""


class Stack:
    def __init__(self, tmp: Path):
        url = urlsplit(os.environ["TEST_DATABASE_URL"].replace("+asyncpg", ""))
        self.db = f"bk_{uuid.uuid4().hex[:8]}"
        self.env = os.environ | {
            "PGHOST": url.hostname,
            "PGPORT": str(url.port or 5432),
            "PGUSER": url.username or "postgres",
            "PGPASSWORD": url.password or "",
            "PGDATABASE": self.db,
            "BACKUP_DIR": str(tmp / "backup"),
            "DATA_DIR": str(tmp / "data"),
            "BACKUP_KEEP": "2",
        }
        self.backup = tmp / "backup"
        self.data = tmp / "data"
        self.backup.mkdir()
        for path in ("uploads/u/a.jpg", "uploads/u/a_t.jpg", "uploads/u/b.jpg", "private/me.jpg"):
            (self.data / path).parent.mkdir(parents=True, exist_ok=True)
            (self.data / path).write_text(path)
        self.psql("postgres", f'create database "{self.db}"')
        self.psql(self.db, SCHEMA)

    def psql(self, db: str, command: str) -> str:
        return subprocess.run(
            ["psql", "-X", "-v", "ON_ERROR_STOP=1", "-Atq", "-d", db, "-c", command],
            env=self.env,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def databases(self) -> set[str]:
        return set(self.psql("postgres", "select datname from pg_database").split())

    def run(self, script: str, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", str(SCRIPTS / script), *args],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=60,
        )

    def backups(self) -> list[Path]:
        return sorted(p for p in self.backup.iterdir() if p.name.startswith("20"))

    def drop(self):
        for name in self.databases():
            if name.startswith(self.db):
                self.psql("postgres", f'drop database "{name}" with (force)')


@pytest.fixture
def stack(tmp_path: Path):
    stack = Stack(tmp_path)
    yield stack
    stack.drop()


def ok(result: subprocess.CompletedProcess) -> str:
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def test_a_backup_holds_the_database_the_photos_and_a_manifest(stack):
    ok(stack.run("backup.sh"))
    [backup] = stack.backups()
    assert (backup / "db.dump").stat().st_size > 0
    assert (backup / "uploads/u/a.jpg").read_text() == "uploads/u/a.jpg"
    assert (backup / "private/me.jpg").exists()
    manifest = (backup / "manifest").read_text()
    assert "alembic=a5d6e7f8a9b0" in manifest
    assert "rows.outfits=2" in manifest
    assert "files.uploads=3" in manifest
    assert not list(stack.backup.glob(".partial-*"))


def test_unchanged_photos_are_shared_and_old_backups_go(stack):
    for _ in range(3):
        ok(stack.run("backup.sh"))
        # Names are by the second.
        subprocess.run(["sleep", "1.1"], check=True)
    first, second = stack.backups()
    assert len(stack.backups()) == 2
    assert (first / "uploads/u/a.jpg").stat().st_ino == (second / "uploads/u/a.jpg").stat().st_ino


def test_a_half_written_backup_is_cleaned_up_and_never_counted(stack):
    (stack.backup / ".partial-2026-01-01T000000Z").mkdir()
    (stack.backup / "notes").mkdir()
    ok(stack.run("backup.sh"))
    assert not (stack.backup / ".partial-2026-01-01T000000Z").exists()
    assert (stack.backup / "notes").exists()


def test_the_check_restores_into_a_scratch_database_and_removes_it(stack):
    ok(stack.run("backup.sh"))
    output = ok(stack.run("restore.sh", "check"))
    assert "passed" in output
    assert f"{stack.db}_restore_check" not in stack.databases()
    assert "passed" in (stack.backups()[0] / "restore-check").read_text()


def test_the_check_finds_a_lost_photo(stack):
    ok(stack.run("backup.sh"))
    (stack.backups()[0] / "uploads/u/b.jpg").unlink()
    result = stack.run("restore.sh", "check")
    assert result.returncode == 1
    assert "not in the backup: u/b.jpg" in result.stdout
    assert "failed" in (stack.backups()[0] / "restore-check").read_text()


def test_a_photo_missing_before_the_backup_is_only_reported(stack):
    (stack.data / "uploads/u/b.jpg").unlink()
    ok(stack.run("backup.sh"))
    assert "missing in the live folder too" in ok(stack.run("restore.sh", "check"))


def test_replace_needs_yes_and_keeps_the_old_database(stack):
    ok(stack.run("backup.sh"))
    name = stack.backups()[0].name
    stack.psql(stack.db, "insert into outfits values (3)")
    (stack.data / "uploads/u/a.jpg").unlink()
    (stack.data / "uploads/u/new.jpg").write_text("new")

    refused = stack.run("restore.sh", "replace", name)
    assert refused.returncode == 1
    assert stack.psql(stack.db, "select count(*) from outfits") == "3"

    ok(stack.run("restore.sh", "replace", name, "--yes"))
    assert stack.psql(stack.db, "select count(*) from outfits") == "2"
    [kept] = [n for n in stack.databases() if n.startswith(f"{stack.db}_before_")]
    assert stack.psql(kept, "select count(*) from outfits") == "3"
    assert (stack.data / "uploads/u/a.jpg").exists()
    assert (stack.data / "uploads/u/new.jpg").exists()


def test_replace_refuses_while_the_app_is_connected(stack):
    ok(stack.run("backup.sh"))
    holder = subprocess.Popen(
        ["psql", "-X", "-d", stack.db, "-c", "select pg_sleep(20)"],
        env=stack.env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(50):
            if (
                stack.psql(
                    "postgres",
                    f"select count(*) from pg_stat_activity where datname = '{stack.db}'",
                )
                != "0"
            ):
                break
            subprocess.run(["sleep", "0.1"], check=True)
        result = stack.run("restore.sh", "replace", stack.backups()[0].name, "--yes")
    finally:
        holder.kill()
    assert result.returncode == 1
    assert "Stop backend" in result.stdout
