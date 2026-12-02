# AGENTS.md

Constraints are enforced by tooling where a check exists; rules without one still apply. When a
check fails, fix the cause; never route around it.

## Commands

- Lint: `.venv/Scripts/ruff check .` and `.venv/Scripts/ruff format --check .`
- Types: `.venv/Scripts/mypy`
- Tests: `.venv/Scripts/pytest -x -q`
- All three must pass before a task is done.

## Layout

- `src/cognitive_agent/{ingestion,processing,agent}/` application code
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

## Test Map

- A property in `TESTS.md` states a design decision or a product behaviour, clear enough to explain
  and defend in 30 seconds during review. A PR typically adds 1–3.
- Hygiene and privacy rules the whole repository already follows (no network, no content in logs or
  errors, writes only in the feature's own directory, plain error handling) get no new property,
  unless the PR adds a new trust boundary.
- Handle obvious defensive details in code and unit tests. Their tests go under an existing
  property they prove, otherwise under `Other checks`.

## Gardening Rule

When the same mistake is made or corrected twice, do not add prose here. Encode it as a ruff
rule, a mypy setting, a test, or a hook in `.claude/hooks/`, then commit it with the fix.

## Spec-Driven Development

1. Work on a feature branch, never on `main` or `master`.
2. Interview the user about tradeoffs, then write `specs/features/<name>/{plan,requirements,validation}.md`.
3. Commit the spec alone and stop for human approval.
4. Run `/clear` so implementation starts from the spec, not from the conversation.
5. Implement against `validation.md`; every acceptance criterion maps to a test or an artifact.
6. Run `sdd-changelog` before merge.

A cohesive module or roadmap milestone ships as one PR. Propose a split, such as into `a`/`b`/`c`,
only when the PR would be too large to review, and split nothing without the user's explicit
confirmation.

`.claude/hooks/enforce-sdd.py` blocks `src/` edits on `main`/`master` or without constitution and
spec files, via `Edit`/`Write` only (not shell writes). It checks that files exist, not commit or
approval; one complete feature spec unlocks all later features.

## Review

Before opening a PR, run the `security-reviewer` and `pattern-reviewer` agents. Fill every
section of `.github/pull_request_template.md`.

## Git

- Conventional Commits (`feat:`, `fix:`, `chore:`, `docs:`, `test:`, `refactor:`).
- One logical change per commit. PRs reference an issue with `Closes #<n>`.
- Never commit secrets, `.env`, or tokens. Read credentials from environment variables.
- New branches and worktrees start from `main` or `origin/main`. `.claude/hooks/guard-git.py` blocks
  other bases, commits and pushes to `main`, `git reset --hard` and forced `git clean`;
  `check-worktree-base.py` warns at session start. Ask the user to run a blocked command.
