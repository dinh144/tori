"""Run the deployment scripts beside a stand-in for Docker that only notes its calls."""

import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    sys.platform != "linux", reason="The scripts run on the Linux server"
)
root = Path(__file__).resolve().parents[2]
Script = Callable[..., subprocess.CompletedProcess[str]]
restarted = "start shop-api-1 shop-payment-worker-1 shop-mail-worker-1\n"


@pytest.fixture
def script(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Script:
    docker = tmp_path / "bin" / "docker"
    docker.parent.mkdir()
    docker.write_text('#!/bin/sh\necho "$*" >> "$CALLS"\n')
    docker.chmod(0o755)
    for release in ("new", "old"):
        migrations = "backend/migrations/versions"
        folder = tmp_path / "state" / "releases" / release / migrations
        folder.mkdir(parents=True)
        (folder / "f_both.py").touch()
        if release == "new":
            (folder / "f_only_new.py").touch()
    for name, value in {
        "PATH": f"{docker.parent}:{os.environ['PATH']}",
        "CALLS": tmp_path / "calls",
        "TORI_DEPLOY_DIR": tmp_path / "state",
        "TORI_ENV_FILE": "/dev/null",
        "COMPOSE_PROJECT_NAME": "shop",
    }.items():
        monkeypatch.setenv(name, str(value))

    def call(path: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [path, *arguments],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )

    return call


def test_a_second_rollback_does_not_bring_the_newer_release_back(
    script: Script, tmp_path: Path
) -> None:
    active = tmp_path / "state" / "active"
    active.write_text("new\nold\n")
    first = script(root / "rollback.sh")
    assert first.returncode == 0, first.stderr
    assert active.read_text() == "old\nnew\n"

    # It would start without its migrations, on a database that may have been
    # restored to the older release since.
    (tmp_path / "calls").unlink()
    second = script(root / "rollback.sh")
    assert second.returncode == 1
    assert "./deploy.sh new" in second.stderr
    assert active.read_text() == "old\nnew\n"
    calls = (tmp_path / "calls").read_text()
    assert calls.endswith(restarted)
    assert " up " not in calls and " stop " not in calls


@pytest.mark.parametrize("blocked", ["none", "enrolled", "legacy_reminder"])
def test_rollback_parks_workshop_reminders_and_protects_sign_in(
    script: Script, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, blocked: str
) -> None:
    active = tmp_path / "state" / "active"
    active.write_text("new\nold\n")
    migrations = tmp_path / "state/releases/new/backend/migrations/versions"
    (migrations / "f_two_step.py").touch()
    (migrations / "f_workshop_reminders.py").touch()
    docker = tmp_path / "bin" / "docker"
    docker.write_text(
        docker.read_text()
        + """case "$*" in *psql*)
    query=$(cat)
    echo "$query" >> "$CALLS"
    case "$BLOCKED:$query" in
        enrolled:*two_step_factors*|legacy_reminder:*remind_workshop*) echo t;;
        *) echo f;;
    esac;;
esac
"""
    )
    monkeypatch.setenv("BLOCKED", blocked)

    done = script(root / "rollback.sh")
    calls = (tmp_path / "calls").read_text()
    assert calls.index("stop api mail-worker") < calls.index("FROM two_step_factors")
    assert "UPDATE outbox_jobs" not in calls and "DELETE FROM outbox_jobs" not in calls
    if blocked == "enrolled":
        assert done.returncode == 1
        assert "two-step sign-in factors" in done.stderr
        # The stopped containers go on with their own settings, whatever the file says.
        after = calls.split("FROM two_step_factors")[1]
        assert restarted in after
        assert " up " not in after
        assert active.read_text() == "new\nold\n"
    elif blocked == "legacy_reminder":
        assert done.returncode == 1
        assert "pending workshop reminders" in done.stderr
        assert active.read_text() == "new\nold\n"
    else:
        assert "job.kind = 'remind_test_ride'" in calls
        assert "job.kind = 'remind_workshop'" in calls
        assert done.returncode == 0, done.stderr
        assert active.read_text() == "old\nnew\n"


def test_the_deploy_entry_works_in_a_fresh_clone(
    script: Script, tmp_path: Path
) -> None:
    """The server of DEPLOY.md, section 2: a plain clone with main checked out."""

    def git(folder: Path, *arguments: str) -> str:
        author = ("-c", "user.name=test", "-c", "user.email=test@example.test")
        return subprocess.run(
            ["git", "-C", folder, *author, *arguments],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()

    github, server = tmp_path / "github", tmp_path / "server"
    github.mkdir()
    git(github, "init", "-q", "-b", "main")
    deploy = github / "deploy.sh"
    deploy.write_text(
        """#!/bin/sh
echo 'time="now" level=warning msg="The \\"hunter2\\" variable is not set."'
echo 'failed to read /srv/tori/.env.prod: line 2: unterminated quoted value "hunter2'
echo 'failed to read /srv/tori/.env.prod: Invalid template: "${hunter2"'
echo 'Docker Compose cannot read /srv/tori/.env.prod: look for an unmatched quote.'
echo "deployed $1"
"""
    )
    deploy.chmod(0o755)
    git(github, "add", ".")
    git(github, "commit", "-qm", "one")
    git(tmp_path, "clone", "-q", str(github), str(server))
    (server / ".tori-deploy").mkdir()
    (github / "new").touch()
    git(github, "add", ".")
    git(github, "commit", "-qm", "two")
    tip = git(github, "rev-parse", "HEAD")

    entry = tmp_path / "entry"
    text = (root / "deploy-entry.sh").read_text()
    for real, local in (
        ("/srv/tori", server),
        ("https://github.com/dinh144/tori.git", github),
    ):
        assert real in text
        text = text.replace(real, str(local))
    entry.write_text(text)
    entry.chmod(0o755)

    done = script(entry, tip)
    assert done.returncode == 0, done.stderr
    reason, last = done.stdout.splitlines()
    assert reason.startswith("Docker Compose cannot read")
    assert last == "deployed origin/main"
    assert git(server, "rev-parse", "HEAD", "origin/main").split() == [tip, tip]
    # The next run uses these files, so they are the new ones too.
    assert (server / "new").exists()


@pytest.mark.parametrize("refused", [False, True])
def test_a_rollback_ends_the_unconfirmed_stock_requests(
    script: Script, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, refused: bool
) -> None:
    active = tmp_path / "state" / "active"
    active.write_text("new\nold\n")
    migrations = tmp_path / "state/releases/new/backend/migrations/versions"
    (migrations / "f_stock_alerts.py").touch()
    if refused:
        (migrations / "f_warranty_photos.py").touch()
    docker = tmp_path / "bin" / "docker"
    docker.write_text(
        docker.read_text()
        + 'case "$*" in *psql*) cat >> "$CALLS"; echo "$FOUND";; esac\n'
    )
    monkeypatch.setenv("FOUND", "t" if refused else "f")
    done = script(root / "rollback.sh")
    calls = (tmp_path / "calls").read_text()
    if refused:
        # The release goes on running, so its open links must still work.
        assert done.returncode == 1
        assert "Not rolled back" in done.stderr
        assert "DELETE" not in calls
        assert active.read_text() == "new\nold\n"
    else:
        assert done.returncode == 0, done.stderr
        # Only once nothing can write a new one.
        assert calls.index("stop api mail-worker") < calls.index("DELETE FROM")
        assert active.read_text() == "old\nnew\n"


@pytest.fixture
def commit(tmp_path: Path) -> str:
    """The commit to deploy, already unpacked as the newer release."""
    found = subprocess.run(
        ["git", "-C", root, "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    releases = tmp_path / "state" / "releases"
    (releases / "new").rename(releases / found)
    return found


@pytest.mark.parametrize("problem", ["build", "blank", "malformed"])
def test_a_deployment_that_fails_before_the_switch_brings_the_services_back(
    script: Script,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    commit: str,
    problem: str,
) -> None:
    (tmp_path / "state" / "active").write_text(f"{commit}\nold\n")
    docker = tmp_path / "bin" / "docker"
    docker.write_text(
        docker.read_text()
        + """case "$PROBLEM:$*" in
    build:*" build api web") exit 1;;
    blank:*" config mail-worker") echo "      TORI_SMTP_HOST: ' '";;
    # Compose quotes the line it cannot read, and then refuses every command.
    malformed:*compose*) echo 'unterminated quoted value "hunter2'; echo hunter2 >&2; exit 1;;
esac
"""
    )
    monkeypatch.setenv("PROBLEM", problem)
    done = script(root / "deploy.sh", commit)
    calls = (tmp_path / "calls").read_text()
    assert done.returncode == 1
    assert calls.endswith(restarted)
    assert " up " not in calls
    if problem == "blank":
        assert "TORI_SMTP_" in done.stderr and " build " not in calls
    if problem == "malformed":
        assert "Docker Compose cannot read" in done.stderr and " build " not in calls
        assert "hunter2" not in done.stdout + done.stderr


def test_a_deployment_never_shows_a_piece_of_a_secret(
    script: Script, tmp_path: Path, commit: str
) -> None:
    """A value with a dollar sign, in a file that someone breaks during the build."""
    (tmp_path / "state" / "active").write_text(f"{commit}\nold\n")
    docker = tmp_path / "bin" / "docker"
    docker.write_text(
        docker.read_text()
        + """broken=$(sed '$d' "$CALLS" | grep -c ' build copilot$')
case "$*" in
    *compose*) [ "$broken" = 0 ] || { echo 'unterminated quoted value "hunter2' >&2; exit 1; };;
esac
case "$*" in
    --log-level=error*) ;;
    *compose*) echo 'level=warning msg="The \\"hunter2\\" variable is not set."' >&2;;
esac
"""
    )
    done = script(root / "deploy.sh", commit)
    assert done.returncode == 1
    assert "hunter2" not in done.stdout + done.stderr
    assert "cut at a dollar sign" in done.stderr
    assert "Docker Compose cannot read" in done.stderr


def test_a_rollback_with_a_malformed_environment_file_stops_nothing(
    script: Script, tmp_path: Path
) -> None:
    active = tmp_path / "state" / "active"
    active.write_text("new\nold\n")
    migrations = tmp_path / "state/releases/new/backend/migrations/versions"
    (migrations / "f_two_step.py").touch()
    docker = tmp_path / "bin" / "docker"
    docker.write_text(
        docker.read_text() + 'case "$*" in *compose*) echo hunter2 >&2; exit 1;; esac\n'
    )
    done = script(root / "rollback.sh")
    assert done.returncode == 1
    assert "Docker Compose cannot read" in done.stderr
    assert "hunter2" not in done.stdout + done.stderr
    assert " stop " not in (tmp_path / "calls").read_text()
    assert active.read_text() == "new\nold\n"


@pytest.mark.parametrize("waiting", [False, True])
def test_recovery_keeps_an_older_mail_worker_off_renamed_reminders(
    script: Script,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    commit: str,
    waiting: bool,
) -> None:
    """The new release migrated and then did not start."""
    (tmp_path / "state" / "active").write_text("old\n\n")
    docker = tmp_path / "bin" / "docker"
    docker.write_text(
        docker.read_text()
        + """case "$*" in
    *psql*) cat >> "$CALLS"; echo "$WAITING";;
    *"$FAILING"*" up "*) exit 1;;
esac
"""
    )
    monkeypatch.setenv("WAITING", "t" if waiting else "f")
    monkeypatch.setenv("FAILING", f"releases/{commit}/")
    done = script(root / "deploy.sh", commit)
    calls = (tmp_path / "calls").read_text()
    assert done.returncode == 1
    assert "remind_workshop" in calls
    if waiting:
        assert calls.endswith("start shop-api-1 shop-payment-worker-1\n")
        assert "cannot handle the pending workshop reminders" in done.stderr
    else:
        assert calls.endswith(restarted)
