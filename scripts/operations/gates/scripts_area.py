from __future__ import annotations

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from operations.gates.common import (
    ROOT,
    check_no_emojis,
    check_secrets_and_prod,
    require_tool,
    run_cmd,
)

SCRIPTS_DIR = ROOT / "scripts"
LINTERS_DIR = ROOT / "linters"


def _require_complete_coverage(report: Path) -> None:
    coverage = json.loads(report.read_text(encoding="utf-8"))
    totals = coverage["totals"]
    if (
        not coverage["meta"]["branch_coverage"]
        or not totals["num_statements"]
        or not totals["num_branches"]
        or totals["missing_lines"]
        or totals["missing_branches"]
    ):
        raise RuntimeError("Cobertura global do Python operacional deve ser 100% em linhas e desvios.")


def _test_python_operations() -> None:
    report_dir = ROOT / "coverage"
    report_dir.mkdir(exist_ok=True)
    final_json = report_dir / "operations.json"
    final_xml = report_dir / "operations.xml"
    final_json.unlink(missing_ok=True)
    final_xml.unlink(missing_ok=True)
    with TemporaryDirectory(dir=report_dir) as temporary:
        work = Path(temporary)
        data_file = str(work / ".coverage-operations")
        json_report = work / final_json.name
        xml_report = work / final_xml.name
        run_cmd(
            [
                sys.executable,
                "-m",
                "coverage",
                "run",
                "--branch",
                "--source=scripts/operations",
                "--data-file",
                data_file,
                "-m",
                "pytest",
                "-q",
                "tests/operations",
            ]
        )
        run_cmd([sys.executable, "-m", "coverage", "combine", "--data-file", data_file])
        run_cmd(
            [
                sys.executable,
                "-m",
                "coverage",
                "json",
                "--data-file",
                data_file,
                "-o",
                str(json_report),
            ]
        )
        _require_complete_coverage(json_report)
        run_cmd([sys.executable, "-m", "coverage", "report", "--data-file", data_file, "--fail-under=100"])
        run_cmd([sys.executable, "-m", "coverage", "xml", "--data-file", data_file, "-o", str(xml_report)])
        run_cmd(["bash", "linters/quality/coverage-diff.sh", sys.executable, str(xml_report), "operations"])
        json_report.replace(final_json)
        xml_report.replace(final_xml)


def run_stage(stage: str, coverage_fail_under: int = 100, light_clean: bool = False) -> None:
    """Executa a etapa solicitada pelo runner compartilhado de qualidade."""
    _ = coverage_fail_under, light_clean
    script_files = [
        *sorted(
            [
                p
                for p in SCRIPTS_DIR.rglob("*")
                if p.is_file() and "__pycache__" not in p.parts and p.suffix in {".sh", ".py", ".md"}
            ]
        ),
        *sorted([p for p in LINTERS_DIR.rglob("*") if p.is_file()]),
        ROOT / "Makefile",
        ROOT / ".pre-commit-config.yaml",
        ROOT / ".githooks" / "pre-commit",
        ROOT / ".githooks" / "pre-push",
        ROOT / ".githooks" / "commit-msg",
    ]
    sh_scripts = [
        *sorted((LINTERS_DIR / "quality").glob("*.sh")),
        SCRIPTS_DIR / "recon-hml.sh",
        SCRIPTS_DIR / "cloudwatch-summary.sh",
        LINTERS_DIR / "git-hooks" / "install.sh",
        LINTERS_DIR / "git-hooks" / "pre-commit",
        LINTERS_DIR / "git-hooks" / "commitlint.sh",
        LINTERS_DIR / "git-hooks" / "commit-msg",
        LINTERS_DIR / "git-hooks" / "bin" / "resolve_venv_python.sh",
        LINTERS_DIR / "git-hooks" / "bin" / "python",
        LINTERS_DIR / "git-hooks" / "bin" / "pre-commit",
        ROOT / ".githooks" / "pre-commit",
        ROOT / ".githooks" / "pre-push",
        ROOT / ".githooks" / "commit-msg",
    ]

    if stage == "lint":
        print("=== [Scripts | Lint] ===")
        run_cmd([sys.executable, "-m", "ruff", "check", "scripts", "tests/operations", "linters/quality"])
        run_cmd([sys.executable, "-m", "ruff", "format", "--check", "scripts", "tests/operations", "linters/quality"])
        check_no_emojis(script_files)
        run_cmd([require_tool("shellcheck"), *[p.relative_to(ROOT).as_posix() for p in sh_scripts]])
        run_cmd(["bash", "linters/quality/type-operations.sh", sys.executable])
        run_cmd([sys.executable, "linters/quality/complexity_gate.py", "scripts/operations", "linters/quality"])
        run_cmd([sys.executable, "-m", "vulture", "--min-confidence", "80", "scripts/operations", "linters/quality"])
        run_cmd([sys.executable, "-m", "interrogate", "--fail-under", "100", "scripts/operations", "linters/quality"])
        return

    if stage == "security":
        print("=== [Scripts | Seguranca] ===")
        check_secrets_and_prod(script_files, check_prod=False)
        run_cmd([sys.executable, "-m", "bandit", "-q", "-r", "scripts/operations", "--severity-level", "medium"])
        run_cmd([sys.executable, "-m", "pip_audit", "--local"])
        return

    if stage == "test":
        _test_python_operations()
        print("=== [Scripts | Testes] ===")
        run_cmd([sys.executable, "scripts/operations/clean_workspace.py", "--help"])
        run_cmd(["make", "-n", "WP_AUTH_COOKIE=", "WP_NONCE=", "hml-smoke", "hml-fanbase", "docker-smoke", "app-ci"])
        run_cmd(["make", "hml-anti-prod"])
        return

    if stage == "validate":
        print("=== [Scripts | Validate] ===")
        for sh in sh_scripts:
            if not sh.is_file():
                raise RuntimeError(f"Script ausente: {sh.relative_to(ROOT).as_posix()}")
            run_cmd(["bash", "-n", sh.relative_to(ROOT).as_posix()])
        for req in (
            SCRIPTS_DIR / "README.md",
            LINTERS_DIR / "README.md",
            LINTERS_DIR / "commitlint.config.mjs",
            ROOT / "Makefile",
            ROOT / ".pre-commit-config.yaml",
        ):
            if not req.is_file():
                raise RuntimeError(f"Arquivo de script/config ausente: {req.relative_to(ROOT).as_posix()}")
        return

    if stage == "build":
        print("=== [Scripts | Build] ===")
        run_cmd([sys.executable, "-m", "compileall", "-q", "scripts/operations"])
        return

    if stage == "clean":
        print("=== [Scripts | Clean] ===")
        return

    raise ValueError(f"Estagio desconhecido: {stage}")
