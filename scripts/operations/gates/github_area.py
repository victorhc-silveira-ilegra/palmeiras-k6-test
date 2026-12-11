from __future__ import annotations

import json
import sys

from operations.gates.common import (
    ROOT,
    check_no_emojis,
    check_secrets_and_prod,
    require_tool,
    run_cmd,
)

GITHUB_DIR = ROOT / ".github"
AGENTS_DIR = ROOT / ".agents"
CI_WORKFLOW = GITHUB_DIR / "workflows" / "ci.yml"
RELEASE_TEMPLATE = GITHUB_DIR / "workflows" / "templates" / "release-announcement.yaml"


def _verify_naming_parity() -> None:
    workflow = CI_WORKFLOW.read_text(encoding="utf-8")
    hooks = (ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    areas = {"typescript": "TypeScript", "docker": "Docker", "github": "GitHub", "scripts": "Scripts"}
    stages = {"lint": "Lint", "validate": "Validate", "security": "Segurança", "test": "Testes", "build": "Build"}
    for area, technology in areas.items():
        for stage, label in stages.items():
            name = f"{label} | {technology}"
            command = f"make app-gate AREA={area} STAGE={stage}"
            if workflow.count(f"- name: {name}\n") != 1 or workflow.count(f"run: {command}\n") != 1:
                raise RuntimeError(f"Step ausente ou duplicado em CI: {name}")
            if hooks.count(f'name: "{name}"\n') != 1 or hooks.count(f"entry: {command}\n") != 1:
                raise RuntimeError(f"Hook ausente ou duplicado: {name}")


def run_stage(stage: str, coverage_fail_under: int = 100, light_clean: bool = False) -> None:
    """Executa a etapa solicitada pelo runner compartilhado de qualidade."""
    _ = coverage_fail_under, light_clean
    gh_files = sorted([p for p in GITHUB_DIR.rglob("*") if p.is_file()])
    agent_files = sorted([p for p in AGENTS_DIR.rglob("*") if p.is_file()])

    if stage == "lint":
        print("=== [GitHub | Lint] ===")
        check_no_emojis([*gh_files, *agent_files])
        workflows = sorted(
            path for path in CI_WORKFLOW.parent.iterdir() if path.is_file() and path.suffix in {".yml", ".yaml"}
        )
        if not workflows:
            raise RuntimeError("Nenhum workflow executável em .github/workflows.")
        run_cmd([require_tool("actionlint"), *map(str, workflows)])
        return

    if stage == "security":
        print("=== [GitHub | Seguranca] ===")
        check_secrets_and_prod(gh_files, check_prod=True)
        run_cmd([require_tool("gitleaks"), "dir", ".github", "--redact", "--no-banner"])
        return

    if stage == "test":
        print("=== [GitHub | Testes] ===")
        _verify_naming_parity()
        return

    if stage == "validate":
        print("=== [GitHub | Validate] ===")
        required = (
            CI_WORKFLOW,
            RELEASE_TEMPLATE,
            GITHUB_DIR / "actions" / "ci" / "setup-node" / "action.yml",
            GITHUB_DIR / "actions" / "ci" / "validate-commitlint" / "action.yml",
            GITHUB_DIR / "actions" / "ci" / "release" / "action.yml",
            GITHUB_DIR / "actions" / "shared" / "pipeline-summary" / "action.yml",
            AGENTS_DIR / "README.md",
            AGENTS_DIR / "rules" / "architecture.md",
            AGENTS_DIR / "rules" / "testing-tdd.md",
            AGENTS_DIR / "rules" / "observability.md",
            AGENTS_DIR / "rules" / "hml-safety.md",
            AGENTS_DIR / "skills" / "quality-gate" / "SKILL.md",
            AGENTS_DIR / "skills" / "run-hml-suite" / "SKILL.md",
        )
        for req in required:
            if not req.is_file():
                raise RuntimeError(f"Arquivo GitHub/Agents ausente: {req.relative_to(ROOT).as_posix()}")
        template = (GITHUB_DIR / "pull_request_template.md").read_text(encoding="utf-8").splitlines()
        for section in ("Resumo", "Motivação", "Evidências de validação", "Impacto operacional"):
            if f"## {section}" not in template:
                raise RuntimeError(f"Seção ausente no template de PR: {section}")
        run_cmd([sys.executable, "-m", "pre_commit", "validate-config", ".pre-commit-config.yaml"])
        return

    if stage == "build":
        print("=== [GitHub | Build] ===")
        json.loads((ROOT / "linters" / "releaserc.json").read_text(encoding="utf-8"))
        if "{VERSION}" not in RELEASE_TEMPLATE.read_text(encoding="utf-8"):
            raise RuntimeError("Template de release invalido")
        return

    if stage == "clean":
        print("=== [GitHub | Clean] ===")
        return

    raise ValueError(f"Estagio desconhecido: {stage}")
