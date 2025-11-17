
format:
	uv run ruff format .
	uv run ruff check --fix .

test-format:
	uv run ruff format --check .
	uv run ruff check .

test-python:
	uv run coverage run -m unittest discover src
	uv run coverage report

test: test-format test-python
	@echo "All tests passed!"
