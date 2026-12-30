# Contributing to masstamilan-mcp

Thank you for your interest in contributing!

## Development Setup

1. Install [uv](https://docs.astral.sh/uv/) and Python 3.12+.
2. Clone the repository and sync dependencies:

```bash
git clone https://github.com/HirthikBalaji/masstamilan-mcp.git
cd masstamilan-mcp
uv sync --all-groups
```

## Quality Checks

Before opening a pull request, please ensure all checks pass locally:

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy src tests
uv run pytest -v
```

## Guidelines

- Keep unit tests offline by mocking HTTP responses with `respx`.
- Never log to `stdout` when running over MCP `stdio` transport; use Python's `logging` module (configured to write to `stderr`).
- Preserve host validation (`masstamilan.dev` / `www.masstamilan.dev`) and path-traversal safeguards in download helpers.
