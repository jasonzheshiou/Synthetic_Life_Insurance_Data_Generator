"""Explicit benefit registry (no importlib auto-discovery).

Every benefit line is declared once here with its schema, benchmark prefix,
exposure flag column, and benchmark age grid. The simulation layer registers
its generator callables separately; the orchestrator combines both.
"""

from dataclasses import dataclass

from pydantic import BaseModel

from experience.domain.enums import BenefitType
from experience.domain.errors import ConfigurationError
from experience.domain.schemas import CLAIM_SCHEMAS


@dataclass(frozen=True)
class BenefitDescriptor:
    """Declarative description of one benefit line."""

    benefit: BenefitType
    claim_schema: type[BaseModel]  # pydantic row model from schemas.CLAIM_SCHEMAS
    benchmark_prefix: str
    target_column: str  # exposure flag column, e.g. "has_death"
    age_range: tuple[int, int]  # inclusive grid for benchmarks


REGISTRY: dict[BenefitType, BenefitDescriptor] = {
    benefit: BenefitDescriptor(
        benefit=benefit,
        claim_schema=CLAIM_SCHEMAS[benefit],
        benchmark_prefix={
            BenefitType.DEATH: "DeathMortalityRatePer1000",
            BenefitType.CI: "CIIncidenceRatePer1000",
            BenefitType.TPD: "TPDIncidenceRatePer1000",
            BenefitType.IP: "IPIncidenceRatePer1000",
        }[benefit],
        target_column={
            BenefitType.DEATH: "has_death",
            BenefitType.CI: "has_ci",
            BenefitType.TPD: "has_tpd",
            BenefitType.IP: "has_ip",
        }[benefit],
        age_range=(18, 70),
    )
    for benefit in BenefitType
}


def get_descriptor(benefit: BenefitType) -> BenefitDescriptor:
    """Return the descriptor for ``benefit`` or raise ``ConfigurationError``."""
    try:
        return REGISTRY[benefit]
    except KeyError as exc:
        raise ConfigurationError(f"No benefit registered for {benefit!r}") from exc
