"""Run backup.sh and restore.sh on a filled database, with the real PostgreSQL tools.

Only `docker compose` is replaced: its service commands run on the test server.
"""

import os
import shutil
import subprocess
import sys
import tarfile
from collections.abc import Callable
from pathlib import Path
from uuid import uuid4

import demo_helpers
import pytest
from conftest import on_server
from demo_helpers import backend, run
from sqlalchemy import create_engine, make_url, text

pytestmark = pytest.mark.skipif(
    sys.platform != "linux" or shutil.which("docker") is None,
    reason="The PostgreSQL tools run in Docker on the network of the host",
)
empty_database = demo_helpers.empty_database
# Both name network addresses, or help to. No backup may keep them.
PRIVATE = {"assistant_address_keys", "login_limits"}

# Called as: docker --log-level=error compose --env-file ENV -f FILE COMMAND ...
FAKE_COMPOSE = r"""#!/usr/bin/env bash
set -euo pipefail
shift 6
case $1 in
config) ;;
exec)
    exec "$REAL_DOCKER" run --rm -i --network host -e PGPORT -e POSTGRES_DB \
        -e POSTGRES_USER -e POSTGRES_PASSWORD "$POSTGRES_IMAGE" "${@:4}" ;;
run)
    shift
    while [[ $1 == -* ]]; do if [[ $1 == --pull ]]; then shift; fi; shift; done
    if [[ $1 == photos ]]; then exec tar -C "$PHOTOS" "${@:2}"; fi
    if [[ -n ${INTERRUPT:-} ]]; then kill -s "$INTERRUPT" "$PPID"; exit; fi
    cd "$BACKEND" && exec "${@:2}" ;;
ps) echo api ;;
stop | start) echo "$*" >> "$SERVICES" ;;
up)
    echo "wait for ${!#}" >> "$SERVICES"
    exit "${API_STATUS:-0}" ;;
*) exit 64 ;;
esac
"""


@pytest.fixture
def script(
    empty_database: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Callable[..., str]:
    """Run a script of the server beside a migrated and filled database."""
    assert run("alembic", "upgrade", "head")[0] == 0
    on_database(
        "INSERT INTO login_limits VALUES ('198.51.100.7', now(), 1)",
        "INSERT INTO assistant_address_keys VALUES (current_date, 'secret')",
        "INSERT INTO assistant_daily_turns VALUES (current_date, gen_random_uuid(), 1)",
    )
    release = tmp_path / "state" / "releases" / "test"
    for folder in (release, tmp_path / "photos", tmp_path / "bin"):
        folder.mkdir(parents=True)
    (tmp_path / "state" / "active").write_text("test\n")
    (tmp_path / "photos" / "bike.webp").write_bytes(b"photo")
    compose = (backend.parent / "compose.prod.yaml").read_text()
    (release / "compose.prod.yaml").write_text(compose)
    url = make_url(os.environ["DATABASE_URL"])
    for name, value in {
        "REAL_DOCKER": shutil.which("docker"),
        "POSTGRES_IMAGE": compose.split("&postgres-image ")[1].split()[0],
        "POSTGRES_DB": url.database,
        "POSTGRES_USER": url.username,
        "POSTGRES_PASSWORD": url.password or "unused",
        "PGPORT": url.port or 5432,
        "PHOTOS": tmp_path / "photos",
        "SERVICES": tmp_path / "services",
        "BACKEND": backend,
        "TORI_DEPLOY_DIR": tmp_path / "state",
        "TORI_ENV_FILE": "/dev/null",
        "PATH": f"{tmp_path / 'bin'}:{Path(sys.executable).parent}:{os.environ['PATH']}",
    }.items():
        monkeypatch.setenv(name, str(value))
    docker = tmp_path / "bin" / "docker"
    docker.write_text(FAKE_COMPOSE)
    docker.chmod(0o755)
    # Tests that run at the same moment share a server and name databases by the time.
    monkeypatch.setenv("STAMP", str(uuid4().int)[:14])
    clock = tmp_path / "bin" / "date"
    clock.write_text('#!/bin/sh\necho "$STAMP"\n')
    clock.chmod(0o755)

    def call(name: str, *arguments: str, fails: bool = False) -> str:
        done = subprocess.run(
            [backend.parent / name, *arguments],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        assert (done.returncode != 0) == fails, done.stderr
        return (done.stderr if fails else done.stdout).strip()

    return call


def on_database(*statements: str, name: str | None = None) -> dict[str, int]:
    """Run the statements, then count the rows of every table that has any."""
    url = make_url(os.environ["DATABASE_URL"])
    engine = create_engine(url.set(database=name or url.database))
    try:
        with engine.begin() as db:
            for statement in statements:
                db.execute(text(statement))
            tables = db.scalars(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
            ).all()
            counts = {
                table: db.scalar(text(f'SELECT count(*) FROM "{table}"')) or 0
                for table in tables
            }
    finally:
        engine.dispose()
    return {table: count for table, count in counts.items() if count}


def without(counts: dict[str, int], tables: set[str]) -> dict[str, int]:
    assert tables <= counts.keys()
    return {table: count for table, count in counts.items() if table not in tables}


def test_a_backup_restores_everything_but_the_rows_about_addresses(
    script: Callable[..., str],
) -> None:
    filled = on_database()
    backup = script("backup.sh")
    rehearsal = f"rehearsal_{uuid4().hex}"
    try:
        script("restore.sh", backup, rehearsal)
        assert on_database(name=rehearsal) == without(filled, PRIVATE)
        assert on_database() == filled
    finally:
        on_server(f"DROP DATABASE IF EXISTS {rehearsal}")


def test_a_day_of_deployments_does_not_push_out_the_nightly_backups(
    script: Callable[..., str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backups = tmp_path / "state" / "backups"
    backups.mkdir()
    nights = [f"tori-202612{day}T020000Z-night0.tar" for day in range(10, 25)]
    deployments = [f"tori-20261224T{hour}0000Z-deploy.tar" for hour in range(10, 22)]
    for name in nights + deployments:
        (backups / name).touch()
    monkeypatch.setenv("STAMP", "20261225T020000Z")
    newest = Path(script("backup.sh")).name
    # The seven newest, and the last one of each of the seven newest days.
    kept = {newest, *deployments[-6:], *nights[-6:-1]}
    assert {file.name for file in backups.glob("*.tar")} == kept


def test_the_replaced_database_keeps_no_rows_about_addresses(
    script: Callable[..., str], tmp_path: Path
) -> None:
    filled = on_database()
    backup = script("backup.sh")
    later = "INSERT INTO login_limits VALUES ('198.51.100.8', now(), 1)"
    on_database(later)
    message = script("restore.sh", backup, "--live")
    kept = message.split()[-1].rstrip(".")
    assert kept.startswith("before_restore_")
    try:
        assert on_database() == without(filled, PRIVATE)
        # Its key and the hashes would still name the addresses of that day.
        assert on_database(name=kept) == without(
            filled, PRIVATE | {"assistant_daily_turns"}
        )
        services = (tmp_path / "services").read_text().splitlines()
        assert services == ["stop api", "start api", "wait for api"]
    finally:
        on_server(f"DROP DATABASE IF EXISTS {kept}")


def test_a_restore_does_not_bring_back_ended_access(
    script: Callable[..., str],
) -> None:
    later = "now() + interval '1 day'"
    on_database(
        "INSERT INTO sessions (token_hash, user_id, role, expires_at)"
        f" SELECT 'old', id, role, {later} FROM users LIMIT 1",
        "INSERT INTO guest_sessions (id, token_hash, expires_at)"
        f" VALUES (gen_random_uuid(), 'old', {later})",
        "INSERT INTO order_access_grants"
        f" SELECT 'old', id, {later} FROM orders LIMIT 1",
        "INSERT INTO mail_proofs (id, purpose, email, expires_at)"
        f" SELECT gen_random_uuid(), purpose, 'old@example.test', {later}"
        " FROM unnest(ARRAY['staff_invite', 'reset', 'password_changed']) AS purpose",
    )
    backup = script("backup.sh")
    message = script("restore.sh", backup, "--live")
    try:
        engine = create_engine(os.environ["DATABASE_URL"])
        with engine.connect() as db:
            for table in ("sessions", "guest_sessions", "order_access_grants"):
                held = text(f"SELECT count(*) FROM {table} WHERE token_hash = 'old'")
                assert db.scalar(held) == 0, table
            usable = "SELECT purpose FROM mail_proofs WHERE used_at IS NULL AND email = 'old@example.test'"
            # A notice opens nothing and still has to go out.
            assert db.scalars(text(usable)).all() == ["password_changed"]
            guests = db.scalar(text("SELECT count(*) FROM guest_sessions"))
        engine.dispose()
        assert (
            guests
            == on_database(name=message.split()[-1].rstrip("."))["guest_sessions"]
        )
    finally:
        on_server(f"DROP DATABASE IF EXISTS {message.split()[-1].rstrip('.')}")


def test_a_restore_is_not_called_done_while_the_site_is_down(
    script: Callable[..., str], monkeypatch: pytest.MonkeyPatch
) -> None:
    backup = script("backup.sh")
    monkeypatch.setenv("API_STATUS", "1")
    kept = f"before_restore_{os.environ['STAMP']}"
    try:
        message = script("restore.sh", backup, "--live", fails=True)
        # The data was swapped, so the way back has to be named.
        assert f"kept as {kept}" in message
        assert "does not answer" in message
        assert exists(kept)
    finally:
        on_server(f"DROP DATABASE IF EXISTS {kept}")


def exists(name: str) -> bool:
    engine = create_engine(os.environ["TORI_TEST_DATABASE_URL"])
    try:
        with engine.connect() as db:
            found = text("SELECT count(*) FROM pg_database WHERE datname = :name")
            return bool(db.scalar(found, {"name": name}))
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    ("live", "newer"), [(False, False), (True, False), (True, True)]
)
def test_a_failed_restore_leaves_no_copy_of_the_data(
    script: Callable[..., str], tmp_path: Path, live: bool, newer: bool
) -> None:
    if newer:
        on_database("UPDATE alembic_version SET version_num = 'f_from_a_newer_release'")
    backup = Path(script("backup.sh"))
    if not newer:  # A backup that was cut off while it was copied.
        with tarfile.open(backup) as whole:
            whole.extractall(tmp_path / "parts", filter="data")
        dump = tmp_path / "parts" / "database.dump"
        os.truncate(dump, dump.stat().st_size // 2)
        with tarfile.open(backup, "w") as cut:
            for part in ("database.dump", "photos.tar"):
                cut.add(tmp_path / "parts" / part, part)
    filled = on_database()
    rehearsal = f"rehearsal_{uuid4().hex}"
    copy = f"restore_{os.environ['STAMP']}" if live else rehearsal
    try:
        target = "--live" if live else rehearsal
        message = script("restore.sh", str(backup), target, fails=True)
        assert "live database was not changed" in message
        assert not exists(copy)
        assert on_database() == filled
        assert not (tmp_path / "services").exists()
    finally:
        on_server(f"DROP DATABASE IF EXISTS {copy}")


@pytest.mark.parametrize("signal", ["HUP", "INT", "TERM"])
def test_an_interrupted_restore_leaves_no_copy_of_the_data(
    script: Callable[..., str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    signal: str,
) -> None:
    backup = script("backup.sh")
    filled = on_database()
    copy = f"restore_{os.environ['STAMP']}"
    monkeypatch.setenv("INTERRUPT", signal)
    try:
        message = script("restore.sh", backup, "--live", fails=True)
        assert "live database was not changed" in message
        assert not exists(copy)
        assert not list((tmp_path / "state").glob(".restore.*"))
        assert on_database() == filled
    finally:
        on_server(f"DROP DATABASE IF EXISTS {copy}")


def test_a_rehearsal_never_drops_a_database_that_was_there(
    script: Callable[..., str],
) -> None:
    backup = script("backup.sh")
    name = f"rehearsal_{uuid4().hex}"
    on_server(f"CREATE DATABASE {name}")
    try:
        assert "already exists" in script("restore.sh", backup, name, fails=True)
        assert exists(name)
    finally:
        on_server(f"DROP DATABASE {name}")
