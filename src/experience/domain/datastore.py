"""DataStore: typed container for generated data and benchmarks.

A DataStore is immutable once built. ``validate()`` checks column contracts
against the domain schemas; it raises ``ValidationError`` rather than returning
sentinel values (HANDOVER.md §7 error policy).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, ClassVar

import pandas as pd

from experience.domain.enums import BenefitType
from experience.domain.errors import AnalysisError, ValidationError
from experience.domain.registry import REGISTRY
from experience.domain.schemas import ExposureRecord


@dataclass(frozen=True)
class DataStore:
    """All datasets produced by one pipeline run."""

    exposure: pd.DataFrame
    death_claims: pd.DataFrame
    ci_claims: pd.DataFrame
    tpd_claims: pd.DataFrame
    ip_claims: pd.DataFrame
    benchmarks: dict[BenefitType, pd.DataFrame] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    #: Canonical benefit -> DataStore attribute name (single source of truth).
    CLAIM_FRAME_ATTRS: ClassVar[dict[BenefitType, str]] = {
        BenefitType.DEATH: "death_claims",
        BenefitType.CI: "ci_claims",
        BenefitType.TPD: "tpd_claims",
        BenefitType.IP: "ip_claims",
    }

    def claims(self, benefit: BenefitType) -> pd.DataFrame:
        """Return the claims frame for ``benefit`` (may be empty, never None)."""
        attr = self.CLAIM_FRAME_ATTRS.get(benefit)
        if attr is None:
            raise ValidationError(f"Unknown benefit {benefit!r}")
        return getattr(self, attr)

    def benchmark(self, benefit: BenefitType) -> pd.DataFrame:
        """Return the benchmark frame for ``benefit`` or raise ``AnalysisError``."""
        try:
            return self.benchmarks[benefit]
        except KeyError as exc:
            raise AnalysisError(f"No benchmark built for {benefit!r}") from exc

    def validate(self) -> None:
        """Check column contracts; raise ``ValidationError`` on any violation.

        Empty claims frames are legal (zero-claim runs); an empty exposure is not.
        """
        if self.exposure is None or self.exposure.empty:
            raise ValidationError("DataStore.exposure must be non-empty")

        required = set(ExposureRecord.model_fields)
        missing = required - set(self.exposure.columns)
        if missing:
            raise ValidationError(f"exposure missing columns: {sorted(missing)}")

        for benefit, descriptor in REGISTRY.items():
            frame = self.claims(benefit)
            # Optional (defaulted) fields may be absent as all-None columns.
            claim_required = {
                name for name, f in descriptor.claim_schema.model_fields.items() if f.is_required()
            }
            if not frame.empty:
                claim_missing = claim_required - set(frame.columns)
                if claim_missing:
                    raise ValidationError(
                        f"{benefit.value} claims missing columns: {sorted(claim_missing)}"
                    )

        for benefit in BenefitType:
            bench = self.benchmarks.get(benefit)
            if bench is None or bench.empty:
                raise ValidationError(f"benchmark for {benefit.value} must be non-empty")
            if {"Age", "Gender"} - set(bench.columns):
                raise ValidationError(f"benchmark for {benefit.value} missing Age/Gender columns")
