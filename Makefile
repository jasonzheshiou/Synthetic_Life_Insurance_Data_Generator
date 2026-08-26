.PHONY: lint format typecheck test verify snapshot ui clean clean-all

lint:
	ruff check src tests scripts
	ruff format --check src tests scripts

format:
	ruff format src tests scripts
	ruff check --fix src tests scripts

typecheck:
	mypy

test:
	pytest

verify:
	pytest -m verification

# Regenerate tests/fixtures/exposure_pre_lapse.csv (lapse=None regression guard).
snapshot:
	python scripts/snapshot_fixture.py

ui:
	streamlit run src/experience/ui/main.py

# Remove tool caches only (keeps generated artifacts/ for inspection).
clean:
	rm -rf .pytest_cache .mypy_cache .ruff_cache

# Also remove generated data/artifacts (verification baselines, reports, stores).
clean-all: clean
	rm -rf artifacts data
