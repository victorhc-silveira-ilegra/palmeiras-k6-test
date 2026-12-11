# Linters, Git Hooks e Governança de Commits (`linters/`)

Especificação dos padrões de qualidade de código, análise estática e automações de hooks locais do repositório **Palmeiras K6 Test (HML)**.

## 1. Git hooks e CI

Os hooks interrompem a execução na primeira falha. O `pre-commit` executa Lint e Validate, o `commit-msg` valida a mensagem com Commitlint e o `pre-push` executa Segurança, Testes e Build.

O GitHub Actions começa com Commitlint em PRs e pushes para `main`. Em seguida, os jobs de TypeScript, Docker, GitHub e Scripts executam os gates aplicáveis em paralelo. Cada job expõe um step por etapa, com nomes como `Lint | TypeScript`.

## 2. Instalação e Execução Manual

```bash
make app-pre-commit
make app-pre-commit-run
make app-pre-push-run
make app-ci
```

## 3. Regras TypeScript e ESLint ([eslint.config.mjs](../eslint.config.mjs))

- `@typescript-eslint/strict` habilitado em `src/` e `tests/`.
- `@typescript-eslint/no-explicit-any`: erro.
- `@typescript-eslint/explicit-function-return-type`: erro.
- `max-lines`: máximo de 300 linhas por arquivo.
- `no-restricted-imports`: impede `src/domain/` e `src/application/` de importar `k6*`, `node:*`, `infrastructure` ou `presentation`.

## 4. Convenção de Commits

Todas as mensagens de commit seguem **Conventional Commits** em português brasileiro:

- **Tipos Permitidos**: `feat`, `fix`, `docs`, `style`, `refactor`, `perf`, `test`, `build`, `ci`, `chore`, `revert`.
- **Estrutura**: `<tipo>(<escopo opcional>): <descrição em letras minúsculas>`.
- **Exemplo**: `docs(arquitetura): padroniza documentacao tecnica conforme contrato hexagonal`.
