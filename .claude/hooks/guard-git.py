import json
import os
import re
import shlex
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

PROTECTED_BRANCHES = {"main", "master"}
MAIN_BASES = {
    prefix + branch
    for branch in PROTECTED_BRANCHES
    for prefix in ("", "origin/", "refs/heads/", "refs/remotes/origin/")
}
PUNCTUATION = "();<>|&\n"
BASH_HEREDOC = re.compile(
    r"(?<!<)<<(?!<)-?[ \t]*(['\"]?)(\w+)\1([^\n]*)\n.*?^[ \t]*\2[ \t]*$",
    re.DOTALL | re.MULTILINE,
)
POWERSHELL_HERE_STRING = re.compile(r"@(['\"])\r?\n.*?\r?\n\1@", re.DOTALL)
QUOTED_SPANS = {
    False: re.compile(r"""\\.|'[^']*'|"((?:\\.|[^"\\])*)\"""", re.DOTALL),
    True: re.compile(r"""`.|'[^']*'|"((?:`.|[^"`])*)\"""", re.DOTALL),
}
WORD_BREAKS = " \t\r\n;&|()"
POWERSHELL_ASSIGNMENT = re.compile(r"^\$[\w:.]+[-+]?=(.*)$", re.DOTALL)
SUBSTITUTION = r"\$\(((?:[^()]|\([^()]*\))*)\)"
SUBSTITUTIONS = {
    False: re.compile(rf"(?<!\\){SUBSTITUTION}|(?<!\\)`((?:\\.|[^`\\])*)`"),
    True: re.compile(rf"(?<!`){SUBSTITUTION}"),
}
POSIX_SHELLS = {"bash", "dash", "sh", "zsh"}
WRAPPABLE = POSIX_SHELLS | {"cmd", "git", "powershell", "pwsh"}
ASSIGNMENT = re.compile(r"^\w+=")
PREFIXES = {
    "!",
    "{",
    "}",
    "command",
    "do",
    "elif",
    "else",
    "env",
    "exec",
    "if",
    "nohup",
    "sudo",
    "then",
    "time",
    "until",
    "while",
}
DIRECTORY_COMMANDS = {"cd", "chdir", "pushd", "set-location", "sl"}
FLAGS_WITHOUT_COMMIT = {
    "commit": set(),
    "cherry-pick": {"-n", "--abort", "--no-commit", "--quit"},
    "merge": {"--abort", "--ff-only", "--quit"},
    "revert": {"-n", "--abort", "--no-commit", "--quit"},
}
GLOBAL_OPTIONS_WITH_VALUE = {"-C", "-c", "--config-env", "--git-dir", "--namespace", "--work-tree"}
BRANCH_FLAGS_WITHOUT_CREATION = {
    "-a",
    "-d",
    "-D",
    "-l",
    "-m",
    "-M",
    "-c",
    "-C",
    "-r",
    "-u",
    "-v",
    "-vv",
    "--all",
    "--contains",
    "--copy",
    "--delete",
    "--edit-description",
    "--list",
    "--merged",
    "--move",
    "--no-contains",
    "--no-merged",
    "--points-at",
    "--remotes",
    "--set-upstream-to",
    "--show-current",
    "--unset-upstream",
}


class Blocked(Exception):
    pass


Options = tuple[set[str], dict[str, str], list[str]]


def parse_options(arguments: list[str], with_value: set[str]) -> Options:
    flags: set[str] = set()
    values: dict[str, str] = {}
    positionals: list[str] = []
    pending = iter(arguments)
    for argument in pending:
        if argument == "--":
            positionals.extend(pending)
        elif argument.startswith("--"):
            name, separator, value = argument.partition("=")
            flags.add(name)
            if name in with_value:
                values[name] = value if separator else next(pending, "")
        elif argument.startswith("-") and len(argument) > 1:
            for index, letter in enumerate(argument[1:], start=1):
                name = f"-{letter}"
                flags.add(name)
                if name in with_value:
                    values[name] = argument[index + 1 :] or next(pending, "")
                    break
        else:
            positionals.append(argument)
    return flags, values, positionals


def git_output(directory: Path, *arguments: str) -> str | None:
    result = subprocess.run(
        ["git", *arguments], cwd=directory, capture_output=True, text=True, check=False
    )
    return result.stdout.strip() if result.returncode == 0 else None


def current_branch(directory: Path) -> str:
    return git_output(directory, "branch", "--show-current") or ""


def local_branch_exists(directory: Path, name: str) -> bool:
    return git_output(directory, "rev-parse", "--verify", "-q", f"refs/heads/{name}") is not None


def resolve_directory(base: Path, raw: str) -> Path:
    text = os.path.expandvars(os.path.expanduser(raw))
    if os.name == "nt":
        text = re.sub(r"^/([a-zA-Z])(?=/|$)", r"\1:", text)
    target = base / text
    return target if target.is_dir() else base


class Session:
    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.branches = {current_branch(directory)}
        self.earlier: set[str] = set()
        self.expanded_aliases: set[str] = set()

    def move_to(self, branch: str) -> None:
        self.earlier |= self.branches
        self.branches = {branch}

    def change_directory(self, raw: str) -> None:
        self.directory = resolve_directory(self.directory, raw)
        self.move_to(current_branch(self.directory))

    def break_chain(self) -> None:
        self.branches |= self.earlier


def require_main_base(start: str | None, branches: set[str]) -> None:
    if start in (None, "HEAD", "@"):
        allowed = branches <= PROTECTED_BRANCHES
    else:
        allowed = start in MAIN_BASES
    if not allowed:
        raise Blocked(
            "the new branch or worktree does not start from main. Name the base explicitly, "
            "for example: git switch -c <branch> origin/main"
        )


def check_switch(session: Session, directory: Path, command: str, arguments: list[str]) -> None:
    creating = (
        {"-b", "-B", "--orphan"}
        if command == "checkout"
        else {"-c", "-C", "--create", "--force-create", "--orphan"}
    )
    flags, values, positionals = parse_options(arguments, creating | {"--conflict"})
    created = next((values[flag] for flag in creating if flag in values), None)
    start = positionals[0] if positionals else None
    if created is None and flags & {"-t", "--track"} and start:
        created = start.split("/", 1)[-1]
    here = directory == session.directory
    branches = session.branches if here else {current_branch(directory)}
    if created is not None:
        require_main_base(start, branches)
        target: str | None = created
    elif flags & {"-d", "--detach"}:
        target = ""
    else:
        target = switch_target(directory, command, arguments, positionals)
    if here and target is not None:
        session.move_to(target)


def switch_target(
    directory: Path, command: str, arguments: list[str], positionals: list[str]
) -> str | None:
    if arguments[-1:] == ["-"]:
        return git_output(directory, "rev-parse", "--abbrev-ref", "@{-1}")
    if len(positionals) != 1 or "--" in arguments:
        return None
    name = positionals[0]
    if command == "switch" or name in PROTECTED_BRANCHES or local_branch_exists(directory, name):
        return name
    remote = git_output(directory, "rev-parse", "--verify", "-q", f"refs/remotes/origin/{name}")
    return name if remote is not None else None


def check_branch(arguments: list[str], branches: set[str]) -> None:
    flags, _, positionals = parse_options(arguments, set())
    if positionals and not flags & BRANCH_FLAGS_WITHOUT_CREATION:
        require_main_base(positionals[1] if len(positionals) > 1 else None, branches)


def check_worktree(directory: Path, arguments: list[str], branches: set[str]) -> None:
    if arguments[:1] != ["add"]:
        return
    flags, values, positionals = parse_options(arguments[1:], {"-b", "-B", "--reason"})
    start = positionals[1] if len(positionals) > 1 else None
    new_branch = flags & {"-b", "-B", "-d", "--detach"}
    if start is None and positionals and not new_branch:
        name = Path(positionals[0]).name
        if local_branch_exists(directory, name):
            start = name
    require_main_base(start, branches)


def check_commit(command: str, arguments: list[str], branches: set[str]) -> None:
    flags, _, _ = parse_options(arguments, {"-m"})
    protected = sorted(branches & PROTECTED_BRANCHES)
    if protected and not flags & FLAGS_WITHOUT_COMMIT[command]:
        raise Blocked(
            f"commit on {protected[0]} is not allowed. Create a feature branch first and "
            "chain it with &&: git switch -c <branch> && git commit"
        )


def destination(refspec: str) -> str:
    target = refspec.lstrip("+").rsplit(":", 1)[-1]
    return target.removeprefix("refs/heads/").removeprefix("heads/")


def check_push(arguments: list[str], branches: set[str]) -> None:
    flags, values, positionals = parse_options(
        arguments, {"-o", "--exec", "--push-option", "--receive-pack", "--repo"}
    )
    refspecs = positionals if "--repo" in values else positionals[1:]
    targets: set[str] = set() if refspecs else set(branches)
    for refspec in refspecs:
        name = destination(refspec)
        if name in ("HEAD", "@"):
            targets |= branches
        elif refspec.lstrip("+") == ":" or ("*" in name and not name.startswith("refs/tags/")):
            targets |= PROTECTED_BRANCHES
        else:
            targets.add(name)
    if flags & {"--all", "--branches", "--mirror"}:
        targets |= PROTECTED_BRANCHES
    protected = sorted(targets & PROTECTED_BRANCHES)
    if not protected:
        return
    forced = flags & {"-f", "--force", "--force-with-lease"} or any(
        refspec.startswith("+") for refspec in refspecs
    )
    kind = "force push" if forced else "push"
    raise Blocked(f"{kind} to {protected[0]} is not allowed. Push a feature branch and open a PR.")


def check_reset(arguments: list[str]) -> None:
    options = arguments[: arguments.index("--")] if "--" in arguments else arguments
    if any(len(option) >= 4 and "--hard".startswith(option) for option in options):
        raise Blocked(
            "git reset --hard discards uncommitted work. Use git stash or git reset --keep, "
            "or ask the user to run it."
        )


def check_clean(arguments: list[str]) -> None:
    flags, _, _ = parse_options(arguments, {"-e", "--exclude"})
    if flags & {"-f", "--force"} and not flags & {"-n", "--dry-run"}:
        raise Blocked(
            "a forced git clean deletes untracked files for good. List them with "
            "git clean -n, or ask the user to run it."
        )


def check_git(session: Session, arguments: list[str]) -> None:
    directory = session.directory
    while arguments and arguments[0].startswith("-"):
        option, arguments = arguments[0], arguments[1:]
        if option in GLOBAL_OPTIONS_WITH_VALUE and arguments:
            value, arguments = arguments[0], arguments[1:]
            if option == "-c" and value.lower().startswith("alias."):
                raise Blocked("an inline git alias hides the command. Run the git command itself.")
            if option == "-C":
                directory = resolve_directory(directory, value)
    if not arguments:
        return
    command, rest = arguments[0], arguments[1:]
    branches = session.branches if directory == session.directory else {current_branch(directory)}
    if command in ("checkout", "switch"):
        check_switch(session, directory, command, rest)
    elif command == "branch":
        check_branch(rest, branches)
    elif command == "worktree":
        check_worktree(directory, rest, branches)
    elif command in FLAGS_WITHOUT_COMMIT:
        check_commit(command, rest, branches)
    elif command == "push":
        check_push(rest, branches)
    elif command == "reset":
        check_reset(rest)
    elif command == "clean":
        check_clean(rest)
    else:
        check_alias(session, directory, command, rest)


def check_alias(session: Session, directory: Path, name: str, arguments: list[str]) -> None:
    if name in session.expanded_aliases:
        return
    alias = git_output(directory, "config", "--get", f"alias.{name}")
    if not alias:
        return
    session.expanded_aliases.add(name)
    if alias.startswith("!"):
        check_script(session, " ".join([alias[1:], *arguments]), powershell=False)
    else:
        check_git(session, ["-C", str(directory), *shlex.split(alias), *arguments])
    session.expanded_aliases.discard(name)


def comment_end(command: str, start: int, powershell: bool, word_breaks: str) -> int | None:
    if powershell and command.startswith("<#", start):
        end = command.find("#>", start + 2)
        return len(command) if end < 0 else end + 2
    if command[start] != "#" or (start and command[start - 1] not in word_breaks):
        return None
    end = command.find("\n", start)
    return len(command) if end < 0 else end


def strip_comments(command: str, powershell: bool) -> str:
    escape = "`" if powershell else "\\"
    word_breaks = WORD_BREAKS + ("{}" if powershell else "")
    contexts = [""]
    kept: list[str] = []
    index = 0
    while index < len(command):
        context, character = contexts[-1], command[index]
        step = 1
        if context == "'":
            if character == "'":
                contexts.pop()
        elif character == escape:
            step = 2
        elif command.startswith("$(", index):
            contexts.append("(")
            step = 2
        elif context == '"':
            if character == '"':
                contexts.pop()
        elif (end := comment_end(command, index, powershell, word_breaks)) is not None:
            index = end
            continue
        elif character in "'\"(":
            contexts.append(character)
        elif character == ")" and context == "(":
            contexts.pop()
        kept.append(command[index : index + step])
        index += step
    return "".join(kept)


def strip_unexecuted_text(command: str, powershell: bool) -> str:
    if powershell:
        command = POWERSHELL_HERE_STRING.sub("''", command)
    else:
        command = BASH_HEREDOC.sub(r"\3", command)
    command = strip_comments(command, powershell)
    return re.sub(r"`\r?\n" if powershell else r"\\\r?\n", " ", command)


def quoted_substitutions(command: str, powershell: bool) -> Iterator[str]:
    for span in QUOTED_SPANS[powershell].finditer(command):
        for match in SUBSTITUTIONS[powershell].finditer(span.group(1) or ""):
            yield next(group for group in match.groups() if group is not None)


def tokenize(command: str, powershell: bool) -> list[str]:
    lexer = shlex.shlex(command, posix=True, punctuation_chars=PUNCTUATION)
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    lexer.commenters = ""
    if powershell:
        lexer.escape = ""
    return list(lexer)


def split_commands(tokens: list[str]) -> Iterator[tuple[bool, list[str]]]:
    words: list[str] = []
    chained = True
    redirect_target = False
    for token in tokens:
        if token and set(token) <= set(PUNCTUATION):
            if "<" in token or ">" in token:
                if words and words[-1].isdigit():
                    words.pop()
                redirect_target = True
                continue
            operator = token.strip("\n")
            if words:
                yield chained, words
                words = []
                chained = operator == "&&"
            elif operator:
                chained = operator == "&&"
        elif redirect_target:
            redirect_target = False
        else:
            words.append(token)
    if words:
        yield chained, words


def program_name(word: str) -> str:
    return re.split(r"[\\/]", word)[-1].lower().removesuffix(".exe")


def nested_script(program: str, arguments: list[str], powershell: bool) -> tuple[str, bool] | None:
    if program == "eval":
        return " ".join(arguments), powershell
    if program in ("iex", "invoke-expression"):
        return " ".join(word for word in arguments if not word.startswith("-")), True
    for index, argument in enumerate(arguments):
        if program in POSIX_SHELLS and re.fullmatch(r"-[a-z]*c", argument):
            return " ".join(arguments[index + 1 : index + 2]), False
        if program in ("powershell", "pwsh") and argument.lower() in ("-c", "-command"):
            return " ".join(arguments[index + 1 :]), True
        if program == "cmd" and argument.lower() in ("/c", "//c"):
            return " ".join(arguments[index + 1 :]), True
    return None


def drop_powershell_assignments(words: list[str]) -> list[str]:
    if not words:
        return words
    if words[1:2] in (["="], ["+="], ["-="]) and words[0].startswith("$"):
        return drop_powershell_assignments(words[2:])
    joined = POWERSHELL_ASSIGNMENT.match(words[0])
    if not joined:
        return words
    rest = [joined[1], *words[1:]] if joined[1] else words[1:]
    return drop_powershell_assignments(rest)


def check_wrapped(session: Session, arguments: list[str], powershell: bool) -> None:
    starts = [index for index, word in enumerate(arguments) if program_name(word) in WRAPPABLE]
    for position, start in enumerate(starts[:2]):
        scope = session if position == 0 else Session(session.directory)
        check_words(scope, arguments[start:], powershell)


def check_words(session: Session, words: list[str], powershell: bool) -> None:
    if powershell:
        words = drop_powershell_assignments(words)
    while words and (words[0] in PREFIXES or ASSIGNMENT.match(words[0])):
        words = words[1:]
    if not words:
        return
    program = program_name(words[0])
    if program in ("timeout", "xargs"):
        check_wrapped(session, words[1:], powershell)
    elif program == "git":
        check_git(session, words[1:])
    elif program in DIRECTORY_COMMANDS and len(words) > 1:
        session.change_directory(words[-1])
    else:
        nested = nested_script(program, words[1:], powershell)
        if nested:
            check_script(session, *nested)


def check_script(session: Session, command: str, powershell: bool) -> None:
    command = strip_unexecuted_text(command, powershell)
    try:
        tokens = tokenize(command, powershell)
    except ValueError as error:
        if re.search(r"\bgit\b", command):
            raise Blocked(
                f"cannot read this git command ({error}). Run git on its own, with balanced quotes."
            ) from error
        return
    for inner in quoted_substitutions(command, powershell):
        check_script(Session(session.directory), inner, powershell)
    for chained, words in split_commands(tokens):
        if not chained:
            session.break_chain()
        check_words(session, words, powershell)


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    if not isinstance(payload, dict):
        return 0
    command = (payload.get("tool_input") or {}).get("command")
    if not command:
        return 0
    directory = Path(payload.get("cwd") or Path.cwd())
    try:
        check_script(Session(directory), command, payload.get("tool_name") == "PowerShell")
    except Blocked as blocked:
        print(f"Git guardrail: {blocked}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
