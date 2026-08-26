"""Analysis layer: A/E ratios and the expected basis.

The per-cell expected basis is computed by ``simulation.benchmarks.expected_counts``
(Layer B applied to exposure) and consumed here; ``compute_ae`` accepts the
precomputed cells so a full pipeline run does not recompute them.
"""

from experience.analysis.ae import compute_ae, overall_ae
from experience.analysis.termination import (
    compute_termination_ae,
    overall_termination_ae,
)

__all__ = [
    "compute_ae",
    "compute_termination_ae",
    "overall_ae",
    "overall_termination_ae",
]
