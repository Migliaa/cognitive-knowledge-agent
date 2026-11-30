import subprocess
from pathlib import Path

import pytest

from git_sandbox import commit, git, isolate_git, new_repository, run_hook


@pytest.fixture
def repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    isolate_git(monkeypatch)
    main = new_repository(tmp_path / "repo")
    git(main, "switch", "-q", "-c", "feature/other")
    commit(main, "other work")
    git(main, "switch", "-q", "main")
    return main


def check(directory: Path) -> subprocess.CompletedProcess[str]:
    result = run_hook(
        "check-worktree-base.py", {"hook_event_name": "SessionStart", "cwd": str(directory)}
    )
    assert result.returncode == 0, result.stderr
    return result


def add_worktree(repository: Path, *arguments: str) -> Path:
    tree = repository.parent / "tree"
    git(repository, "worktree", "add", "-q", *arguments[:-1], str(tree), arguments[-1])
    return tree


def forget_reflog(repository: Path, branch: str) -> None:
    git(repository, "reflog", "expire", "--expire=all", f"refs/heads/{branch}")


def test_worktree_check_is_silent_in_main_checkout(repository: Path) -> None:
    git(repository, "switch", "-q", "-c", "feature/stacked", "feature/other")

    assert check(repository).stdout == ""


def test_worktree_check_is_silent_outside_a_repository(tmp_path: Path) -> None:
    assert check(tmp_path).stdout == ""


@pytest.mark.parametrize("base", ["main", "origin/main"])
def test_worktree_check_accepts_branch_from_main(repository: Path, base: str) -> None:
    tree = add_worktree(repository, "-b", "feature/new", base)
    commit(tree, "own work")

    assert check(tree).stdout == ""


def test_worktree_check_accepts_branch_after_main_moves(repository: Path) -> None:
    tree = add_worktree(repository, "-b", "feature/new", "main")
    commit(tree, "own work")
    commit(repository, "main moves")

    assert check(tree).stdout == ""


def test_worktree_check_accepts_a_branch_with_a_child(repository: Path) -> None:
    tree = add_worktree(repository, "-b", "feature/new", "main")
    commit(tree, "own work")
    git(repository, "branch", "feature/child", "feature/new")

    assert check(tree).stdout == ""


@pytest.mark.parametrize("name", ["main", "origin/main"])
def test_worktree_check_accepts_main_itself(repository: Path, name: str) -> None:
    git(repository, "switch", "-q", "feature/other")
    tree = repository.parent / "tree"
    git(repository, "worktree", "add", "-q", "--detach", str(tree), name)

    assert check(tree).stdout == ""


def test_worktree_check_warns_about_branch_from_a_feature(repository: Path) -> None:
    tree = add_worktree(repository, "-b", "feature/new", "feature/other")

    warning = check(tree).stdout

    assert "WARNING" in warning
    assert "feature/new" in warning
    assert "created from 'feature/other'" in warning


def test_worktree_check_warns_about_existing_stacked_branch(repository: Path) -> None:
    tree = add_worktree(repository, "feature/other")
    forget_reflog(repository, "feature/other")
    git(repository, "branch", "feature/base", "feature/other")

    assert "feature/base" in check(tree).stdout


def test_worktree_check_accepts_own_remote_branch(repository: Path) -> None:
    git(repository, "update-ref", "refs/remotes/origin/feature/other", "feature/other")
    git(repository, "branch", "-q", "-D", "feature/other")
    git(repository, "remote", "add", "origin", str(repository))
    tree = repository.parent / "tree"
    git(
        repository,
        "worktree",
        "add",
        "-q",
        "--track",
        "-b",
        "feature/other",
        str(tree),
        "origin/feature/other",
    )

    assert check(tree).stdout == ""


def test_worktree_check_warns_about_detached_commit_off_main(repository: Path) -> None:
    tree = repository.parent / "tree"
    git(repository, "worktree", "add", "-q", "--detach", str(tree), "feature/other")

    assert "detached HEAD" in check(tree).stdout


def test_worktree_check_warns_when_main_is_missing(repository: Path) -> None:
    tree = add_worktree(repository, "-b", "feature/new", "main")
    git(repository, "switch", "-q", "feature/other")
    git(repository, "branch", "-q", "-D", "main")
    git(repository, "update-ref", "-d", "refs/remotes/origin/main")

    assert "cannot verify" in check(tree).stdout
