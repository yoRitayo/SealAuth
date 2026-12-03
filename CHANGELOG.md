# Changelog

## v2.0 (02/12/2026): correções de segurança após a análise do relatório PRJ1-AUTH-001

Base: `develop` em `2749a4c`. Cada item fecha uma limitação apontada na Seção 8.3 do relatório v1.0 ou encontrada durante a revisão, e é coberto por pelo menos um teste.

### Rede e transporte (E08)

| Mudança | Arquivos | Teste |
|---|---|---|
| Proxy reverso Nginx 1.27 termina o TLS na borda: TLS 1.2 e 1.3 apenas, suítes ECDHE + AEAD, sem session tickets, `server_tokens off` | `proxy/default.conf.template`, `docker-compose.yml` | SEC-2b, SEC-3 |
| HTTP (porta 80) responde 301 para HTTPS; HSTS em todas as respostas (`HSTS_MAX_AGE`: 300 s local, 1 ano em produção) | idem | SEC-3 |
| Cabeçalhos de segurança: CSP, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `Permissions-Policy`, `Cache-Control: no-store` na API | idem | SEC-3 |
| Só o proxy publica portas, e apenas em `127.0.0.1` (80, 443, 8443). Removidas as portas 3006, 8001 e **5433 (PostgreSQL)** | `docker-compose.yml` | SEC-4 |
| IP real do cliente: o proxy sobrescreve `X-Forwarded-For`, e o Uvicorn só confia no IP fixo do proxy (`FORWARDED_ALLOW_IPS=172.28.10.10`, sub-rede com faixa dinâmica separada) | `docker-compose.yml`, `src/backend/Dockerfile` | verificação manual (Seção 8 do relatório) |
| Primeira camada de rate limit no proxy: 10 logins/min por IP (rajada 5), 429 em JSON com `Retry-After` | `proxy/default.conf.template` | verificação manual |
| E-mail: `starttls()` agora valida o certificado e o nome do servidor SMTP | `src/backend/email_service.py` | — |

### Credenciais e autenticação (E01, E02, E03)

| Mudança | Arquivos | Teste |
|---|---|---|
| **Admin padrão sem senha fixa.** A senha `Admin@123` saiu do código; o admin inicial recebe `ADMIN_SENHA_INICIAL` (validada pela política) ou uma senha aleatória de 24 caracteres exibida uma única vez | `src/backend/scripts/seed.py` | T04, SEC-4 |
| **Lista de senhas proibidas corrigida.** Todas as entradas eram minúsculas e sem símbolo, e a política exige maiúscula e símbolo: a lista nunca disparava (`Senha@123`, `Admin@123` eram aceitas). Agora compara também a senha sem símbolos. Mesma correção no frontend | `src/backend/schemas/senha.py`, `src/frontend/pages/utils.ts` | T04 |
| A senha não pode conter o nome de usuário, o e-mail ou a parte local do e-mail (cadastro, troca e redefinição) | `schemas/senha.py`, `schemas/usuario.py`, `controllers/auth_con.py`, `controllers/usuarios_con.py` | T04 |
| **Enumeração por tempo eliminada.** Usuário inexistente, conta bloqueada e conta pendente executam o Argon2id contra um hash fictício: diferença de tempo caiu de ≈ 40 ms para ≈ 1,5 ms | `src/backend/seguranca.py`, `controllers/auth_con.py` | T08 |
| `JWT_SECRET` deixou de ser obrigatório (o JWT é RS256); removidos o Docker secret `jwt_secret` e os scripts `scripts/gerar_jwt_secret.*` | `src/backend/config.py`, `docker-compose.yml`, `scripts/` | suíte completa |

### Auditoria e detecção (E04, E06, E07)

| Mudança | Arquivos | Teste |
|---|---|---|
| Gatilho `BEFORE TRUNCATE` na trilha de auditoria: nem o superusuário esvazia o log | `src/backend/database/protecoes.sql` | SEC-5 |
| Alertas imutáveis (gatilhos contra `UPDATE`, `DELETE` e `TRUNCATE`; app sem esses privilégios). A FK `ON DELETE SET NULL` foi removida no banco, como já era na trilha: a exclusão do usuário reescrevia o alerta e quebrava o hash assinado | `protecoes.sql`, `entidades/alertas_ent.py` | SEC-5, verificação manual |
| **Removida a rota `/alertas/gerar-assinatura`**, que assinava conteúdo arbitrário com a chave do servidor. `POST /alertas` não aceita mais hash nem assinatura do cliente: o servidor calcula e assina | `controllers/alertas_con.py`, `schemas/alerta.py`, `deteccao.py`, frontend (`AbaAlertasAdmin.tsx`, `alertas-service.ts`, `alertas-types.ts`) | T14 |
| Nova rota `GET /alertas/verificar` (recalcula o hash e confere a assinatura de cada alerta) | `controllers/alertas_con.py`, `deteccao.py` | T14 |
| Acesso negado pelo RBAC (403) gera o evento `acesso_negado` na trilha | `controle_acesso.py`, `auditoria.py` | T11 (cenário 5), T13 |
| Pedido de recuperação de senha gera `recuperacao_solicitada` (sem gravar o e-mail) | `controllers/auth_con.py`, `auditoria.py` | T13 |

### Robustez

| Mudança | Arquivos | Teste |
|---|---|---|
| `limpar_bloqueios_expirados` só trata erros de banco (antes engolia qualquer exceção) e faz rollback | `src/backend/utils_bloqueio.py` | suíte da equipe |
| Ativação de conta: o `except Exception` engolia o próprio `HTTPException` de e-mail inválido | `controllers/auth_con.py` | — |
| Uvicorn sem `--reload` (o código é copiado para a imagem; o reload não tinha efeito) | `src/backend/Dockerfile` | — |
| Alvos `make test-unit`, `test-integration`, `test-e2e` rodam no host (a pasta `tests/` não está na imagem) | `Makefile` | — |

### Revisão de código da v2.0

Uma revisão de todo o código apontou dez problemas, inclusive efeitos colaterais das próprias correções acima. Todos foram corrigidos e cobertos por testes.

| Problema | Correção | Teste |
|---|---|---|
| A regra de identidade rodava depois de o token de redefinição ser consumido: uma senha recusada gastava o link | O token é consultado (`GET`) antes e só consumido (`GETDEL`) depois da validação | T09 |
| `POST /auth/esqueci-senha` gravava um evento assinado na trilha imutável a cada pedido anônimo, sem limite | 5/min por IP no proxy (também em `/auth/reenviar-ativacao`); na API, 5/min por IP e por e-mail, com 429 antes de qualquer gravação | T13 |
| `registrar_evento` abria uma segunda sessão: cada 403 ocupava duas conexões do pool | O evento é gravado na sessão da requisição, com commit imediato | T11, T13 |
| Alertas criados até a v1.0 (hash do cliente) apareciam para sempre como adulterados, e os gatilhos impedem apagá-los | `GET /alertas/verificar` lista esses alertas à parte, em `legados` | T14 |
| A limpeza de bloqueios decifrava o e-mail de cada usuário: um e-mail ilegível derrubava todo login com 500 | A rotina não carrega a coluna cifrada (`defer`) | T15 |
| A ativação decifrava o e-mail no `db.get`, fora do `try`: 500 em vez de 400 (já existia na v1.0) | `db.get` dentro do tratamento de `InvalidTag` | T15 |
| Os 403 de "só o próprio usuário" (ver, renomear ou trocar a senha de outro) não eram auditados | `acesso_negado` também nessas regras | T11 |
| `GET /alertas/verificar` bloqueava o laço de eventos e não era usado pela interface | Rota síncrona, lida em lotes; botão "Verificar integridade" no painel | T14 |
| O campo de usuário do alerta manual era obrigatório na interface, embora a API aceite alerta só por IP | Campo opcional | manual |
| O 429 do próprio Nginx saía sem os cabeçalhos de segurança (o `add_header` do bloco substitui os do servidor) | Cabeçalhos repetidos no bloco do 429 | manual |

### Conformidade com o escopo (E01–E10)

| Divergência | Correção | Teste |
|---|---|---|
| E10 afirma validação de "tipo, tamanho e formato", mas nome de usuário e e-mail eram texto livre | `NomeUsuario` (3 a 32 caracteres: `A-Z a-z 0-9 . _ -`) e `Email` (`EmailStr`, até 254) no cadastro, troca de nome, recuperação e reenvio | T04 |
| E01 afirma validação no cliente e no servidor, mas a regra "não conter nome/e-mail" só existia no servidor | `ValidadorDeSenha.validar(senha, identidade)` no cadastro e na troca de senha (na redefinição, só no servidor) | FE-1, `tsc` |
| `config.py` ainda tinha `http://localhost:3006` como URL padrão do frontend | Padrão `https://localhost` | — |

As recusas do firewall de IP e de contas bloqueadas continuam sem evento por requisição (o bloqueio em si já é auditado); o texto do escopo E06 foi ajustado para dizer isso.

### Consistência entre código, configuração e documentação

| Inconsistência | Correção |
|---|---|
| `JWT_EXPIRAMENTO_MINUTOS` e `REFRESH_TOKEN_EXPIRAMENTO_DIAS` estavam no `.env`, mas o compose não os repassava à API: mudar o `.env` não tinha efeito | Repassados no `docker-compose.yml` (padrões 15 min e 1 dia) |
| `REDIS_URL` e `PORTA_APLICACAO` no `.env.template` só valem fora do Docker, sem aviso | Comentados no modelo |
| URL padrão da API no frontend (`api.ts`) ainda era `http://localhost:8001`; o FE-2 simulava a mesma URL | `https://localhost:8443` nos dois |
| Restos do segredo de JWT nos `conftest.py` | Removidos |
| SEC-5 falhava, em vez de ser pulado, sem o contêiner do banco | Pulado com o motivo, como os demais |
| `tests/security/README.md`: contagens por teste, SEC-2a descrito como aprovado sem ter sido executado, instrução obsoleta para a v1.0 | Corrigido, com avisos sobre o bloqueio do `admin` pelo SEC-4 e sobre o IDS |

### Testes

- Novos: **T04** (política de senhas), **T08** (tempo e status do login), **T13** (eventos sem escrita na trilha), **T14** (alertas assinados pelo servidor), **T15** (robustez com e-mail ilegível), **SEC-2b** (captura com tcpdump), **SEC-3** (TLS e cabeçalhos), **SEC-4** (superfície de rede e senha padrão), **SEC-5** (imutabilidade no banco).
- T11: asserção do admin corrigida (exigia exatamente uma consulta ao banco) e cenário 5 (auditoria do 403) implementado.
- T09: a fixture do usuário ganhou nome e e-mail (regra de identidade da senha).
- `test_deteccao.py`: o banco falso ganhou `all()`, cuja falta era escondida pelo `except Exception` da limpeza de bloqueios.
- Testes de mutação: cada uma das 13 correções testadas por T04, T08, T09, T11, T13, T14 e T15 foi desfeita uma a uma; todas as mutações foram detectadas.

### Resultado

| Suíte | v1.0 (`develop`) | v2.0 |
|---|---|---|
| T01–T15 (unitários e integração) | 27 de 28 | 90 de 90 |
| Suíte da equipe (`src/backend/tests`) | 186 | 186 no contêiner Linux (no Windows: 185 + 1 pulado, permissão POSIX) |
| Segurança E2E | SEC-1 passa, SEC-2 **reprova** | 26 de 26 (SEC-2a pulado sem TShark) |
