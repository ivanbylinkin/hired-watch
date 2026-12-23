.PHONY: test lint check

# Run the pytest suite (see tests/test_architecture.py for the AST-based
# layer checks that back up the import-linter contracts in pyproject.toml).
test:
	.venv/bin/python -m pytest tests/ -q

# Enforce the layer dependency rule (see pyproject.toml's
# [tool.importlinter] contracts and README.md's Architecture section).
lint:
	.venv/bin/lint-imports

# Everything CI runs.
check: lint test
