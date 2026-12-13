# Diretrizes Canônicas para Agentes Inteligentes

Este repositório expõe um harness universal em [.agents/](.agents/README.md) para orientar LLMs e agentes autônomos que operam sobre o **Palmeiras K6 Test (HML)**.

## Regras obrigatórias

1. **HML Exclusivo**: Nunca executar, gerar URL ou habilitar alvos de produção (`www.palmeiras.com.br`, `Prod-Site-Azion`, `prod_alb`, `1627138501`). Leia [.agents/rules/hml-safety.md](.agents/rules/hml-safety.md).
2. **Arquitetura Hexagonal e DDD**: Preservar o isolamento das camadas `src/domain/`, `src/application/`, `src/infrastructure/` e `src/presentation/`, zero comentários em `src/`, tipagem estrita TypeScript e limite máximo de 300 linhas por arquivo. Leia [.agents/rules/architecture.md](.agents/rules/architecture.md).
3. **Gates de 100%**. Mantenha 100% de linhas, desvios, funções e instruções no Vitest (V8) e 100% nas linhas executáveis alteradas. O Stryker exige que todos os mutantes de `src/domain/policies/ResponseSafetyPolicy.ts` sejam eliminados. No Python operacional, exija 100% de linhas e desvios em todo `scripts/operations/`, além de 100% nas linhas executáveis alteradas. Leia a [regra de testes](.agents/rules/testing-tdd.md).
4. **Observabilidade Semântica**: Emitir eventos exclusivamente via `EventLoggerPort` no padrão `<contexto>.<entidade>.<acao>` com sanitização ativa. Leia [.agents/rules/observability.md](.agents/rules/observability.md).
5. **Validação estática e operacional**. Use TypeScript 6.0 estrito com `tsc --noEmit`, ESLint com `eslint-plugin-security` e o orçamento de complexidade versionado. Valide os cenários com `k6 inspect` e confirme a falha esperada da trava anti-PROD. Mantenha segredos fora de código, logs e commits.
6. **Commits e Comunicação em PT-BR**: Todas as mensagens de commit, branches, PRs e relatórios devem ser escritas estritamente em **Português do Brasil (PT-BR)** seguindo Conventional Commits. Commits em inglês são proibidos. Leia [.agents/rules/git-workflow.md](.agents/rules/git-workflow.md).

7. **Python operacional 3.13**. Use Ruff em modo de verificação, `mypy --strict`, Vulture, Radon e Interrogate. O gate exige 100% de docstrings concisas nos símbolos públicos do escopo configurado.

## Contrato da esteira

Rode `make app-ci` para a validação completa na ordem Lint → Validate →
Segurança → Testes → Build. Para uma etapa, use `make app-gate AREA=<área> STAGE=<etapa>`.
O hook de commit roda Lint e Validate. O `commit-msg` roda Commitlint sobre a
mensagem real, e o `pre-push` roda Segurança, Testes e Build. No CI, Commitlint
precede os jobs por tecnologia. Confira o fluxo em [DevOps](docs/devops.md).
Cada etapa encerra na primeira falha inesperada.

## Referências operacionais

- [Comandos da suíte k6](README.md) e [topologia e diagnóstico de HML](docs/recon-hml.md).
- [Docker](docs/infra-docker.md) e [arquitetura](docs/arquitetura.md).

## Skills globais por atividade

Carregue as skills pelo nome no catálogo do assistente. O diretório canônico é
`~/.gemini/config/skills/<nome>/SKILL.md`, disponível no Codex pelo alias
`~/.codex/skills/`. Onde houver entradas em `~/.agents/skills/`, elas também
são globais. Se uma skill aplicável não estiver disponível, informe a ausência
e siga este contrato e os gates versionados. Use as skills conforme a tarefa
e as permissões da sessão.

| Atividade | Skills globais |
|---|---|
| Arquitetura e descoberta | `ddd-hexagonal-architect`, `domain-driven-design`, `brainstorming`, `grill-me` |
| Planejamento e depuração | `using-superpowers`, `writing-plans`, `executing-plans`, `systematic-debugging`, `using-git-worktrees`; para delegação autorizada, `subagent-driven-development` e `dispatching-parallel-agents` |
| Implementação | `python-pro`, `bash-scripting`, `typescript-pro` |
| Testes, cobertura e mutação | `test-driven-development`, `zero-defect-quality-gate`, `python-testing-patterns`, `pytest-skill`, `vitest-skill`, `k6-load-testing`, `k6-sre-performance` |
| CI/CD e artefatos | `github-actions`, `github-actions-templates`, `docker-management`. Para tarefas em GitLab, use `gitlab-ci` e `gitlab-ci-patterns`. |
| Segurança e cadeia de suprimentos | `api-security`, `threat-modeling`, `threat-modeling-expert`, `sbom-supply-chain`, `supply-chain-security`, `supply-chain-risk-auditor`. Use `vulnerability-scanner` e `web-security-testing` em verificações defensivas no escopo autorizado. Consulte `linux-privilege-escalation` para revisão defensiva de permissões. |
| Nuvem e observabilidade | `aws-observability`, `aws-compute`, `aws-networking`, `aws-investigation`, `aws-security`, `aws-database`, `aws-storage`, `sql-optimization-patterns`, `incident-response`. Para tarefas com Terraform no provedor aplicável, use `terraform-specialist`, `terraform-skill`, `terraform-azure` ou `terraform-gcp`. |
| Revisão e entrega | `code-review`, `requesting-code-review`, `receiving-code-review`, `verification-before-completion`, `finishing-a-development-branch`, `handoff`. Use `caveman` apenas quando for solicitado um estilo de resposta conciso. |
