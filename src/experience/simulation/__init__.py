"""Simulation layer: exposure + claim generators (one entry per benefit)."""

from experience.domain.enums import BenefitType
from experience.simulation.benchmarks import build_benchmarks
from experience.simulation.claims import generate_claims
from experience.simulation.exposure import generate_exposure

#: Generator callable per benefit: (exposure, assumptions, rng) -> claims frame.
GENERATORS = dict.fromkeys(BenefitType, generate_claims)

__all__ = ["GENERATORS", "build_benchmarks", "generate_claims", "generate_exposure"]
