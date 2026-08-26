# Life Insurance Experience Data Generator

Deterministic, pure-Python generator for life-insurance claims experience data
(Death / CI / TPD / IP) with actuarial A/E analysis. It produces controllable,
synthetic insurance experience so you can test machine-learning, AI, and
data-analysis workflows against known ground truth.

## Core properties

- **Deterministic**: fixed seed (default 42) ⇒ identical output, every run.
- **A/E ≈ 1.0 at the baseline** (within Poisson sampling noise ~1/√target);
  user controls produce observable deviations inside their date windows.
- **Typed configuration**: no string-keyed controls; one `Assumptions` model.
- **Pure core**: zero Streamlit/Plotly imports in `src/experience/`.

## Quick start

```bash
pip install -e ".[dev]"          # or: pip install -e .  (runtime deps only)

# generate a full run and save it (default assumptions, seed=42)
python -m experience.application.cli generate --out data/run1

# with custom assumptions + A/E charts
python -m experience.application.cli generate \
    --assumptions examples/assumptions.yaml --out data/run2 --report

# inspect a saved run
python -m experience.application.cli summary  --store data/run2
python -m experience.application.cli analyze  --store data/run2 --report
python -m experience.application.cli validate --store data/run2
```

## Development commands

| Command            | What it does                              |
|--------------------|-------------------------------------------|
| `make lint`        | ruff check + format check                 |
| `make typecheck`   | mypy over the whole package               |
| `make test`        | full pytest suite (unit + verification)   |
| `pytest -m verification` | pre-UI verification gate only       |

## Documentation

- [Usage & CLI](usage.md)
- [Assumptions & base-rates reference](assumptions-reference.md)
- [Scenario verification report (A/E behaviour of all controls)](scenario-verification-report.md)
