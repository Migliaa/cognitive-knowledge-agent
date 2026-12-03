# AGENTS.md

Constraints are enforced by tooling where a check exists; rules without one still apply. When a
check fails, fix the cause; never route around it.

## Commands

- Lint: `.venv/Scripts/ruff check .` and `.venv/Scripts/ruff format --check .`
- Types: `.venv/Scripts/mypy`
- Tests: `.venv/Scripts/pytest -x -q`
- All three must pass before a task is done.

## Layout

- `src/cognitive_agent/{ingestion,processing,server,agent}/` application code
- `tests/` pytest suite
- `TESTS.md` map from properties to tests, kept in step by `scripts/check_tests_map.py`, which the
  test suite runs
- `evals/` evaluation suite, created in M4; the PR that creates it adds it to the mypy config
- `specs/` constitution (`mission.md`, `tech-stack.md`, `roadmap.md`) and `specs/features/<name>/`
- `docs/adr/` architecture decision records
- `.claude/` hooks, skills, review agents

## Forbidden workarounds

- No `# noqa`, `# type: ignore`, `# pyright: ignore`, `# fmt: off`.
- No `sleep()` / `time.sleep()` / `asyncio.sleep()` to hide races or wait for state; wait on a
  condition or fix the ordering. The one exception is `_pause`, the pause between attempts in
  `src/cognitive_agent/processing/embedding.py`; `Event().wait()` counts as `sleep()` everywhere.
- No bare `except:` or `except Exception:` that swallows errors.
- No comments tagged `hack`, `workaround`, `temporary`.
- No weakening of lint, type, or test config to make a failure disappear.
- No deleting or skipping a failing test to get green.

## Comments

Target near-zero comments (hook limit: 5% of lines). Express intent with names, types, and small
functions. A comment is allowed only for a non-obvious *why* that code cannot carry.

## Gardening Rule

When the same mistake is made or corrected twice, do not add prose here. Encode it as a ruff
rule, a mypy setting, a test, or a hook in `.claude/hooks/`, then commit it with the fix. Only
when no check can judge it, add one line to the section it belongs to.

## Spec-Driven Development

1. Work on a feature branch, never on `main` or `master`.
2. Interview the user about tradeoffs, then write `specs/features/<name>/{plan,requirements,validation}.md`.
3. Commit the spec alone and stop for human approval.
4. Run `/clear` so implementation starts from the spec, not from the conversation.
5. Implement against `validation.md`; every acceptance criterion maps to a test or an artifact.
6. Run `sdd-changelog` before merge.

`.claude/hooks/enforce-sdd.py` blocks `src/` edits on `main`/`master` or without constitution and
spec files, via `Edit`/`Write` only (not shell writes). It checks that files exist, not commit or
approval; one complete feature spec unlocks all later features.

## Pull requests

- **Defendable.** The human author must be able to explain and defend every property, requirement
  and key choice in 30 seconds of review, without implementation trivia.
- **Scope.** A PR is one complete, coherent unit of value. Never split a feature or milestone into
  several PRs (such as `M3a`, `M3b`) before proposing the split and getting explicit approval.
- **Properties and requirements.** Aim for 1–3 per PR, each stating observable product behavior or
  a real architectural choice. Add none for what is obvious or already guaranteed repository-wide
  (this file, the data boundaries in `specs/mission.md`, existing properties in `TESTS.md`),
  unless the PR introduces a new system boundary.
- **Description.** Fill `.github/pull_request_template.md` for an engineering reviewer, not as a
  commit-by-commit log. Key choices are domain decisions, boundaries, patterns and tradeoffs, with
  why not the alternative; typing stubs, helpers, internal refactors and lint fixes stay in
  `plan.md` or the diff. Use the spec's domain and architecture terms. The description is public
  and read by technical reviewers, so it never explains a library or tool in parentheses;
  explanations meant for the user go in the chat. Reference the issue with `Closes #<n>`.
- **Before opening.** Run the `security-reviewer` and `pattern-reviewer` agents.

## Git

- Conventional Commits (`feat:`, `fix:`, `chore:`, `docs:`, `test:`, `refactor:`).
- One logical change per commit.
- Never commit secrets, `.env`, or tokens. Read credentials from environment variables.
- New branches and worktrees start from `main` or `origin/main`. `.claude/hooks/guard-git.py` blocks
  other bases, commits and pushes to `main`, `git reset --hard` and forced `git clean`;
  `check-worktree-base.py` warns at session start. Ask the user to run a blocked command.
