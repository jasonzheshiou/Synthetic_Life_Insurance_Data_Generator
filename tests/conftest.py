"""Shared pytest fixtures."""

from __future__ import annotations

import math

import numpy as np
import pytest

from experience.assumptions.model import Assumptions
from experience.domain.enums import BenefitType


def ae_tolerance(target: int, sigma: float = 5.0) -> float:
    """Tolerance band for the baseline overall A/E under Poisson sampling noise.

    The total actual claim count is ``~ Poisson(target)``, so overall A/E
    fluctuates around 1.0 with standard deviation ~1/sqrt(target). ``sigma``
    is the number of standard deviations the band should cover.
    """
    return sigma / math.sqrt(target)


def small_targets() -> dict[BenefitType, int]:
    return {
        BenefitType.DEATH: 50,
        BenefitType.CI: 120,
        BenefitType.TPD: 80,
        BenefitType.IP: 150,
    }


@pytest.fixture(scope="session")
def small_assumptions() -> Assumptions:
    """Fast configuration for unit tests (2k policies)."""
    return Assumptions(n_policies=2_000, targets=small_targets())


@pytest.fixture(scope="session")
def medium_assumptions() -> Assumptions:
    """Medium configuration for verification-gate tests (20k policies)."""
    return Assumptions(
        n_policies=20_000,
        targets={b: t * 10 for b, t in small_targets().items()},
    )


@pytest.fixture(scope="session")
def rng() -> np.random.Generator:
    return np.random.default_rng(42)
