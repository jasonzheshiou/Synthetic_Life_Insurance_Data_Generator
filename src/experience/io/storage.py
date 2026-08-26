"""Persistence for DataStore (CSV always, parquet when available).

Layout of a saved store directory::

    <dir>/
        exposure.csv            (always)
        exposure.parquet        (when pyarrow is available)
        death_claims.csv
        death_claims.parquet
        ci_claims.csv
        ci_claims.parquet
        tpd_claims.csv
        tpd_claims.parquet
        ip_claims.csv
        ip_claims.parquet
        benchmarks/<benefit>.csv
        benchmarks/<benefit>.parquet
        metadata.json           (seed, fingerprint, assumptions)
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from experience.assumptions.model import Assumptions
from experience.domain.datastore import DataStore
from experience.domain.enums import BenefitType
from experience.domain.errors import StorageError

try:  # pragma: no cover - exercised implicitly by environment
    import pyarrow  # noqa: F401

    _HAS_PARQUET = True
except ImportError:  # pragma: no cover
    _HAS_PARQUET = False

#: Top-level store frame files, in save/load order (benefit -> attr mapping
#: lives in ``DataStore.CLAIM_FRAME_ATTRS``; not needed here).
_FRAME_ATTRS: tuple[str, ...] = (
    "exposure",
    "death_claims",
    "ci_claims",
    "tpd_claims",
    "ip_claims",
)


def save_store(store: DataStore, directory: Path | str) -> None:
    """Write a DataStore to ``directory`` (created if missing).

    Always writes CSV files for every frame; also writes parquet alongside
    when pyarrow is available.  ``load_store`` reads parquet first and falls
    back to CSV, so both formats stay interchangeable.
    """
    d = Path(directory)
    d.mkdir(parents=True, exist_ok=True)

    for attr in _FRAME_ATTRS:
        frame = getattr(store, attr)
        _write_frame(frame, d / f"{attr}.csv")
        if _HAS_PARQUET:
            _write_frame(frame, d / f"{attr}.parquet")

    bench_dir = d / "benchmarks"
    bench_dir.mkdir(exist_ok=True)
    for benefit, frame in store.benchmarks.items():
        _write_frame(frame, bench_dir / f"{benefit.value}.csv")
        if _HAS_PARQUET:
            _write_frame(frame, bench_dir / f"{benefit.value}.parquet")

    # metadata carries the full assumptions block so analyze can reload it.
    (d / "metadata.json").write_text(json.dumps(store.metadata, indent=2), encoding="utf-8")


def load_store(directory: Path | str) -> DataStore:
    """Read a DataStore previously written by ``save_store``."""
    d = Path(directory)
    if not d.exists():
        raise StorageError(f"Store directory not found: {d}")

    def _read(name: str) -> pd.DataFrame:
        for ext in (".parquet", ".csv"):
            path = d / f"{name}{ext}"
            if path.exists():
                return _read_frame(path)
        raise StorageError(f"Missing frame file for {name} in {d}")

    frames = {attr: _read(attr) for attr in _FRAME_ATTRS}

    benchmarks: dict[BenefitType, pd.DataFrame] = {}
    bench_dir = d / "benchmarks"
    if bench_dir.exists():
        for benefit in BenefitType:
            for ext in (".parquet", ".csv"):
                path = bench_dir / f"{benefit.value}{ext}"
                if path.exists():
                    benchmarks[benefit] = _read_frame(path)
                    break

    metadata_path = d / "metadata.json"
    metadata: dict[str, Any] = (
        json.loads(metadata_path.read_text(encoding="utf-8")) if metadata_path.exists() else {}
    )

    return DataStore(
        exposure=frames["exposure"],
        death_claims=frames["death_claims"],
        ci_claims=frames["ci_claims"],
        tpd_claims=frames["tpd_claims"],
        ip_claims=frames["ip_claims"],
        benchmarks=benchmarks,
        metadata=metadata,
    )


def load_assumptions_from_store(directory: Path | str) -> Assumptions:
    """Rebuild the Assumptions used to build a saved store (from metadata)."""
    d = Path(directory)
    metadata_path = d / "metadata.json"
    if not metadata_path.exists():
        raise StorageError(f"No metadata.json in {d}; cannot recover assumptions")
    raw = json.loads(metadata_path.read_text(encoding="utf-8"))
    if "assumptions" not in raw:
        raise StorageError("Store metadata does not contain an 'assumptions' block")
    return Assumptions.model_validate(raw["assumptions"])


def _write_frame(frame: pd.DataFrame, path: Path) -> None:
    try:
        if _HAS_PARQUET and path.suffix == ".parquet":
            frame.to_parquet(path, index=False)
        else:
            frame.to_csv(path, index=False)
    except Exception as exc:
        raise StorageError(f"Failed writing {path}: {exc}") from exc


def _read_frame(path: Path) -> pd.DataFrame:
    try:
        if path.suffix == ".parquet":
            return pd.read_parquet(path)
        return pd.read_csv(path)
    except Exception as exc:
        raise StorageError(f"Failed reading {path}: {exc}") from exc
