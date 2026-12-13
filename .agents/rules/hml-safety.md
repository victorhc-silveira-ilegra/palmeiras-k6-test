---
trigger: always_on
---

# Regra Invariante de Seguranca Anti-PROD (Somente HML)

Skills globais aplicáveis conforme a [matriz do projeto](../../AGENTS.md). `k6-load-testing`, `k6-sre-performance`, `aws-observability`.

1. E terminantemente proibido direcionar qualquer execucao ou script para o ambiente de producao (`www.palmeiras.com.br`, `Prod-Site-Azion`, `prod_alb`, `1627138501`).
2. O Value Object `TargetEnvironment` deve abortar imediatamente (`ForbiddenProductionTargetError`) caso `TARGET_ENV`, `baseUrl` ou `hostHeader` contenham qualquer padrao proibido de producao.
3. Todas as chamadas HTTP em `K6HttpTransportAdapter` devem aplicar `redirects: 0` para impedir redirecionamento automatico `302` do `log_homolog_v2()` em HTML para `www.palmeiras.com.br`.
4. O threshold `checks{check:no_prod_redirect}: ['rate==1']` é obrigatório em todos os cenários da suíte.
5. Confira a topologia com `make obs-recon` antes de executar testes autorizados em HML. Use o ALB para teste direto, o túnel SSM para acesso ao EC2 ou a borda Azion conforme o cenário. Para carga de torcida, exija autorização explícita e `ALLOW_FANBASE_LOAD=true`. Correlacione o período com `make obs-collect RUN=reports/runs/<ID>.json`. Veja [os comandos da suíte](../../README.md) e o [guia de diagnóstico](../../docs/recon-hml.md).
