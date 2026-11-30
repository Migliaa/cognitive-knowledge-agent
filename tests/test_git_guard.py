import subprocess
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from git_sandbox import commit, git, isolate_git, new_repository, run_hook


@dataclass(frozen=True)
class Checkouts:
    main: Path
    feature: Path


@pytest.fixture(scope="module")
def checkouts(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Checkouts]:
    with pytest.MonkeyPatch.context() as patch:
        isolate_git(patch)
        root = tmp_path_factory.mktemp("guard")
        main = new_repository(root / "repo")
        git(main, "branch", "feature/other")
        feature = root / "feature-tree"
        git(main, "worktree", "add", "-q", "-b", "feature/current", str(feature), "main")
        commit(feature, "feature work")
        yield Checkouts(main=main, feature=feature)


def guard(command: str, cwd: Path, tool: str = "Bash") -> subprocess.CompletedProcess[str]:
    payload = {"tool_name": tool, "tool_input": {"command": command}, "cwd": str(cwd)}
    return run_hook("guard-git.py", payload)


def assert_allowed(result: subprocess.CompletedProcess[str]) -> None:
    assert result.returncode == 0, result.stderr


def assert_blocked(result: subprocess.CompletedProcess[str], reason: str) -> None:
    assert result.returncode == 2, result.stderr
    assert "Git guardrail" in result.stderr
    assert reason in result.stderr


@pytest.mark.parametrize(
    "command",
    [
        "git checkout -b feature/new",
        "git switch -c feature/new",
        "git switch --create=feature/new HEAD",
        "git worktree add ../new-tree",
        "git worktree add -b feature/new ../new-tree",
        "git branch feature/new",
        "git checkout main && git pull && git checkout -b feature/new main",
    ],
)
def test_guard_allows_creation_from_main(checkouts: Checkouts, command: str) -> None:
    assert_allowed(guard(command, checkouts.main))


@pytest.mark.parametrize(
    "command",
    [
        "git checkout -b feature/new main",
        "git switch -c feature/new origin/main",
        "git switch --create feature/new refs/remotes/origin/main",
        "git checkout --no-track -b feature/new origin/main",
        "git worktree add -b feature/new ../new-tree origin/main",
        "git worktree add ../new-tree main",
        "git branch feature/new main",
        "git switch main && git pull && git switch -c feature/new",
        "git checkout main &&\n git checkout -b feature/new",
    ],
)
def test_guard_allows_main_as_explicit_base(checkouts: Checkouts, command: str) -> None:
    assert_allowed(guard(command, checkouts.feature))


@pytest.mark.parametrize(
    "command",
    [
        "git checkout -b feature/new",
        "git checkout -qbfeature/new",
        "git checkout -B feature/new HEAD",
        "git switch -c feature/new",
        "git switch -C feature/new",
        "git switch --orphan feature/new",
        "git checkout --track origin/feature/x",
        "git worktree add ../new-tree",
        "git worktree add -b feature/new ../new-tree",
        "git worktree add --detach ../new-tree",
        "git branch feature/new",
        "git checkout main; git checkout -b feature/new",
        "git checkout main || git checkout -b feature/new",
        "git checkout README.md && git switch -c feature/new",
    ],
)
def test_guard_blocks_creation_from_feature_branch(checkouts: Checkouts, command: str) -> None:
    assert_blocked(guard(command, checkouts.feature), "does not start from main")


@pytest.mark.parametrize(
    "command",
    [
        "git checkout -b feature/new feature/other",
        "git switch -c feature/new origin/feature/x",
        "git branch feature/new feature/other",
        "git worktree add -b feature/new ../new-tree feature/other",
        "git worktree add ../new-tree feature/other",
        "git worktree add ../other",
        "git switch feature/other && git switch -c feature/new",
    ],
)
def test_guard_blocks_another_base_while_on_main(checkouts: Checkouts, command: str) -> None:
    git(checkouts.main, "branch", "--force", "other", "main")

    assert_blocked(guard(command, checkouts.main), "does not start from main")


@pytest.mark.parametrize(
    "command",
    [
        "git commit -m 'feat: x'",
        "git commit --amend --no-edit",
        "git add . && git commit -m x",
        "git -c user.name=x commit -m x",
        "GIT_EDITOR=true git commit",
        "/usr/bin/git commit -m x",
        "git checkout -b feature/new; git commit -m x",
        "git checkout README.md && git commit -m x",
        "if true; then git commit -m x; fi",
        "echo $(git commit -m x)",
    ],
)
def test_guard_blocks_commit_on_main(checkouts: Checkouts, command: str) -> None:
    assert_blocked(guard(command, checkouts.main), "commit on main")


def test_guard_blocks_commit_on_master(checkouts: Checkouts, tmp_path: Path) -> None:
    repository = new_repository(tmp_path / "old")
    git(repository, "switch", "-q", "-c", "master")

    assert_blocked(guard("git commit -m x", repository), "commit on master")


@pytest.mark.parametrize(
    "command",
    [
        "git push",
        "git push origin",
        "git push -u origin HEAD",
        "git push origin main",
        "git push origin 2>&1",
        "git push --all origin",
    ],
)
def test_guard_blocks_push_from_main(checkouts: Checkouts, command: str) -> None:
    assert_blocked(guard(command, checkouts.main), "push to main")


@pytest.mark.parametrize(
    "command",
    [
        "git push origin main",
        "git push origin HEAD:main",
        "git push origin feature/current:refs/heads/main",
        "git push origin :master",
        "git push origin --delete main",
        "git push --repo=origin main",
        "git push --mirror",
        "git push origin 'refs/heads/*:refs/heads/*'",
        "git push origin :",
        "git switch main && git push",
        "git switch main && timeout 5 git log git switch -c feature/x main && git push",
    ],
)
def test_guard_blocks_push_naming_main(checkouts: Checkouts, command: str) -> None:
    assert_blocked(guard(command, checkouts.feature), "push to ma")


@pytest.mark.parametrize(
    "command",
    [
        "git push --force origin main",
        "git push -f origin main",
        "git push -uf origin HEAD:main",
        "git push --force-with-lease origin main",
        "git push origin +main",
    ],
)
def test_guard_blocks_force_push_to_main(checkouts: Checkouts, command: str) -> None:
    assert_blocked(guard(command, checkouts.feature), "force push to main")


@pytest.mark.parametrize(
    "command",
    [
        "git reset --hard",
        "git reset --hard HEAD~1",
        "git reset -q --har origin/main",
        "git status && git reset --hard",
        "git status\ngit reset --hard",
        "git -C . reset --hard",
        "cat <<'EOF' && git reset --hard\ntext\nEOF",
        "git log \\\n && git reset \\\n --hard",
    ],
)
def test_guard_blocks_hard_reset(checkouts: Checkouts, command: str) -> None:
    assert_blocked(guard(command, checkouts.feature), "reset --hard")


@pytest.mark.parametrize(
    "command",
    ["git clean -fd", "git clean -f -d", "git clean -xdf", "git clean --force", "git clean -f"],
)
def test_guard_blocks_forced_clean(checkouts: Checkouts, command: str) -> None:
    assert_blocked(guard(command, checkouts.feature), "git clean")


@pytest.mark.parametrize(
    "command",
    [
        "git commit -m 'fix: do not git reset --hard'",
        'git commit -m "$(cat <<\'EOF\'\nfix: x\n\ngit reset --hard isn\'t "safe"\nEOF\n)"',
        "git push",
        "git push -u origin feature/current",
        "git push --force-with-lease origin feature/current",
        "git push origin main:feature/copy",
        "git reset --soft HEAD~1",
        "git reset HEAD file.txt",
        "git clean -n -fd",
        "git clean --dry-run --force",
        "git status && git log --oneline main..HEAD",
        "git checkout main",
        "git checkout -- file.txt",
        "git branch",
        "git branch -d feature/other",
        "git branch --list 'feature/*'",
        "git branch --contains HEAD",
        "git worktree list",
        "gh pr create --body \"$(cat <<'EOF'\n; git reset --hard\nEOF\n)\"",
        "echo git reset --hard",
        "ls # it is fine",
        "cat > notes.md <<'EOF'\ngit reset --hard\nEOF",
        "echo 'never run $(git reset --hard)'",
        "git commit -m 'docs: explain `git reset --hard`'",
        'git commit -m "docs: explain \\`git reset --hard\\`"',
        'echo "$(git rev-parse HEAD)"',
        'bash -c "echo hello"',
        "bash script.sh",
        "git unknown-command",
        "",
    ],
)
def test_guard_allows_safe_commands(checkouts: Checkouts, command: str) -> None:
    assert_allowed(guard(command, checkouts.feature))


@pytest.mark.parametrize(
    "template",
    [
        'cd "{main}" && git commit -m x',
        'git -C "{main}" commit -m x',
    ],
)
def test_guard_follows_directory_changes(checkouts: Checkouts, template: str) -> None:
    command = template.format(main=checkouts.main.as_posix())

    assert_blocked(guard(command, checkouts.feature), "commit on main")


def test_guard_reads_the_branch_of_the_target_directory(checkouts: Checkouts) -> None:
    command = f'cd "{checkouts.feature.as_posix()}" && git commit -m x'

    assert_allowed(guard(command, checkouts.main))


def test_guard_keeps_the_old_branch_after_an_unchained_cd(checkouts: Checkouts) -> None:
    command = f'cd "{checkouts.feature.as_posix()}"; git commit -m x'

    assert_blocked(guard(command, checkouts.main), "commit on main")


@pytest.mark.parametrize(
    ("command", "reason"),
    [
        ('git -C "{main}" commit -m x', "commit on main"),
        ("git status; git reset --hard", "reset --hard"),
        ("& git clean -fd", "git clean"),
        ("git log `\n; git reset `\n --hard", "reset --hard"),
    ],
)
def test_guard_checks_powershell_commands(checkouts: Checkouts, command: str, reason: str) -> None:
    filled = command.replace("{main}", str(checkouts.main))

    assert_blocked(guard(filled, checkouts.feature, tool="PowerShell"), reason)


def test_guard_ignores_powershell_here_strings(checkouts: Checkouts) -> None:
    command = "git commit -m @'\nit's about\ngit reset --hard\n'@"

    assert_allowed(guard(command, checkouts.feature, tool="PowerShell"))


@pytest.mark.parametrize(
    "command",
    [
        'bash -c "git reset --hard"',
        "sh -lc 'cd . && git reset --hard'",
        'eval "git reset --hard"',
        "echo HEAD | xargs git reset --hard",
        'echo "$(git reset --hard)"',
        'echo "done: `git reset --hard`"',
        'pwsh -NoProfile -Command "git reset --hard"',
        "cmd //c git reset --hard",
    ],
)
def test_guard_looks_inside_nested_shells(checkouts: Checkouts, command: str) -> None:
    assert_blocked(guard(command, checkouts.feature), "reset --hard")


@pytest.mark.parametrize(
    "command",
    [
        'Invoke-Expression "git reset --hard"',
        "iex 'git reset --hard'",
        'Write-Host "$(git reset --hard)"',
    ],
)
def test_guard_looks_inside_powershell_expressions(checkouts: Checkouts, command: str) -> None:
    assert_blocked(guard(command, checkouts.feature, tool="PowerShell"), "reset --hard")


def test_guard_keeps_the_simulated_branch_in_a_nested_shell(checkouts: Checkouts) -> None:
    command = 'git switch main && bash -c "git commit -m x"'

    assert_blocked(guard(command, checkouts.feature), "commit on main")


@pytest.mark.parametrize(
    ("aliases", "command"),
    [
        ({"wipe": "reset --hard"}, "git wipe"),
        ({"wipe": "reset"}, "git wipe --hard"),
        ({"wipe": "!git reset --hard"}, "git wipe"),
        ({"wipe": "nuke", "nuke": "reset --hard"}, "git wipe"),
    ],
)
def test_guard_expands_configured_aliases(
    checkouts: Checkouts, tmp_path: Path, aliases: dict[str, str], command: str
) -> None:
    repository = new_repository(tmp_path / "aliased")
    for name, value in aliases.items():
        git(repository, "config", f"alias.{name}", value)

    assert_blocked(guard(command, repository), "reset --hard")


@pytest.mark.parametrize("value", ["loop", "!git loop"])
def test_guard_stops_on_a_recursive_alias(checkouts: Checkouts, tmp_path: Path, value: str) -> None:
    repository = new_repository(tmp_path / "looping")
    git(repository, "config", "alias.loop", value)

    assert_allowed(guard("git loop", repository))


def test_guard_blocks_inline_aliases(checkouts: Checkouts) -> None:
    command = "git -c alias.wipe='reset --hard' wipe"

    assert_blocked(guard(command, checkouts.feature), "inline git alias")


@pytest.mark.parametrize("tool", ["Bash", "PowerShell"])
@pytest.mark.parametrize(
    ("command", "reason"),
    [
        ("# don't lose changes\ngit reset --hard\n# that's all", "reset --hard"),
        ("git status # what's here\ngit push origin main # we're done", "push to main"),
        ("# note \\\ngit reset --hard", "reset --hard"),
        ("echo a#b; git reset --hard", "reset --hard"),
        ("git commit -m 'close # this'; git reset --hard", "reset --hard"),
        ('git commit -m "$(echo "fix #12")" && git push origin main', "push to main"),
        ('echo "$(printf "a # b")"; git reset --hard', "reset --hard"),
        ('echo "$(date) # text"; git reset --hard', "reset --hard"),
        ("echo 'a' # don't\ngit reset --hard\n# that's all", "reset --hard"),
    ],
)
def test_guard_is_not_blinded_by_comments(
    checkouts: Checkouts, tool: str, command: str, reason: str
) -> None:
    assert_blocked(guard(command, checkouts.feature, tool=tool), reason)


@pytest.mark.parametrize(
    "command",
    [
        "git status  # check the worktree's state",
        "git push -u origin feature/current  # then open a PR into main",
        "ls  # never; git reset --hard",
        "(git status) #git clean -fd",
        "echo $(date) # don't",
    ],
)
def test_guard_ignores_comments(checkouts: Checkouts, command: str) -> None:
    assert_allowed(guard(command, checkouts.feature))


@pytest.mark.parametrize(("tool", "escape"), [("Bash", "\\"), ("PowerShell", "`")])
def test_guard_sees_comments_after_an_escaped_quote(
    checkouts: Checkouts, tool: str, escape: str
) -> None:
    command = f"echo {escape}\" # don't\ngit reset --hard\n# that's all {escape}\""

    result = guard(command, checkouts.feature, tool=tool)

    assert result.returncode == 2, result.stderr


def test_guard_reads_powershell_block_comments(checkouts: Checkouts) -> None:
    hidden = "<# don't #>\ngit reset --hard\n<# won't #>"
    commented = "git status <# it's off: git reset --hard #>"

    assert_blocked(guard(hidden, checkouts.feature, tool="PowerShell"), "reset --hard")
    assert_allowed(guard(commented, checkouts.feature, tool="PowerShell"))


@pytest.mark.parametrize(
    "command",
    [
        "git merge feature/current",
        "git merge --no-ff -m 'merge' feature/current",
        "git merge -n feature/current",
        "git revert --no-edit HEAD",
        "git cherry-pick feature/current",
    ],
)
def test_guard_blocks_other_commits_on_main(checkouts: Checkouts, command: str) -> None:
    assert_blocked(guard(command, checkouts.main), "commit on main")


@pytest.mark.parametrize(
    "command",
    [
        "git pull",
        "git merge --ff-only origin/main",
        "git merge --abort",
        "git revert --abort",
        "git revert --no-commit HEAD",
        "git cherry-pick --quit",
        "git cherry-pick -n feature/current",
    ],
)
def test_guard_allows_updates_of_main_without_commit(checkouts: Checkouts, command: str) -> None:
    assert_allowed(guard(command, checkouts.main))


@pytest.mark.parametrize("command", ["git merge main", "git cherry-pick HEAD~1"])
def test_guard_allows_other_commits_on_a_feature(checkouts: Checkouts, command: str) -> None:
    assert_allowed(guard(command, checkouts.feature))


@pytest.mark.parametrize(
    "command",
    [
        "timeout 60 git reset --hard",
        "timeout -s KILL -k 5 20 git reset --hard",
        "timeout --preserve-status 20 git reset --hard",
        "timeout -vk 5 10 git reset --hard",
        "timeout 30 bash -c 'git reset --hard'",
        "echo HEAD | xargs -I git git reset --hard",
    ],
)
def test_guard_looks_past_timeout(checkouts: Checkouts, command: str) -> None:
    assert_blocked(guard(command, checkouts.feature), "reset --hard")


@pytest.mark.parametrize(
    "command",
    [
        "$out = git reset --hard 2>&1",
        "$out=git reset --hard",
        "$script:log += git reset --hard",
        "$a = $b = git reset --hard",
        "$a=$b=git reset --hard",
    ],
)
def test_guard_checks_assigned_powershell_output(checkouts: Checkouts, command: str) -> None:
    assert_blocked(guard(command, checkouts.feature, tool="PowerShell"), "reset --hard")


def test_guard_blocks_unreadable_git_commands(checkouts: Checkouts) -> None:
    assert_blocked(guard("git commit -m 'unclosed", checkouts.feature), "cannot read")


def test_guard_allows_unreadable_commands_without_git(checkouts: Checkouts) -> None:
    assert_allowed(guard("echo 'unclosed", checkouts.feature))


@pytest.mark.parametrize("payload", [{}, {"tool_input": {}}, [], "text"])
def test_guard_allows_payload_without_command(payload: object) -> None:
    assert_allowed(run_hook("guard-git.py", payload))
