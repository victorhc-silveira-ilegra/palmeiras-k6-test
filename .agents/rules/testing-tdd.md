---
trigger: always_on
---

# Regra de TDD e Cobertura de 100 Por Cento

Skills globais aplicáveis conforme a [matriz do projeto](../../AGENTS.md). `test-driven-development`, `vitest-skill`, `zero-defect-quality-gate`.

1. Novas regras de dominio ou casos de uso devem iniciar pelos testes automatizados em `tests/unit/` antes da implementacao.
2. Adaptadores em `src/infrastructure/` e o Composition Root devem ser cobertos por testes de integracao em `tests/integration/`.
3. A meta minima e inegociavel e de 100 por cento em linhas, funcoes, declaracoes e desvios (`branch coverage`) medida via `vitest run --coverage`.
4. Toda alteracao nos cenarios em `src/presentation/scenarios/*.ts` deve passar em `k6 inspect` antes de qualquer execução em HML.
5. Exija 100% de cobertura nas linhas executáveis alteradas em TypeScript e nas operações Python. Exija também 100% de linhas e desvios no escopo global `scripts/operations/`. O Stryker exige 100% de mutantes eliminados em `src/domain/policies/ResponseSafetyPolicy.ts`. O Interrogate exige 100% das docstrings públicas no escopo Python configurado. Veja os [gates de DevOps](../../docs/devops.md).
