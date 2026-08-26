"""Command-line interface (one CLI entrypoint).

Commands:
    generate       run the pipeline, save the store (optionally with A/E report)
    analyze        recompute A/E from a saved store (optionally with report)
    validate       check a saved store against its column contracts
    summary        print claim counts and overall A/E per benefit
    sync-actuarial set Layer B equal to the base actual rates (Layer A)
    list-presets   print registered preset names
    ui             launch the Streamlit UI (thin wrapper over the application)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from experience.domain.enums import BenefitType


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="experience", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_gen = sub.add_parser("generate", help="run the pipeline and save the store")
    source = p_gen.add_mutually_exclusive_group()
    source.add_argument("--assumptions", type=Path, default=None, help="YAML/JSON assumptions file")
    source.add_argument("--preset", default=None, help="registered preset name (list-presets)")
    p_gen.add_argument(
        "--out", type=Path, required=True, help="output directory for the saved store"
    )
    p_gen.add_argument(
        "--report", action="store_true", help="also write A/E charts to <out>/artifacts"
    )

    p_an = sub.add_parser("analyze", help="recompute A/E from a saved store")
    p_an.add_argument("--store", type=Path, required=True)
    p_an.add_argument(
        "--report", action="store_true", help="also write A/E charts to <store>/artifacts"
    )

    p_val = sub.add_parser("validate", help="check a saved store against its column contracts")
    p_val.add_argument("--store", type=Path, required=True)

    p_sum = sub.add_parser("summary", help="print claim counts and overall A/E per benefit")
    p_sum.add_argument("--store", type=Path, required=True)

    p_sync = sub.add_parser(
        "sync-actuarial",
        help="set the actuarial assumption (Layer B) equal to the base actual rates (Layer A)",
    )
    p_sync.add_argument(
        "--assumptions",
        type=Path,
        required=True,
        help="YAML/JSON assumptions file to update in place",
    )

    sub.add_parser("list-presets", help="print registered preset names")

    p_ui = sub.add_parser("ui", help="launch the Streamlit UI")
    p_ui.add_argument("--port", type=int, default=None, help="server port (default 8501)")
    p_ui.add_argument("--headless", action="store_true", help="do not open a browser")
    p_ui.add_argument("--dry-run", action="store_true", help="print the streamlit command and exit")

    args = parser.parse_args(argv)

    if args.command == "generate":
        return _cmd_generate(args)
    if args.command == "analyze":
        return _cmd_analyze(args)
    if args.command == "validate":
        return _cmd_validate(args)
    if args.command == "summary":
        return _cmd_summary(args)
    if args.command == "list-presets":
        return _cmd_list_presets()
    if args.command == "ui":
        return _cmd_ui(args)
    return _cmd_sync(args)


def _cmd_list_presets() -> int:
    from experience.presets import list_presets

    for name in list_presets():
        print(name)
    return 0


def _cmd_ui(args: argparse.Namespace) -> int:
    import subprocess

    import experience

    main_script = Path(experience.__file__).resolve().parent / "ui" / "main.py"
    command = [sys.executable, "-m", "streamlit", "run", str(main_script)]
    if args.port is not None:
        command += ["--server.port", str(args.port)]
    if args.headless:
        command += ["--server.headless", "true"]
    if args.dry_run:
        print(" ".join(command))
        return 0
    return subprocess.call(command)


def _cmd_sync(args: argparse.Namespace) -> int:
    from experience.rates.sync import sync_actuarial_file

    before, after = sync_actuarial_file(args.assumptions)
    print(f"Actuarial assumptions set equal to base actual rates in {args.assumptions}")
    print(f"fingerprint: {before.fingerprint()} -> {after.fingerprint()}")
    print("A/E baseline will now sit at ~1.0 for both incidence and termination.")
    return 0


def _load_assumptions(path: Path | None):
    from experience.assumptions.io import load_assumptions
    from experience.assumptions.model import Assumptions

    return load_assumptions(path) if path is not None else Assumptions()


def _cmd_generate(args: argparse.Namespace) -> int:
    from experience.application.naming import make_output_dir
    from experience.application.orchestrator import run_pipeline
    from experience.io.storage import save_store

    if args.preset is not None:
        from experience.presets import load_preset

        assumptions = load_preset(args.preset)
        preset_name = args.preset
    else:
        assumptions = _load_assumptions(args.assumptions)
        preset_name = None
    out = make_output_dir(args.out, assumptions, preset_name)
    report_dir = out / "artifacts" if args.report else None
    result = run_pipeline(assumptions, report_dir=report_dir)
    save_store(result.store, out)
    print(json.dumps(result.summary, indent=2))
    print(f"Store saved to {out}")
    return 0


def _cmd_analyze(args: argparse.Namespace) -> int:
    from experience.analysis.ae import compute_ae
    from experience.analysis.termination import (
        TERMINATION_BENEFITS,
        compute_termination_ae,
        overall_termination_ae,
    )
    from experience.io.storage import load_assumptions_from_store, load_store

    store = load_store(args.store)
    assumptions = load_assumptions_from_store(args.store)
    ae = compute_ae(store, assumptions)
    termination_ae = compute_termination_ae(store, assumptions)
    if args.report:
        from experience.application.report import write_report

        written = write_report(ae, store, args.store / "artifacts", termination_ae=termination_ae)
        print(f"Wrote {len(written)} report files to {args.store / 'artifacts'}")
    for benefit, table in ae.items():
        if table.empty:
            continue
        total_ae = float(table["Actual"].sum() / table["Expected"].sum())
        line = f"{benefit.value}: overall A/E = {total_ae:.4f}"
        if benefit in TERMINATION_BENEFITS and not termination_ae[benefit].empty:
            term_ae = overall_termination_ae(termination_ae[benefit])
            line += f"  | termination A/E = {term_ae:.4f}"
        print(line)
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    from experience.io.storage import load_store

    store = load_store(args.store)
    store.validate()
    print("Store is valid.")
    return 0


def _cmd_summary(args: argparse.Namespace) -> int:
    from experience.analysis.ae import compute_ae, overall_ae
    from experience.analysis.termination import (
        TERMINATION_BENEFITS,
        compute_termination_ae,
        overall_termination_ae,
    )
    from experience.io.storage import load_assumptions_from_store, load_store

    store = load_store(args.store)
    assumptions = load_assumptions_from_store(args.store)
    ae = compute_ae(store, assumptions)
    termination_ae = compute_termination_ae(store, assumptions)
    for benefit in BenefitType:
        table = ae[benefit]
        n_claims = int(len(store.claims(benefit)))
        total_ae = overall_ae(table) if not table.empty else float("nan")
        line = f"{benefit.value}: claims={n_claims}  overall A/E={total_ae:.4f}"
        if benefit in TERMINATION_BENEFITS and not termination_ae[benefit].empty:
            term_ae = overall_termination_ae(termination_ae[benefit])
            line += f"  | termination A/E={term_ae:.4f}"
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
