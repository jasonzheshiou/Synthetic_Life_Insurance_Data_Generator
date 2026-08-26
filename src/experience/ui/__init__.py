"""Streamlit presentation layer (thin wrapper over the experience application).

Hard rules (REMAINING-WORK.md section 3, enforced by tests/test_ui.py):
- this package imports only the public ``experience`` API (plus
  ``streamlit``/``plotly``/``pandas`` for presentation);
- ``src/experience`` never imports ``streamlit`` or ``plotly``;
- no actuarial logic here: every displayed number comes from
  ``PipelineResult`` / ``DataStore`` (summary, A/E tables, claims frames).
"""

from pathlib import Path

#: Main script for ``streamlit run`` (used by the ``experience ui`` command).
MAIN_SCRIPT: Path = Path(__file__).resolve().parent / "main.py"

__all__ = ["MAIN_SCRIPT"]
