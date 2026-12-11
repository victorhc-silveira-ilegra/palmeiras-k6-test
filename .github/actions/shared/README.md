# Ações compostas compartilhadas (`.github/actions/shared/`)

Este diretório centraliza ações compostas reutilizáveis entre workflows do **Palmeiras K6 Test (HML)**.

## Ações disponíveis

- [pipeline-summary/action.yml](pipeline-summary/action.yml): Publica os resultados das etapas (`Commitlint`, `TypeScript`, `Docker`, `GitHub`, `Scripts` e publicação) em `$GITHUB_STEP_SUMMARY`.
