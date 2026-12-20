# Stack and tooling guide for contributors

## Python

Python is the implementation language. The project targets Python 3.12+ for a consistent runtime.

## aiogram

aiogram is an asynchronous Telegram framework for updates, handlers, routers, keyboards, and conversation flow. It handles Telegram interaction, not delivery pricing or business rules.

## uv rather than using pip directly

uv is a fast Python project/environment tool. We use it to create/manage virtual environments, resolve and install packages, maintain a lock file, and run commands.

pip is Python's package installer, commonly used to install packages from a requirements file. It is useful, but by itself it does not provide the same integrated project workflow.

We chose uv because it brings environment management, dependency resolution, locking, and command execution into one workflow; it is fast; and its lock file helps developers and CI install consistent dependency versions. Use uv sync and uv run. Avoid installing project packages globally.

## pyproject.toml rather than requirements.txt as primary configuration

pyproject.toml is the standardized Python project configuration file. It stores project metadata, Python version, runtime dependencies, development dependency groups, build settings, and tool configuration in one place.

requirements.txt is commonly a plain package list for pip. It can be useful, but it does not define all project metadata/build/tool configuration. This project uses pyproject.toml as the source of dependency declarations and settings.

uv.lock is generated from pyproject.toml and pins the resolved dependency graph. Commit it for this application so developers and CI install the same versions. Do not hand-edit it; update with uv.

## Other tools

- pydantic-settings: loads and validates environment variables and local .env values into typed settings.
- Ruff: linting and import/style checks.
- Mypy: static type checking in CI (pinned through uvx; no runtime dependency).

## Quick start

1. Install Python 3.12+ and uv.
2. Clone the repository and check out your assigned branch.
3. Run uv sync.
4. Copy .env.example to .env and set BOT_TOKEN. Never commit/share it.
5. Run lint: uv run ruff check .
6. Compile application and test modules: uv run python -m compileall -q src tests
7. Run type checks: MYPYPATH=src uvx --from mypy==1.18.2 mypy --explicit-package-bases --ignore-missing-imports --follow-imports=silent src
8. Run tests: PYTHONPATH=src uv run pytest -v
9. Start: uv run python src/main.py from the repository root.

GitHub Actions runs linting, compilation, and pytest on pull requests targeting main. A live Telegram smoke test requires a valid development BOT_TOKEN.
