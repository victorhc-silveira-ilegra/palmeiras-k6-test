"""Exercita o gate TypeScript via Python com ferramentas substituídas por dublês."""

import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from operations.gates import typescript_area as gate


@pytest.mark.parametrize(
    "source, expected",
    [
        ("const url = 'https://site.invalid';\n// anotação\nlet n = 4 / 2;", [2]),
        ('const a = "texto\\"//"; const b = `/*literal*/`; /* linha\ncontinuação */', [1]),
        ("const quote = '\\'//';\nconst a = /[a/b]\\/c[xy]/; // anotação", [2]),
        ("const a = /incompleta\nlet b = 1; /* bloco */", [2]),
        ("/^a[b]c/.test('abc')", []),
        ("// final sem quebra", [1]),
    ],
)
def test_source_comment_locations(source, expected):
    assert gate.has_ts_comments(source) == expected


def test_source_rules_include_declarations_and_report_file_limit(monkeypatch, tmp_path):
    monkeypatch.setattr(gate, "ROOT", tmp_path)
    monkeypatch.setattr(gate, "SRC_DIR", tmp_path)
    monkeypatch.setattr(gate, "TESTS_DIR", tmp_path)
    declaration = tmp_path / "globals.d.ts"
    declaration.write_text("// documentação da declaração")
    source = tmp_path / "module.ts"
    source.write_text("export const value = 1")
    gate._verify_ts_source_rules()
    source.write_text("// comentário")
    with pytest.raises(RuntimeError, match="Comentarios proibidos"):
        gate._verify_ts_source_rules()
    source.write_text("\n" * (gate.MAX_FILE_LINES + 1))
    with pytest.raises(RuntimeError, match="excede"):
        gate._verify_ts_source_rules()


def test_markdown_links_skip_fences_and_generated_directories(monkeypatch, tmp_path):
    monkeypatch.setattr(gate, "ROOT", tmp_path)
    for directory in ("node_modules", "dist", "coverage", ".venv"):
        generated = tmp_path / directory / "generated.md"
        generated.parent.mkdir()
        generated.write_text("[inválido](missing.md)")
    doc = tmp_path / "README.md"
    doc.write_text("[externo](https://example.invalid) [âncora](#início)\n```text\n[ignorado](no.md)\n```\n")
    doc.write_text(doc.read_text() + "[local](README.md#início)")
    gate._verify_markdown_links()
    doc.write_text("[quebrado](missing.md)")
    with pytest.raises(RuntimeError, match="Link Markdown quebrado"):
        gate._verify_markdown_links()


@pytest.mark.parametrize("stage", ["lint", "validate", "security", "build", "clean"])
def test_typescript_stages(monkeypatch, tmp_path, stage):
    run = Mock()
    monkeypatch.setattr(gate, "run_cmd", run)
    if stage == "clean":
        monkeypatch.setattr(gate, "ROOT", tmp_path)
        for directory in ("coverage", "dist", "src/__pycache__", ".venv/__pycache__", "node_modules/__pycache__"):
            (tmp_path / directory).mkdir(parents=True)
        gate.run_stage(stage, light_clean=True)
        assert (tmp_path / "dist").exists()
        assert not (tmp_path / "src/__pycache__").exists()
        gate.run_stage(stage)
        assert not (tmp_path / "dist").exists()
        assert (tmp_path / ".venv/__pycache__").exists()
        assert (tmp_path / "node_modules/__pycache__").exists()
    else:
        gate.run_stage(stage)
        assert run.called


def test_typescript_rejects_missing_structure(monkeypatch):
    real_is_file = Path.is_file
    monkeypatch.setattr(Path, "is_file", lambda path: path != gate.ROOT / "README.md" and real_is_file(path))
    monkeypatch.setattr(gate, "run_cmd", Mock())
    with pytest.raises(RuntimeError, match="Arquivo estrutural ausente"):
        gate.run_stage("validate")
    with pytest.raises(ValueError, match="Estagio desconhecido"):
        gate.run_stage("inexistente")


@pytest.mark.parametrize(
    "state, error",
    [
        ("success", None),
        ("weak-threshold", "inferior a 100"),
        ("empty-coverage", "Cobertura de linhas"),
        ("missed-branch", "Cobertura de linhas"),
        ("unexpected-success", "Falha na verificacao anti-PROD"),
        ("bad-failure", "Falha na verificacao anti-PROD"),
        ("no-mutants", "Mutação exige"),
        ("survived", "Mutação exige"),
    ],
)
def test_typescript_quality_results(monkeypatch, tmp_path, state, error):
    monkeypatch.setattr(gate, "ROOT", tmp_path)
    scenarios = tmp_path / "src/presentation/scenarios"
    scenarios.mkdir(parents=True)
    monkeypatch.setattr(gate, "SRC_DIR", tmp_path / "src")
    (scenarios / "smoke.ts").touch()
    (scenarios / "_shared.ts").touch()
    coverage = tmp_path / "coverage"
    coverage.mkdir()
    calls = []

    def execute(args, allow_fail=False):
        calls.append(args)
        code, output = 0, ""
        if args[:2] == ["npx", "vitest"]:
            totals = {
                key: {"total": 100000, "covered": 100000} for key in ("lines", "branches", "functions", "statements")
            }
            if state == "empty-coverage":
                totals["lines"]["total"] = 0
            if state == "missed-branch":
                totals["branches"]["covered"] -= 1
            (coverage / "coverage-summary.json").write_text(json.dumps({"total": totals}))
        if allow_fail:
            code = 0 if state == "unexpected-success" else 1
            output = "" if state == "bad-failure" else "ABORTADO [ANTI-PROD]"
        if args[:2] == ["npx", "stryker"]:
            statuses = [] if state == "no-mutants" else ["Survived" if state == "survived" else "Killed"]
            report = {"files": {"policy.ts": {"mutants": [{"status": status} for status in statuses]}}}
            (coverage / "mutation.json").write_text(json.dumps(report))
        return subprocess.CompletedProcess(args, code, output, "")

    monkeypatch.setattr(gate, "run_cmd", execute)
    if error:
        with pytest.raises(RuntimeError, match=error):
            gate.run_stage("test", coverage_fail_under=99 if state == "weak-threshold" else 100)
    else:
        gate.run_stage("test")
        assert calls[-1] == ["npx", "stryker", "run"]
        assert not any("_shared.ts" in " ".join(cmd) for cmd in calls)
