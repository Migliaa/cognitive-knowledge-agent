import json
import subprocess
import sys
from pathlib import Path

PROTECTED_BRANCHES = ("main", "master")
CREATED_FROM = "branch: Created from "


def git_output(directory: Path, *arguments: str) -> str | None:
    result = subprocess.run(
        ["git", *arguments], cwd=directory, capture_output=True, text=True, check=False
    )
    return result.stdout.strip() if result.returncode == 0 else None


def is_linked_worktree(directory: Path) -> bool:
    output = git_output(
        directory, "rev-parse", "--path-format=absolute", "--git-dir", "--git-common-dir"
    )
    if output is None:
        return False
    git_directory, common_directory = output.splitlines()
    return Path(git_directory).resolve() != Path(common_directory).resolve()


def main_refs(directory: Path) -> list[str]:
    candidates = [
        f"{prefix}/{branch}"
        for branch in PROTECTED_BRANCHES
        for prefix in ("refs/heads", "refs/remotes/origin")
    ]
    return [ref for ref in candidates if git_output(directory, "rev-parse", "--verify", "-q", ref)]


def is_on_main(directory: Path, commit: str, bases: list[str]) -> bool:
    return any(
        git_output(directory, "merge-base", "--is-ancestor", commit, base) is not None
        for base in bases
    )


def creation_entry(directory: Path, branch: str) -> tuple[str, str] | None:
    log = git_output(directory, "reflog", "show", "--format=%H%x09%gs", f"refs/heads/{branch}")
    if not log:
        return None
    commit, _, subject = log.splitlines()[-1].partition("\t")
    if not subject.startswith(CREATED_FROM):
        return None
    return commit, subject.removeprefix(CREATED_FROM)


def branches_sharing_work(directory: Path, branch: str, bases: list[str]) -> list[str]:
    own = git_output(directory, "rev-list", "--topo-order", "--reverse", "HEAD", "--not", *bases)
    if not own:
        return []
    containing = git_output(
        directory,
        "for-each-ref",
        f"--contains={own.splitlines()[0]}",
        "--format=%(refname)",
        "refs/heads",
        "refs/remotes/origin",
    )
    ignored = {f"refs/heads/{branch}", f"refs/remotes/origin/{branch}", "refs/remotes/origin/HEAD"}
    return [
        ref.removeprefix("refs/heads/").removeprefix("refs/remotes/")
        for ref in (containing or "").splitlines()
        if ref not in ignored
    ]


def base_problem(directory: Path) -> str | None:
    branch = git_output(directory, "branch", "--show-current")
    bases = main_refs(directory)
    if not bases:
        return "cannot verify the base: there is no main or master branch."
    if not branch:
        if is_on_main(directory, "HEAD", bases):
            return None
        return "detached HEAD at a commit that is not on main."
    if branch in PROTECTED_BRANCHES:
        return None
    entry = creation_entry(directory, branch)
    if entry:
        commit, source = entry
        if is_on_main(directory, commit, bases):
            return None
        if source.removeprefix("refs/remotes/") != f"origin/{branch}":
            return (
                f"branch '{branch}' was created from '{source}', "
                f"at commit {commit[:7]}, which is not on main."
            )
    others = branches_sharing_work(directory, branch, bases)
    if others:
        return f"branch '{branch}' shares commits that are not on main with: {', '.join(others)}."
    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        payload = {}
    directory = Path(payload.get("cwd") or Path.cwd())
    if not is_linked_worktree(directory):
        return 0
    problem = base_problem(directory)
    if problem:
        print(
            f"WARNING (worktree base check): {problem}\n"
            "Tell the user before changing anything. New work starts from main: "
            "git worktree add -b <branch> <path> origin/main"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
