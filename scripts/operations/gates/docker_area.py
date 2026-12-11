from __future__ import annotations

from operations.gates.common import (
    ROOT,
    check_no_emojis,
    check_secrets_and_prod,
    require_tool,
    run_cmd,
)

DOCKER_DIR = ROOT / "infra" / "docker"
DOCKERFILE = DOCKER_DIR / "Dockerfile"
COMPOSE_FILE = DOCKER_DIR / "docker-compose.yml"
HADOLINT_CFG = DOCKER_DIR / ".hadolint.yaml"


def run_stage(stage: str, coverage_fail_under: int = 100, light_clean: bool = False) -> None:
    """Executa a etapa solicitada pelo runner compartilhado de qualidade."""
    _ = coverage_fail_under, light_clean
    docker_files = [
        DOCKERFILE,
        COMPOSE_FILE,
        HADOLINT_CFG,
        ROOT / ".dockerignore",
        ROOT / "infra" / "README.md",
    ]

    if stage == "lint":
        print("=== [Docker | Lint] ===")
        check_no_emojis([f for f in docker_files if f.is_file()])
        hadolint = require_tool("hadolint")
        run_cmd([hadolint, "-c", HADOLINT_CFG.relative_to(ROOT).as_posix(), DOCKERFILE.relative_to(ROOT).as_posix()])
        return

    if stage == "security":
        print("=== [Docker | Seguranca] ===")
        check_secrets_and_prod(docker_files, check_prod=True)
        run_cmd(
            [
                "trivy",
                "config",
                "--quiet",
                "--exit-code",
                "1",
                "--severity",
                "HIGH,CRITICAL",
                DOCKER_DIR.relative_to(ROOT).as_posix(),
            ]
        )
        return

    if stage == "test":
        print("=== [Docker | Testes] ===")
        run_cmd(["k6", "inspect", "src/presentation/scenarios/smoke.ts"])
        return

    if stage == "validate":
        print("=== [Docker | Validate] ===")
        for req in (DOCKERFILE, COMPOSE_FILE, HADOLINT_CFG, ROOT / ".dockerignore", ROOT / "infra" / "README.md"):
            if not req.is_file():
                raise RuntimeError(f"Arquivo Docker ausente: {req.relative_to(ROOT).as_posix()}")
        run_cmd(
            [
                "docker",
                "compose",
                "--env-file",
                ".env.example",
                "-f",
                COMPOSE_FILE.relative_to(ROOT).as_posix(),
                "--project-directory",
                ".",
                "config",
                "-q",
            ]
        )
        return

    if stage == "build":
        print("=== [Docker | Build] ===")
        image = "palmeiras-k6:ci"
        run_cmd(["docker", "build", "-f", DOCKERFILE.relative_to(ROOT).as_posix(), "-t", image, "."])
        run_cmd(["docker", "run", "--rm", "--network", "none", image, "inspect", "src/presentation/scenarios/smoke.ts"])
        run_cmd(["trivy", "image", "--scanners", "vuln", "--severity", "CRITICAL", "--exit-code", "1", image])
        run_cmd(
            [
                "trivy",
                "image",
                "--scanners",
                "vuln",
                "--severity",
                "HIGH",
                "--ignore-unfixed",
                "--exit-code",
                "1",
                image,
            ]
        )
        return

    if stage == "clean":
        print("=== [Docker | Clean] ===")
        return

    raise ValueError(f"Estagio desconhecido: {stage}")
