# DevOps, CI/CD e Automação Contínua

Especificação formal da esteira de qualidade local, git hooks e Integração Contínua (CI) do **Palmeiras K6 Test (HML)**.

## Gates locais e GitHub Actions

O Makefile, os hooks e os jobs de TypeScript, Docker, GitHub e Scripts usam o mesmo orquestrador. Instale Python e Node.js, além de Docker com Compose, `k6`, `hadolint`, `trivy`, `actionlint`, `gitleaks` e `shellcheck` no PATH. Rode `make app-install` para preparar as dependências do projeto.

| Comando | Verificação |
| --- | --- |
| `make app-pre-commit` | Instala os hooks de commit, mensagem e push |
| `make app-pre-commit-run` | Lint e Validate em todos os arquivos |
| `make app-pre-push-run` | Segurança, Testes e Build em todos os arquivos |
| `make app-gate AREA=typescript STAGE=test` | Testes e cobertura de 100% na área selecionada |
| `make app-ci` | Lint, Validate, Segurança, Testes e Build |

No GitHub Actions, Commitlint valida as mensagens em ordem e bloqueia os jobs seguintes se encontrar uma falha. Os jobs de tecnologia param no primeiro step que falhar. PRs e pushes para `main` executam a suíte completa. A release roda somente em push elegível para `main`, após aprovação de todos os jobs. `[skip-cd]` mantém o CI e pula a publicação. O [template de PR](../.github/pull_request_template.md) orienta o registro dos resultados.

Vitest exige 100% de linhas, desvios, funções e instruções. O gate de Scripts executa os testes Python de operações e a checagem anti-PROD. O build Docker gera localmente a imagem `palmeiras-k6:ci`.

## Proteção, documentação e artefatos

As regras de `main` exigem diretamente os checks de Commitlint, SAST e qualidade das áreas do repositório. No push para `main`, a proveniência depende desses jobs, e a release depende da proveniência. A release publica uma tag no commit aprovado e registra o histórico nas notas do GitHub Releases.

Ruff verifica estilo e formato e Vulture verifica código não usado dentro do escopo Python do projeto. Interrogate exige 100% de docstrings nos símbolos públicos da aplicação e das automações. Testes, nomes privados, métodos especiais e funções locais aninhadas ficam fora do escopo de documentação.

Os builds arquivam seus artefatos e inventários de dependências. Em pushes para `main`, o job de proveniência atesta os artefatos e os SBOMs antes da release.

O step `Testes | Scripts` exige 100% de linhas e desvios em `scripts/operations/`. O relatório de cobertura é publicado como artefato após a aprovação do gate. O Node.js 24 executa o Vitest e a auditoria npm, incluindo as dependências de desenvolvimento.

O gate Docker constrói a imagem e faz smoke sem acesso à rede. Trivy bloqueia vulnerabilidades críticas e vulnerabilidades altas com correção disponível. O relatório completo de achados altos e críticos acompanha o artefato do CI.

## Comandos de operação em HML

```bash
# Execução canônica em HML (exclusivo HML)
make test-smoke TARGET=alb   # Validação funcional direta no ALB (recomendado)
make test-smoke TARGET=ec2   # Validação direta na EC2 via túnel SSM
make test-504 MODE=compare   # Comparativo 3-vias de timeout e sessão
make obs-recon               # Descoberta de recursos atuais de HML
make hml-anti-prod           # Valida fail-fast contra prod_alb
```

## Testar o ALB com a origem protegida

`make test-smoke TARGET=alb` usa uma EC2 saudável do `TESTE-WP` para abrir um túnel SSM até uma interface privada do ALB descoberto. A URL continua sendo `https://hmlverdao.palmeiras.com.br`; o mapeamento de conexão do k6 aponta para a porta local do túnel, preservando hostname, SNI e validação do certificado. O controlador encerra a sessão ao final, inclusive quando o k6 reprova thresholds.

```bash
make test-smoke TARGET=alb
make test-smoke TARGET=all
make docker-test TEST=smoke TARGET=alb
```

São necessários AWS CLI autenticado, Session Manager Plugin e permissões SSM para `AWS-StartPortForwardingSessionToRemoteHost`. A instância gerenciada precisa alcançar a porta 443 privada do ALB. O SG cliente `hml-k6-ssm-client` identifica somente os hosts de HML autorizados; o ALB permite HTTPS desse grupo pela rede privada. A entrada pública permanece restrita à lista Azion. O executor não cria regras temporárias, não libera o IP do operador e não modifica `/etc/hosts`.

O manifesto registra `connection_mode=ssm_private_alb`, `selected_instance` e `alb_private_ip`. O acesso direto público ao ALB continua bloqueado. A configuração de rede foi persistida no template do ASG, sem refresh. A comparação de latência deve considerar o transporte SSM; esse caminho atende diagnóstico funcional e não representa capacidade ou latência de tráfego público. A execução via Docker utiliza a rede host configurada no projeto Linux para alcançar o túnel local. Carga e estresse continuam exigindo autorização própria.

## Gates de risco do CI

- Ruff verifica estilo e formato antes da análise de tipos e da higiene do Python. Mypy usa modo estrito, inclusive para as automações. Vulture e Interrogate verificam código morto e docstrings. Radon bloqueia complexidade acima do grau C em símbolos novos e aumentos nas poucas exceções versionadas.
- Gitleaks confere a área preparada para commit e os commits do CI. Bandit roda no gate local e no CI. CodeQL usa a suíte `security-extended`, publica o SARIF no workflow e bloqueia erros ou severidades de segurança a partir de 7.
- Pip-audit bloqueia CVEs instaladas. O inventário versionado rejeita licenças de runtime novas ou desconhecidas.
- O Dependabot agrupa atualizações minor e patch por ecossistema às segundas-feiras, 09h (São Paulo), com limite de cinco PRs por ecossistema e majors reservados para revisão manual. Restrições homologadas de minor permanecem quando aplicáveis.
- A conclusão bem-sucedida do CI de um PR do Dependabot dispara a automação via `workflow_run`. O job de classificação, somente leitura, identifica o PR do próprio repositório para a `main` com o SHA testado e exige que todos os commits tenham autoria do Dependabot, assinatura válida e metadados minor/patch, inclusive agrupados. Majors, digests sem classificação e commits humanos exigem revisão manual. O job de merge usa a definição da branch padrão e não carrega código nem artefatos do PR. O disparo manual pelo ID do CI é exclusivamente diagnóstico.
- O grupo npm reúne atualizações minor e patch, incluindo o core e o runner do Stryker. A compatibilidade entre eles é verificada pelos gates existentes. No CI de PRs do Dependabot, apenas a mensagem agrupada gerada pelo bot pode usar o assunto padrão em inglês, após verificação da assinatura e da identidade do autor de cada commit. O Commitlint mantém as demais regras. Para integrar manualmente uma atualização agrupada, use squash com mensagem em português.
- O merge por squash exige branch atualizada, checks obrigatórios aprovados e o mesmo SHA testado. A API aplica o ruleset da `main`, recusa uma revisão que tenha mudado e registra uma mensagem de commit em português. O Dependabot pode disparar nova avaliação ao atualizar um PR desatualizado.
- Após confirmar o merge, a automação envia `dependabot_patch_merged` com o SHA integrado. O CI/CD verifica se esse SHA está no histórico da revisão da `main` analisada e inclui Proveniência e Release. Se o envio falhar depois do merge, reexecute os jobs com falha para reenviar o evento com o SHA integrado.
- Os testes exigem 100% de cobertura nas linhas executáveis alteradas, além dos limiares globais existentes. O gate de mutação exige que os testes eliminem 100% dos mutantes no módulo crítico configurado.
- TypeScript usa `tsc --noEmit`, ESLint para estilo, complexidade e regras de segurança, CodeQL, npm audit e Vitest. Stryker testa a política de segurança das respostas.
- O gate de cobertura global inclui os scripts operacionais, o orquestrador e os gates em `scripts/operations/`. O gate de diff continua exigindo 100% nas linhas executáveis alteradas em seu escopo.
- Hadolint, Docker Compose e Trivy verificam o Dockerfile, a configuração e a imagem construída.


DAG canônico: [WORKFLOWS.md](../.github/workflows/WORKFLOWS.md).
