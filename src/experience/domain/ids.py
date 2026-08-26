"""Canonical ID formats (one definition, reused everywhere).

Policy IDs:  ``POL-000001``
Claim IDs:   ``DTH-000001``, ``CI-000001``, ``TPD-000001``, ``IP-000001``
"""

import re

from experience.domain.enums import BenefitType
from experience.domain.errors import ValidationError

POLICY_ID_PATTERN = r"^POL-\d{6}$"

CLAIM_PREFIXES: dict[BenefitType, str] = {
    BenefitType.DEATH: "DTH",
    BenefitType.CI: "CI",
    BenefitType.TPD: "TPD",
    BenefitType.IP: "IP",
}


def make_policy_id(seq: int) -> str:
    """Return the canonical policy ID for 1-based sequence ``seq``."""
    if seq < 1:
        raise ValidationError(f"Policy sequence must be >= 1, got {seq}")
    return f"POL-{seq:06d}"


def make_claim_id(benefit: BenefitType, seq: int) -> str:
    """Return the canonical claim ID for benefit and 1-based sequence ``seq``."""
    if seq < 1:
        raise ValidationError(f"Claim sequence must be >= 1, got {seq}")
    return f"{CLAIM_PREFIXES[benefit]}-{seq:06d}"


def validate_policy_id(policy_id: str) -> None:
    """Raise ``ValidationError`` unless ``policy_id`` matches the canonical format."""
    if not re.fullmatch(POLICY_ID_PATTERN, policy_id):
        raise ValidationError(f"Invalid policy ID {policy_id!r}; expected POL-000001 style")


def validate_claim_id(claim_id: str, benefit: BenefitType) -> None:
    """Raise ``ValidationError`` unless ``claim_id`` matches the benefit's format."""
    pattern = rf"^{CLAIM_PREFIXES[benefit]}-\d{{6}}$"
    if not re.fullmatch(pattern, claim_id):
        raise ValidationError(f"Invalid {benefit.value} claim ID {claim_id!r}")
