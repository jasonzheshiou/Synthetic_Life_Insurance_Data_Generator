"""IO tests: store save/load round-trips and assumptions recovery."""

from __future__ import annotations

import math

import pandas as pd
import pytest

from experience.application.cli import main
from experience.application.orchestrator import run_pipeline
from experience.domain.enums import BenefitType
from experience.io.storage import (
    load_assumptions_from_store,
    load_store,
    save_store,
)


@pytest.fixture(scope="module")
def saved_store(tmp_path_factory):
    """Run the small pipeline once and persist it for all io tests."""
    from experience.assumptions.model import Assumptions

    a = Assumptions(
        n_policies=500,
        targets={
            b: t // 10
            for b, t in {
                BenefitType.DEATH: 50,
                BenefitType.CI: 120,
                BenefitType.TPD: 80,
                BenefitType.IP: 150,
            }.items()
        },
    )
    result = run_pipeline(a)
    out_dir = tmp_path_factory.mktemp("store") / "run"
    save_store(result.store, out_dir)
    return a, result, out_dir


def test_save_load_round_trip(saved_store) -> None:
    assumptions, original, out_dir = saved_store
    loaded = load_store(out_dir)

    pd.testing.assert_frame_equal(loaded.exposure, original.store.exposure, check_dtype=False)
    for benefit in BenefitType:
        pd.testing.assert_frame_equal(
            loaded.claims(benefit), original.store.claims(benefit), check_dtype=False
        )
    for benefit in BenefitType:
        pd.testing.assert_frame_equal(
            loaded.benchmark(benefit), original.store.benchmark(benefit), check_dtype=False
        )

    loaded.validate()


def test_saved_store_contains_csv_files(saved_store) -> None:
    _, _, out_dir = saved_store
    for name in ("exposure", "death_claims", "ci_claims", "tpd_claims", "ip_claims"):
        assert (out_dir / f"{name}.csv").exists(), f"missing {name}.csv"
    for benefit in BenefitType:
        assert (out_dir / "benchmarks" / f"{benefit.value}.csv").exists()


def test_assumptions_recovered(saved_store) -> None:
    assumptions, _, out_dir = saved_store
    recovered = load_assumptions_from_store(out_dir)
    assert recovered == assumptions
    assert recovered.fingerprint() == assumptions.fingerprint()


@pytest.mark.parametrize("command", ["validate", "summary"])
def test_cli_validate_and_summary(
    saved_store, capsys: pytest.CaptureFixture[str], command: str
) -> None:
    _, _, out_dir = saved_store
    exit_code = main([command, "--store", str(out_dir)])
    assert exit_code == 0
    captured = capsys.readouterr().out
    if command == "validate":
        assert "valid" in captured.lower()
    else:
        for benefit in BenefitType:
            assert benefit.value in captured


def test_cli_generate_end_to_end(tmp_path, capsys: pytest.CaptureFixture[str]) -> None:
    assumptions_file = tmp_path / "assumptions.yaml"
    from experience.assumptions.io import save_assumptions
    from experience.assumptions.model import Assumptions

    a = Assumptions(
        n_policies=300,
        targets={
            b: t // 20
            for b, t in {
                BenefitType.DEATH: 50,
                BenefitType.CI: 120,
                BenefitType.TPD: 80,
                BenefitType.IP: 150,
            }.items()
        },
    )
    save_assumptions(a, assumptions_file)

    out_dir = tmp_path / "generated"
    exit_code = main(["generate", "--assumptions", str(assumptions_file), "--out", str(out_dir)])
    assert exit_code == 0

    # CLI now writes into a timestamped subdirectory under --out.
    subdirs = [p for p in out_dir.iterdir() if p.is_dir()]
    assert len(subdirs) == 1, f"Expected 1 subdirectory, got {subdirs}"
    loaded = load_store(subdirs[0])
    assert len(loaded.exposure) == 300
    for benefit in BenefitType:
        # Actual counts follow ~Poisson(target) (sampling noise), so allow a
        # generous band around the target rather than an exact match.
        n = len(loaded.claims(benefit))
        target = a.targets[benefit]
        assert abs(n - target) <= 5 * math.sqrt(target) + 1, (
            f"{benefit.value}: {n} claims vs target {target}"
        )
