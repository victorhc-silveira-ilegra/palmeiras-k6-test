"""Valida os contratos dos gates sem executar ferramentas externas."""

import json
import runpy
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from operations import clean_workspace as cli
from operations import gates
from operations.gates import common, docker_area, github_area, scripts_area


@pytest.mark.parametrize(
    "args, areas, stages",
    [
        (["--stage", "pipeline"], gates.AREAS, cli.PIPELINE_STAGES),
        (["--stage", "clean"], ("typescript",), ("clean",)),
        (["--area", "docker", "--stage", "lint", "--light-clean"], ("docker",), ("lint",)),
    ],
)
def test_workspace_dispatch(monkeypatch, args, areas, stages):
    run = Mock()
    monkeypatch.setattr(cli, "run_area_stage", run)
    monkeypatch.setattr(sys, "argv", ["gate", *args])
    assert cli.main() == 0
    assert [call.args for call in run.call_args_list] == [(area, stage) for stage in stages for area in areas]
    assert all(call.kwargs["light_clean"] == ("--light-clean" in args) for call in run.call_args_list)


@pytest.mark.parametrize("status", [0, 2])
def test_workspace_preserves_explicit_exit(monkeypatch, capsys, status):
    monkeypatch.setattr(cli, "run_area_stage", Mock(side_effect=SystemExit(status)))
    monkeypatch.setattr(sys, "argv", ["gate", "--area", "github", "--stage", "validate"])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == status
    assert bool(capsys.readouterr().err) == bool(status)


def test_workspace_entrypoint_reports_first_failure(monkeypatch, capsys):
    run = Mock(side_effect=OSError("ferramenta indisponível"))
    monkeypatch.setattr(gates, "run_area_stage", run)
    monkeypatch.setattr(sys, "argv", ["gate"])
    monkeypatch.setattr(sys, "path", [item for item in sys.path if item != str(SCRIPTS)])
    with pytest.raises(SystemExit) as exc:
        runpy.run_path(str(SCRIPTS / "operations/clean_workspace.py"), run_name="__main__")
    assert exc.value.code == 1
    assert "lint | typescript" in capsys.readouterr().err
    run.assert_called_once_with("typescript", "lint", light_clean=False)


def test_unknown_area_is_rejected():
    with pytest.raises(ValueError, match="Area desconhecida"):
        gates.run_area_stage("inexistente", "test")


def test_tool_resolution_checks_path_and_executable_home(monkeypatch, tmp_path):
    monkeypatch.setattr(common.shutil, "which", lambda name: "/bin/path-tool" if name == "path-tool" else None)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    tool = tmp_path / ".local/bin/local-tool"
    tool.parent.mkdir(parents=True)
    tool.touch()
    assert common.require_tool("path-tool") == "/bin/path-tool"
    assert common.resolve_tool(tool.name) is None
    tool.chmod(0o700)
    assert common.require_tool(tool.name) == str(tool)
    with pytest.raises(RuntimeError, match="missing ausente"):
        common.require_tool("missing")


@pytest.mark.parametrize(
    "code, allow_fail, stdout, stderr", [(0, False, "", ""), (2, True, "out", "err"), (3, False, "", "diagnóstico")]
)
def test_command_diagnostics(monkeypatch, capsys, code, allow_fail, stdout, stderr):
    process = subprocess.CompletedProcess(["tool"], code, stdout, stderr)
    launch = Mock(return_value=process)
    monkeypatch.setattr(common, "require_tool", lambda name: f"/tools/{name}")
    monkeypatch.setattr(common.subprocess, "run", launch)
    if code and not allow_fail:
        with pytest.raises(RuntimeError, match="Comando falhou"):
            common.run_cmd(["tool", "test"])
    else:
        assert common.run_cmd(["tool", "test"], allow_fail=allow_fail) is process
    launch.assert_called_once_with(["/tools/tool", "test"], cwd=common.ROOT, text=True, capture_output=True)
    captured = capsys.readouterr()
    assert "[RUN] tool test" in captured.out
    assert captured.err.strip() == stderr
    if stdout:
        assert stdout in captured.out


def test_file_policies_cover_absent_files_and_exceptions(monkeypatch, tmp_path):
    monkeypatch.setattr(common, "ROOT", tmp_path)
    fixture = tmp_path / "rules.txt"
    missing = tmp_path / "missing"
    fixture.write_text("texto válido")
    common.check_no_emojis([missing, fixture])
    fixture.write_text(chr(0x1F680))
    with pytest.raises(RuntimeError, match="Emoji"):
        common.check_no_emojis([fixture])
    fixture.write_text("BEGIN " + "PRIVATE KEY")
    with pytest.raises(RuntimeError, match="private_key_block"):
        common.check_secrets_and_prod([missing, fixture])
    fixture.write_text("Prod-" + "Site-Azion")
    with pytest.raises(RuntimeError, match="Referencia proibida"):
        common.check_secrets_and_prod([fixture])
    common.check_secrets_and_prod([fixture], allowed_prod_files={fixture.name})
    common.check_secrets_and_prod([fixture], check_prod=False)


@pytest.mark.parametrize(
    "stage, commands",
    [
        ("lint", ["hadolint"]),
        ("validate", ["docker"]),
        ("security", ["trivy"]),
        ("test", ["k6"]),
        ("build", ["docker", "docker", "trivy", "trivy"]),
        ("clean", []),
    ],
)
def test_docker_stages(monkeypatch, stage, commands):
    run = Mock()
    monkeypatch.setattr(docker_area, "run_cmd", run)
    monkeypatch.setattr(docker_area, "require_tool", lambda name: name)
    gates.run_area_stage("docker", stage)
    assert [call.args[0][0] for call in run.call_args_list] == commands
    if stage == "build":
        assert "--network" in run.call_args_list[1].args[0]
        assert "none" in run.call_args_list[1].args[0]


@pytest.mark.parametrize(
    "stage, commands",
    [
        ("lint", ["actionlint"]),
        ("validate", [sys.executable]),
        ("security", ["gitleaks"]),
        ("test", []),
        ("build", []),
        ("clean", []),
    ],
)
def test_github_stages(monkeypatch, stage, commands):
    run = Mock()
    monkeypatch.setattr(github_area, "run_cmd", run)
    monkeypatch.setattr(github_area, "require_tool", lambda name: name)
    github_area.run_stage(stage)
    assert [call.args[0][0] for call in run.call_args_list] == commands


@pytest.mark.parametrize("module", [docker_area, github_area, scripts_area])
def test_unknown_stage_is_rejected(module):
    with pytest.raises(ValueError, match="Estagio desconhecido"):
        module.run_stage("inexistente")


def test_missing_docker_and_github_files(monkeypatch, tmp_path):
    monkeypatch.setattr(docker_area, "DOCKERFILE", docker_area.ROOT / "missing-docker")
    with pytest.raises(RuntimeError, match="Arquivo Docker ausente"):
        docker_area.run_stage("validate")
    monkeypatch.setattr(github_area, "ROOT", tmp_path)
    monkeypatch.setattr(github_area, "CI_WORKFLOW", tmp_path / "ci.yml")
    with pytest.raises(RuntimeError, match="Nenhum workflow"):
        github_area.run_stage("lint")
    with pytest.raises(RuntimeError, match="Arquivo GitHub/Agents ausente"):
        github_area.run_stage("validate")


def test_github_validates_template_release_and_step_parity(monkeypatch):
    read = Path.read_text

    def replace_section(path, *args, **kwargs):
        text = read(path, *args, **kwargs)
        return text.replace("## Motivação", "## Contexto") if path.name == "pull_request_template.md" else text

    monkeypatch.setattr(Path, "read_text", replace_section)
    with pytest.raises(RuntimeError, match="Seção ausente"):
        github_area.run_stage("validate")

    def remove_step(path, *args, **kwargs):
        text = read(path, *args, **kwargs)
        return text.replace("Lint | TypeScript", "Lint renomeado") if path == github_area.CI_WORKFLOW else text

    monkeypatch.setattr(Path, "read_text", remove_step)
    with pytest.raises(RuntimeError, match="Step ausente"):
        github_area.run_stage("test")

    def remove_hook(path, *args, **kwargs):
        text = read(path, *args, **kwargs)
        return text.replace("Lint | TypeScript", "Hook renomeado") if path.name == ".pre-commit-config.yaml" else text

    monkeypatch.setattr(Path, "read_text", remove_hook)
    with pytest.raises(RuntimeError, match="Hook ausente"):
        github_area.run_stage("test")

    def remove_version(path, *args, **kwargs):
        text = read(path, *args, **kwargs)
        return text.replace("{VERSION}", "sem-versão") if path == github_area.RELEASE_TEMPLATE else text

    monkeypatch.setattr(Path, "read_text", remove_version)
    with pytest.raises(RuntimeError, match="Template de release"):
        github_area.run_stage("build")


@pytest.mark.parametrize("stage", ["lint", "validate", "security", "build", "clean"])
def test_scripts_complete_each_stage(monkeypatch, stage):
    run = Mock()
    monkeypatch.setattr(scripts_area, "run_cmd", run)
    monkeypatch.setattr(scripts_area, "require_tool", lambda tool: tool)
    scripts_area.run_stage(stage)
    assert run.called == (stage != "clean")


@pytest.mark.parametrize("missing", ["scripts/README.md", "linters/git-hooks/install.sh"])
def test_scripts_validate_missing_inputs(monkeypatch, missing):
    path_exists = Path.is_file
    omitted = scripts_area.ROOT / missing
    monkeypatch.setattr(Path, "is_file", lambda path: path != omitted and path_exists(path))
    monkeypatch.setattr(scripts_area, "run_cmd", Mock())
    with pytest.raises(RuntimeError, match="ausente"):
        scripts_area.run_stage("validate")


@pytest.mark.parametrize(
    "branch_coverage, totals",
    [
        (False, {}),
        (True, {"num_statements": 0}),
        (True, {"num_branches": 0}),
        (True, {"missing_lines": 1}),
        (True, {"missing_branches": 1}),
        (True, {}),
    ],
)
def test_scripts_gate_requires_exact_fresh_coverage(monkeypatch, tmp_path, branch_coverage, totals):
    monkeypatch.setattr(scripts_area, "ROOT", tmp_path)
    coverage = tmp_path / "coverage"
    coverage.mkdir()
    for extension in ("json", "xml"):
        (coverage / f"operations.{extension}").write_text("antigo")
    counts = {"num_statements": 100000, "num_branches": 100000, "missing_lines": 0, "missing_branches": 0}
    counts.update(totals)
    calls = []

    def execute(args):
        calls.append(args)
        if args[1:4] == ["-m", "coverage", "run"]:
            assert not (coverage / "operations.json").exists()
            assert not (coverage / "operations.xml").exists()
            assert "--source=scripts/operations" in args
        if args[1:4] == ["-m", "coverage", "json"]:
            Path(args[-1]).write_text(json.dumps({"meta": {"branch_coverage": branch_coverage}, "totals": counts}))
        if args[1:4] == ["-m", "coverage", "xml"]:
            Path(args[-1]).write_text("<coverage />")

    monkeypatch.setattr(scripts_area, "run_cmd", execute)
    if branch_coverage and not totals:
        scripts_area.run_stage("test")
        assert calls[-1] == ["make", "hml-anti-prod"]
        diff = next(args for args in calls if "linters/quality/coverage-diff.sh" in args)
        assert diff[-1] == "operations"
        assert Path(diff[-2]).name == "operations.xml"
        assert (coverage / "operations.json").is_file()
        assert (coverage / "operations.xml").is_file()
    else:
        with pytest.raises(RuntimeError, match="deve ser 100%"):
            scripts_area.run_stage("test")
        assert calls[-1][3] == "json"
        assert not (coverage / "operations.xml").exists()
