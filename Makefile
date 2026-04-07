PYTHON ?= python3

.PHONY: check lint test harness

check:
	$(PYTHON) -m py_compile backend/src/*.py
	node --check addon/Code.js

lint:
	$(PYTHON) -m ruff check backend/src backend/tests
	npx eslint addon/Code.js

test:
	$(PYTHON) -m unittest discover -s backend/tests

harness:
	$(PYTHON) backend/tests/run_diff_harness.py
