"""UI layer tests (REMAINING-WORK.md section 3): import rules + headless rendering."""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src" / "experience"
UI_DIR = SRC_DIR / "ui"

pytest.importorskip("streamlit")
pytest.importorskip("plotly")


def _imported_modules(path: Path) -> list[str]:
    """Top-level (level-0) module names imported by a file, via AST."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            modules.append(node.module)
    return modules


def test_core_never_imports_streamlit_or_plotly() -> None:
    for path in sorted(SRC_DIR.rglob("*.py")):
        if UI_DIR in path.parents:
            continue
        for module in _imported_modules(path):
            assert not module.startswith(("streamlit", "plotly")), f"{path} imports {module}"


def test_ui_imports_only_public_experience_api() -> None:
    for path in sorted(UI_DIR.rglob("*.py")):
        for module in _imported_modules(path):
            if module.startswith("experience"):
                assert module == "experience" or module.startswith("experience.ui"), (
                    f"{path} imports {module}; ui/ may only import the public experience API"
                )


def test_ui_packages_import_cleanly() -> None:
    import experience.ui
    import experience.ui.store
    import experience.ui.widgets.controls

    assert experience.ui.MAIN_SCRIPT.is_file()


def test_app_renders_all_pages_headlessly() -> None:
    import sys

    from streamlit.testing.v1 import AppTest

    if str(SRC_DIR.parent) not in sys.path:  # non-installed (src layout) environments
        sys.path.insert(0, str(SRC_DIR.parent))
    app = AppTest.from_file(str(UI_DIR / "main.py"), default_timeout=120)
    app.run()
    assert not app.exception, f"main page raised: {[e.value for e in app.exception]}"
    for page in sorted(page.name for page in (UI_DIR / "pages").glob("*.py")):
        app.switch_page(f"pages/{page}")
        app.run()
        assert not app.exception, f"page {page} raised: {[e.value for e in app.exception]}"


def test_ui_command_dry_run() -> None:
    env = {**os.environ, "PYTHONPATH": str(SRC_DIR.parent)}
    result = subprocess.run(
        [sys.executable, "-m", "experience.application.cli", "ui", "--dry-run"],
        capture_output=True,
        text=True,
        env=env,
        cwd=PROJECT_ROOT,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "streamlit" in result.stdout
    assert "main.py" in result.stdout
