# Workflows — DAG real

CI por tecnologia e merge automático de atualizações minor e patch verificadas.
O evento repository_dispatch complementa push na main para merges realizados pelo token do Actions.

```mermaid
flowchart TD
  commitlint["CI - Commitlint"]
  typescript["CI - TypeScript"]
  docker["CI - Docker"]
  github["CI - GitHub"]
  scripts["CI - Scripts"]
  sast_python["CI - SAST Python"]
  sast_typescript["CI - SAST TypeScript"]
  provenance["CI - Proveniência"]
  release["CI - Release"]
  pipeline_summary["CI - Resumo"]
  commitlint --> typescript
  commitlint --> docker
  commitlint --> github
  commitlint --> scripts
  commitlint --> sast_python
  commitlint --> sast_typescript
  commitlint --> provenance
  typescript --> provenance
  docker --> provenance
  github --> provenance
  scripts --> provenance
  sast_python --> provenance
  sast_typescript --> provenance
  provenance --> release
  commitlint --> pipeline_summary
  typescript --> pipeline_summary
  docker --> pipeline_summary
  github --> pipeline_summary
  scripts --> pipeline_summary
  sast_python --> pipeline_summary
  sast_typescript --> pipeline_summary
  provenance --> pipeline_summary
  release --> pipeline_summary
```

## Integração automática do Dependabot

```mermaid
flowchart TD
  ci["CI de PR do Dependabot concluído com sucesso"] --> classificar["Classificar atualizações assinadas"]
  diagnostico["Disparo manual: somente diagnóstico"] --> classificar
  classificar --> elegivel{"Evento automático e minor/patch elegível?"}
  elegivel -->|Não| manual["Sem merge automático"]
  elegivel -->|Sim| integrar["Integrar revisão aprovada"]
  integrar --> checks{"SHA, checks e ruleset permitem merge?"}
  checks -->|Não| aguardar["Aguardar nova validação"]
  checks -->|Sim| squash["Squash e repository_dispatch"]
  squash --> main["CI/CD da main"]
```

- CI: cancelamento por PR/branch.
- Proveniência: main em push ou integração do Dependabot; consome os artefatos construídos e inventariados pelos gates.
- Release: após proveniência; sincroniza tags, ignora commits técnicos e opt-outs.
- Resumo: todos os jobs, inclusive SAST e proveniência.
- CodeQL: SARIF local obrigatório; publicação mediante CODEQL_UPLOAD_ENABLED=true após confirmar licença.
- Não há CD/Destroy.

Consulte [DevOps](../../docs/devops.md).
