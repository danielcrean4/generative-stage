"""tools/public_check.sh: a planted denylisted line fails the scan, a clean tree and the denylist file itself pass."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[2] / "tools"
PLANTED = "see the secret-project repo"
DENYLIST = "# test list\n\nsecret.project\n" + r"\bzeph\b" + "\n"


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / "tools").mkdir()
    shutil.copy(TOOLS / "public_check.sh", tmp_path / "tools" / "public_check.sh")
    (tmp_path / "tools" / "public_denylist.txt").write_text(DENYLIST)
    (tmp_path / "ok.txt").write_text("nothing to see here\n")
    git(tmp_path, "init", "-q")
    git(tmp_path, "-c", "user.name=t", "-c", "user.email=t@example.com", "add", ".")
    git(tmp_path, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "base")
    return tmp_path


def run(repo: Path, *args: str, private: Path | None = None) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "GENSTAGE_PRIVATE_DENYLIST": str(private or repo / "no-private-list"),
           "GENSTAGE_PUBLIC_CHECK_TRACKED_ONLY": "1"}
    return subprocess.run(
        ["bash", str(repo / "tools" / "public_check.sh"), *args],
        cwd=repo, capture_output=True, text=True, check=False, env=env,
    )


def test_a_clean_tree_passes_and_the_denylist_is_not_scanned(repo: Path) -> None:
    done = run(repo)
    assert done.returncode == 0, done.stdout + done.stderr


def test_a_planted_line_fails_with_file_and_line(repo: Path) -> None:
    (repo / "ok.txt").write_text("fine\n" + PLANTED + "\n")
    git(repo, "add", "ok.txt")
    done = run(repo)
    assert done.returncode == 1
    assert done.stdout.startswith("ok.txt:2:")


def test_word_boundary_patterns_and_case(repo: Path) -> None:
    name = "zeph"
    (repo / "ok.txt").write_text(f"{name}rius\nthe {name.upper()} case\n")
    git(repo, "add", "ok.txt")
    done = run(repo)
    assert done.returncode == 1
    assert "ok.txt:2:" in done.stdout and "ok.txt:1:" not in done.stdout


def test_diff_mode_looks_only_at_added_lines(repo: Path) -> None:
    (repo / "old.txt").write_text(PLANTED + "\n")
    git(repo, "add", "old.txt")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "old hit")
    base = git(repo, "rev-parse", "HEAD").strip()
    assert run(repo, "--diff", base).returncode == 0  # the old hit is not new
    (repo / "old.txt").write_text(PLANTED + "\nmore\n" + PLANTED + "\n")
    done = run(repo, "--diff", base)
    assert done.returncode == 1
    assert done.stdout.strip().splitlines() == [f"old.txt:3:{PLANTED}"]


def test_the_private_list_outside_the_repo_is_read_too(repo: Path, tmp_path_factory: pytest.TempPathFactory) -> None:
    private = tmp_path_factory.mktemp("private") / "private_denylist.txt"
    private.write_text("# names too private to list in the repo\nhidden-name\n")
    (repo / "ok.txt").write_text("a hidden-name here\n")
    git(repo, "add", "ok.txt")
    assert run(repo).returncode == 0  # the tracked list alone does not know it
    done = run(repo, private=private)
    assert done.returncode == 1 and done.stdout.startswith("ok.txt:1:")


def test_a_missing_private_list_refuses_unless_asked_for_tracked_only(repo: Path) -> None:
    env = {**os.environ, "GENSTAGE_PRIVATE_DENYLIST": str(repo / "nowhere")}
    env.pop("GENSTAGE_PUBLIC_CHECK_TRACKED_ONLY", None)
    done = subprocess.run(["bash", str(repo / "tools" / "public_check.sh")], cwd=repo, capture_output=True, text=True,
                          check=False, env=env)
    assert done.returncode == 2 and "TRACKED_ONLY" in done.stderr
