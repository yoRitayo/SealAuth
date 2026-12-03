# SealAuth

**Serviço de autenticação seguro com detecção de comportamento suspeito e trilha de auditoria à prova de adulteração.**

Trabalho prático da disciplina de **Segurança da Informação**: desenvolvimento de uma solução de Segurança da Informação.
Equipe: Alicia Benedetto Lima, Eduardo Feitosa Nunes e Rita de Cássia Brasil Alves.
O relatório técnico (PRJ1-AUTH-001 v2.0) é entregue separadamente; as mudanças de cada versão estão no [`CHANGELOG.md`](CHANGELOG.md).

## Sumário

- **Parte I: o projeto**
  - [1. Problema e relevância](#1-problema-e-relevância)
  - [2. Fundamentação técnica](#2-fundamentação-técnica)
  - [3. A solução](#3-a-solução)
  - [4. Arquitetura e tecnologias](#4-arquitetura-e-tecnologias)
  - [5. Metodologia de desenvolvimento](#5-metodologia-de-desenvolvimento)
  - [6. Demonstração prática: cenários de teste](#6-demonstração-prática-cenários-de-teste)
  - [7. Resultados](#7-resultados)
  - [8. Limitações e melhorias futuras](#8-limitações-e-melhorias-futuras)
  - [9. Conclusão](#9-conclusão)
  - [10. Referências](#10-referências)
- **Parte II: como executar**
  - [Pré-requisitos](#pré-requisitos) · [Instalação](#instalação) · [Primeiro acesso](#primeiro-acesso) · [Testes automatizados](#testes-automatizados) · [Comandos úteis](#comandos-úteis) · [Produção](#modo-desenvolvimento-x-produção) · [Solução de problemas](#solução-de-problemas)

---

# Parte I: o projeto

## 1. Problema e relevância

### Problema

Como autenticar usuários remotamente de forma que:

1. as credenciais não possam ser obtidas nem adivinhadas, seja em repouso, em trânsito ou por tentativa e erro;
2. uma sessão autenticada não possa ser sequestrada nem usada além do necessário;
3. cada usuário só acesse o que o seu papel permite;
4. toda tentativa de acesso, legítima ou não, fique registrada de forma que não possa ser apagada ou adulterada sem detecção.

### Cenário

A *TechNorte Soluções*, empresa **fictícia** de software com cerca de 120 colaboradores, mantinha cadastros de usuários separados em cada sistema interno (RH, financeiro e suporte), com senhas guardadas de formas diferentes e sem registro centralizado de acessos. Depois que credenciais vazadas de um serviço externo foram reutilizadas com sucesso contra um desses sistemas (*credential stuffing*), a empresa decidiu centralizar a autenticação em um único serviço: o SealAuth.

### Ativos, sistemas e usuários envolvidos

| Ativo | Propriedade crítica | Onde fica |
|---|---|---|
| Senhas dos usuários | Confidencialidade | Só em trânsito, cifradas com TLS |
| Hashes de senha | Confidencialidade | PostgreSQL (Argon2id) |
| Access e refresh tokens | Confidencialidade, autenticidade | Memória do navegador; cookie `HttpOnly`; Redis (só o hash) |
| Tokens de ativação e de redefinição | Confidencialidade | E-mail; Redis (só o hash) |
| Chaves criptográficas (RSA, AES, HMAC, TLS) | Confidencialidade, integridade | `keys/`, montada somente leitura, fora do git |
| Trilha de auditoria e alertas | Integridade, não repúdio | PostgreSQL, com gatilhos de imutabilidade |
| E-mails dos usuários (dado pessoal, LGPD) | Confidencialidade | PostgreSQL, cifrados com AES-256-GCM |
| Serviço de login | Disponibilidade | API e proxy |

**Atores:** usuário final, analista de segurança (lê alertas e auditoria), administrador (gerencia contas, papéis e bloqueios), servidor SMTP (externo) e o atacante (na Internet, na mesma rede Wi-Fi ou com credenciais vazadas de outro serviço).

### Justificativa

Credenciais roubadas ou fracas estão entre os principais vetores de acesso inicial em violações de dados (Verizon DBIR). Falhas de autenticação, de criptografia, de controle de acesso e de registro de eventos ocupam quatro categorias do OWASP Top 10 (A01, A02, A07 e A09). Um serviço central de autenticação concentra esse risco: se for bem protegido, protege todos os sistemas que dependem dele; se falhar, compromete todos de uma vez.

### Temas da proposta contemplados

| Tema da proposta | Como aparece no SealAuth |
|---|---|
| Detector de atividades suspeitas (regras) | IDS com 6 regras sobre as tentativas de login e resposta automática (IPS) |
| Gestão de incidentes (registro, classificação, resposta automatizada) | Alertas classificados por severidade, bloqueio automático de conta e de IP, painel do analista |
| Forense digital (hash para integridade de evidências; análise de registros) | Trilha de auditoria com SHA-256 encadeado e assinatura RSA-PSS, com verificador que aponta o registro adulterado |
| Análise de vulnerabilidades (portas e serviços expostos em ambiente autorizado) | Testes automatizados de TLS, portas expostas e imutabilidade no banco, sempre no ambiente próprio |

## 2. Fundamentação técnica

**Conceitos:** tríade CID mais autenticidade e não repúdio; defesa em profundidade; menor privilégio e negação por padrão; hashing adaptativo de senhas; criptografia autenticada (AEAD); assinatura digital; TLS com *forward secrecy*; HSTS.

**Ameaças e controles (modelo STRIDE):**

| Categoria | Ameaças | Controles |
|---|---|---|
| **S**poofing | Força bruta, dicionário, *credential stuffing*, JWT forjado, credencial padrão | Argon2id, política de senhas, rate limit e bloqueio de conta, IDS, JWT RS256 com algoritmo fixo, admin sem senha fixa |
| **T**ampering | Adulteração de logs ou alertas; *man-in-the-middle* | Hash encadeado + RSA-PSS, gatilhos de imutabilidade, assinatura só no servidor, TLS |
| **R**epudiation | Negar uma ação | Trilha assinada de logins, alterações, acessos negados e pedidos de recuperação |
| **I**nformation disclosure | *Sniffing*, enumeração de usuários, vazamento da base | TLS + HSTS, respostas genéricas com tempo equalizado, e-mail cifrado, hash adaptativo |
| **D**enial of service | Hash de entradas gigantes, inundação, bloqueio proposital de contas | Senha de no máximo 64 caracteres, rate limit em duas camadas, bloqueio temporário |
| **E**levation of privilege | Contornar o controle de acesso | RBAC no servidor, negação por padrão, papel lido do banco a cada requisição |

## 3. A solução

O SealAuth é um serviço web de autenticação (API e interface) com dez controles de segurança, chamados de itens de escopo:

| ID | Controle | Implementação |
|---|---|---|
| E01 | Política de senhas | 8 a 64 caracteres, 4 classes, sem repetições longas, lista de senhas comuns (comparada também sem símbolos), sem conter nome de usuário ou e-mail. Validada no cliente e no servidor |
| E02 | Hash com salt | Argon2id (64 MiB, t=3, p=4), salt de 16 bytes, formato PHC |
| E03 | Proteção contra força bruta | Rate limit no proxy (10/min por IP) e na API (7/min por IP e por usuário); bloqueio da conta por 15 min na 5ª falha; tempo de resposta equalizado |
| E04 | Detecção de comportamento suspeito | IDS: conta suspeita, força bruta, enumeração, *credential stuffing* (bloqueio do IP por 30 min), excesso de requisições, token forjado |
| E05 | Sessão segura | JWT RS256 de 15 min em memória; refresh token rotativo em cookie `HttpOnly`/`Secure`/`SameSite=Strict`, com detecção de reuso |
| E06 | Controle de acesso (RBAC) | Papéis `usuario`, `analista` e `admin`; negação por padrão; 403 auditado |
| E07 | Auditoria à prova de adulteração | SHA-256 encadeado + RSA-PSS por registro; gatilhos contra `UPDATE`, `DELETE` e `TRUNCATE`, inclusive para o superusuário |
| E08 | Comunicação cifrada | Nginx com TLS 1.2/1.3 (ECDHE + AEAD), HSTS, CSP; HTTP redireciona para HTTPS; portas só em `127.0.0.1` |
| E09 | Recuperação de senha | Resposta genérica; token de 256 bits, uso único, 30 min, só o hash guardado; rate limit; sessões revogadas após a troca |
| E10 | Validação de entradas | Esquemas Pydantic (nome de usuário e e-mail com formato e tamanho); consultas parametrizadas; *escaping* no React; CSP |

**Prevenção, detecção, análise e resposta**, como pede a proposta:

| Etapa | No SealAuth |
|---|---|
| Prevenção | E01, E02, E05, E06, E08, E09, E10 |
| Detecção | IDS (E04), rate limit (E03), trilha de auditoria (E07) |
| Análise | Painel de alertas e de logs; verificação de integridade da trilha e dos alertas |
| Resposta | Bloqueio automático de conta (15 min) e de IP (30 min); revogação de sessões; desbloqueio manual pelo administrador |

## 4. Arquitetura e tecnologias

```mermaid
flowchart LR
    U[Usuário / navegador] -- "HTTPS (TLS 1.2/1.3)" --> P["Proxy Nginx<br/>TLS, HSTS, CSP, rate limit<br/>127.0.0.1:80/443/8443"]
    subgraph rede["Rede Docker app-network (sem portas publicadas)"]
        P -- HTTP --> F[Frontend React]
        P -- "HTTP + X-Forwarded-For" --> A["API FastAPI<br/>RBAC, IDS/IPS, auditoria"]
        A -- "SQL (usuário restrito)" --> B[PgBouncer] --> D[(PostgreSQL 15)]
        A -- RESP --> R[(Redis 7)]
    end
    A -- "SMTP + STARTTLS" --> S[Servidor SMTP]
```

O princípio orientador é a **defesa em profundidade**: rede e transporte (proxy TLS, segmentação), borda (rate limit, firewall de IP), aplicação (política de senhas, bloqueio, IDS, sessão, RBAC) e dados (Argon2id, trilha imutável, e-mail cifrado).

| Camada | Tecnologias |
|---|---|
| Borda | Nginx 1.27 |
| Backend | Python 3.13, FastAPI, Pydantic 2, SQLAlchemy 2, argon2-cffi, PyJWT, cryptography, redis-py |
| Frontend | React 19, TypeScript, Vite, Tailwind CSS, React Router |
| Dados | PostgreSQL 15 (via PgBouncer), Redis 7 com AOF |
| Infraestrutura | Docker Compose, Make |
| Testes e qualidade | pytest, fakeredis, pytest-cov, Vitest, Testing Library, Playwright, tcpdump/TShark, Ruff, ESLint |

### Estrutura do repositório

```
SealAuth/
├── docker-compose.yml        # serviços, rede app-network e proxy
├── Makefile                  # atalhos (make up, make logs, make test-e2e)
├── .env.template             # modelo das variáveis de ambiente
├── proxy/
│   └── default.conf.template # Nginx: TLS, HSTS, CSP, rate limit e redirecionamento HTTP
├── keys/                     # chaves e certificado, gerados localmente, fora do git
├── tests/                    # T01–T15 (unit, integration), segurança E2E e frontend
└── src/
    ├── backend/
    │   ├── main.py             # app FastAPI, CORS, firewall global
    │   ├── controllers/        # rotas: auth, usuarios, alertas, bloqueios, logs
    │   ├── schemas/            # DTOs Pydantic, política de senha, formato de nome e e-mail
    │   ├── database/           # entidades SQLAlchemy, init.sql, protecoes.sql
    │   ├── scripts/            # gerar_chaves.py e seed.py (administrador inicial)
    │   ├── seguranca.py        # Argon2id, hash fictício, JWT, usuário autenticado
    │   ├── controle_acesso.py  # RBAC e auditoria do 403
    │   ├── auditoria.py        # trilha encadeada e assinada
    │   ├── deteccao.py         # IDS/IPS, alertas assinados e firewall de IP
    │   ├── cripto.py           # AES-GCM, HMAC, RSA-PSS
    │   ├── redis_cliente.py    # sessões de refresh, rate limit, tokens de e-mail
    │   └── email_service.py    # envio de e-mails (STARTTLS com certificado validado)
    └── frontend/               # telas, serviços da API, rotas e componentes
```

## 5. Metodologia de desenvolvimento

1. **Modelagem de ameaças** a partir do OWASP Top 10, do ASVS e dos *cheat sheets* da OWASP, organizada com STRIDE.
2. **Requisitos verificáveis:** cada ameaça virou um item de escopo (E01–E10).
3. **Implementação incremental** em *branches* integradas à `develop` por *pull request*, usando apenas bibliotecas criptográficas consolidadas.
4. **Testes em quatro níveis:** unitários, integração, frontend e segurança de ponta a ponta.
5. **Testes de mutação:** cada controle foi deliberadamente quebrado para confirmar que o teste correspondente reprova.
6. **Análise de resultados e revisão de código**, que levantaram as limitações da v1.0.
7. **Correção e regressão (v2.0):** as falhas de maior risco foram corrigidas, cada correção ganhou um teste, e todas as suítes foram executadas de novo.

## 6. Demonstração prática: cenários de teste

Todos os testes rodam **somente no ambiente próprio** (stack local em Docker), como exige a proposta. Suba o projeto pela [Parte II](#parte-ii-como-executar) e use o Swagger em https://localhost:8443/docs ou a interface em https://localhost.

| # | Cenário (ameaça) | Como reproduzir | Resultado esperado |
|---|---|---|---|
| 1 | Senha fraca ou previsível (dicionário) | Cadastrar com `Senha@123` ou com uma senha que contenha o nome de usuário | `422` com a mensagem da política |
| 2 | Força bruta contra uma conta | Errar a senha 5 vezes seguidas para a mesma conta | 5ª falha bloqueia por 15 min; a 6ª tentativa recebe `423`; alertas `conta_suspeita` e `forca_bruta` |
| 3 | Automação de tentativas | **Em rajada**, enviar uns 10 logins seguidos; **espaçado**, enviar 8 logins em 1 minuto (um a cada ~7 s) | Rajada: o proxy responde `429` a partir da 7ª requisição, antes de chegar à API. Espaçado: a API responde `429` na 8ª e registra o alerta `excesso_requisicoes`. Ambos com `Retry-After: 60` |
| 4 | *Credential stuffing* | Falhar o login com 10 nomes de usuário diferentes a partir do mesmo IP, em 2 a 5 minutos (no máximo 7 por minuto, para não esbarrar no rate limit) | Na 10ª conta distinta, o IP é bloqueado por 30 min (`403` em qualquer rota) e o alerta `credential_stuffing` é registrado |
| 5 | Enumeração de usuários | Comparar o login de um usuário inexistente com o de uma senha errada | Mesmo `401`, mesmo corpo e mesmo tempo de resposta (diferença de cerca de 1,5 ms) |
| 6 | SQL injection | Login com usuário `' OR '1'='1' --` | `401`: a consulta parametrizada não é contornada |
| 7 | Escalonamento de privilégio | Logado como `usuario`, chamar `GET /usuarios` ou ver o perfil de outra pessoa | `403`, e evento `acesso_negado` na trilha |
| 8 | Interceptação do tráfego | `make test-e2e` (teste SEC-2) ou capturar com o Wireshark | A senha não aparece na captura; só o handshake TLS |
| 9 | Adulteração da trilha | Ver o roteiro abaixo | O banco recusa a alteração; se o gatilho for desligado à força, `GET /logs-auditoria/verificar` aponta o registro adulterado |
| 10 | Alerta forjado | `POST /alertas` com `hash_atual`/`assinatura` no corpo | `422`; `GET /alertas/verificar` confirma a integridade dos alertas |

> **Atenção ao cenário 4 no Docker Desktop:** todas as requisições do seu computador chegam com o mesmo IP (o gateway da rede Docker), então o bloqueio vale para você também, inclusive para o admin e o Swagger, por 30 minutos. Para liberar na hora, use os comandos de [destravar](#contas-de-teste-somente-desenvolvimento) (`DELETE FROM "BLOQUEIOS_IP"`).

**Roteiro do cenário 9** (apenas em banco de teste: a trilha fica com o registro adulterado):

```bash
# 1. O banco recusa a alteração, mesmo para o superusuário
echo 'UPDATE "LOGS_AUDITORIA" SET evento = '"'"'adulterado'"'"' WHERE id = 1;' \
  | docker exec -i seal_banco sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
#    -> ERROR: tabela somente insercao

# 2. Um invasor com a credencial de superusuário desliga o gatilho e adultera
docker exec -i seal_banco sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"' <<'SQL'
BEGIN;
ALTER TABLE "LOGS_AUDITORIA" DISABLE TRIGGER logs_imutaveis;
UPDATE "LOGS_AUDITORIA" SET evento = 'adulterado' WHERE id = (SELECT max(id) FROM "LOGS_AUDITORIA");
ALTER TABLE "LOGS_AUDITORIA" ENABLE TRIGGER logs_imutaveis;
COMMIT;
SQL

# 3. Logado como admin ou analista: GET /logs-auditoria/verificar
#    -> {"integra": false, "quebra": {"id": ..., "motivo": "hash_divergente"}}
```

> No PowerShell, envie o SQL com uma *here-string*: `@' ... '@ | docker exec -i seal_banco sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'`. Passar o SQL como argumento quebra as aspas.

Para **contas de teste prontas** (sem cadastro nem e-mail) e para **destravar** bloqueios durante a demonstração, veja [Contas de teste](#contas-de-teste-somente-desenvolvimento).

## 7. Resultados

| Suíte | Resultado |
|---|---|
| T01–T15: unitários e integração (Argon2id, política de senhas, bloqueio, tempo do login, recuperação, refresh token, RBAC, cookies, auditoria, alertas, robustez) | **90 de 90** aprovados |
| Suíte da equipe (`src/backend/tests`: criptografia, trilha, JWT, IDS, validação) | **186 de 186** aprovados (contêiner Linux) |
| Frontend: Vitest (tela de login) e Playwright (fluxo no Chromium) | **6 de 6** e **3 de 3** |
| Segurança E2E contra a stack real (SQL injection, tráfego, TLS, portas, imutabilidade) | **26 de 26** (a variante com TShark é pulada sem o Wireshark) |
| Testes de mutação (cada correção desfeita uma a uma) | **13 de 13** detectadas |
| Cobertura dos 6 módulos centrais (suíte T01–T15) | **72,7%** das linhas, **50,0%** dos ramos |

Destaques da v2.0 em relação à v1.0:

- a senha deixou de trafegar em claro: o teste SEC-2, que reprovava, agora passa;
- a porta do banco (5433) e as portas internas deixaram de ser expostas;
- a credencial padrão do administrador, que estava no código, deixou de existir;
- a enumeração de contas pelo tempo de resposta caiu de cerca de 40 ms para cerca de 1,5 ms;
- a trilha e os alertas não podem mais ser esvaziados, alterados ou forjados pelas rotas da API;
- a lista de senhas proibidas, que nunca disparava, foi corrigida.

## 8. Limitações e melhorias futuras

**Limitações conhecidas:**

- Conta bloqueada (`423`) e pendente (`403`) ainda revelam que a conta existe; o tempo de resposta foi equalizado, mas o status não, por usabilidade.
- Quem sabe o nome de usuário pode manter a conta da vítima bloqueada, repetindo 5 erros a cada 15 minutos.
- As regras do IDS contam por IP: ataques distribuídos por muitos IPs não as disparam. No Docker Desktop, todos os clientes locais aparecem com o IP do gateway da rede Docker.
- O access token não é revogável antes de expirar (até 15 minutos).
- Uma única chave RSA assina tokens, trilha e alertas, sem rotação.
- A trilha não tem âncora externa: o superusuário do banco pode desligar os gatilhos (cenário 9). A adulteração é detectada, mas uma remoção completa da tabela não seria.
- Configuração de desenvolvimento: certificado autoassinado, HSTS curto e CSP com `'unsafe-inline'` (exigido pelo servidor do Vite).

**Melhorias futuras:** autenticação multifator (TOTP e WebAuthn/*passkeys*); verificação de senhas vazadas (*Have I Been Pwned*); separação e rotação de chaves; âncora externa da trilha e exportação para um SIEM; bloqueio progressivo ou CAPTCHA no lugar do bloqueio fixo; lista de revogação de JWT; integração contínua com testes de carga e OWASP ZAP; alta disponibilidade.

## 9. Conclusão

O SealAuth aplica defesa em profundidade a um problema real (a autenticação centralizada) e cobre prevenção, detecção, análise e resposta: Argon2id, TLS com HSTS, rate limit em duas camadas, bloqueio de conta, IDS com resposta automática, RBAC com negação por padrão e uma trilha de auditoria encadeada e assinada. Os testes automatizados comprovam cada controle e reprovam quando o controle é removido. A comparação entre as versões mostra que decisões de infraestrutura, como onde terminar o TLS e quais portas expor, pesam tanto quanto os algoritmos: na v1.0, a senha protegida pelo Argon2id em repouso ainda trafegava em claro na rede.

## 10. Referências

- NIST SP 800-63B: *Digital Identity Guidelines: Authentication* (2017) e rev. 4 (2025).
- NIST *Cybersecurity Framework* 2.0 (2024).
- OWASP Top 10:2021; OWASP ASVS 4.0.3; OWASP *Cheat Sheet Series* (Authentication, Password Storage, Session Management, Credential Stuffing Prevention).
- RFC 9106 (Argon2), RFC 8446 (TLS 1.3), RFC 5246 (TLS 1.2), RFC 8996 (descontinuação do TLS 1.0/1.1), RFC 6797 (HSTS), RFC 8725 (boas práticas de JWT), RFC 8017 (RSA-PSS), RFC 6238 (TOTP).
- NIST SP 800-38D (AES-GCM); Mozilla *Server Side TLS*.
- Verizon, *Data Breach Investigations Report* 2025.
- Lei nº 13.709/2018 (LGPD); ISO/IEC 27002:2022.
- Stallings e Brown, *Segurança de Computadores: Princípios e Práticas*, 2. ed.; Shostack, *Threat Modeling: Designing for Security*.

---

# Parte II: como executar

## Pré-requisitos

| Ferramenta | Versão recomendada | Para quê |
|---|---|---|
| [Docker Engine / Docker Desktop](https://docs.docker.com/get-docker/) | 24+ com **Compose v2** (`docker compose`) | Roda todo o projeto |
| Git | qualquer versão recente | Clonar o repositório |
| Python | 3.13+ | Gerar as chaves e rodar os testes |
| Make | qualquer versão | Atalhos (opcional; sem ele, use os comandos `docker compose` indicados) |
| Node.js | 22+ | Só para os testes de frontend e para editar o frontend |

> Windows: use PowerShell, Git Bash ou WSL2.

| Serviço | URL |
|---|---|
| Aplicação | https://localhost |
| API e documentação (Swagger) | https://localhost:8443/docs |
| HTTP | http://localhost (só redireciona para HTTPS) |
| PostgreSQL, PgBouncer, Redis | apenas na rede interna do Docker |

Só o proxy publica portas (80, 443 e 8443), e apenas em `127.0.0.1`.

## Instalação

### 1. Clonar

```bash
git clone https://github.com/yoRitayo/SealAuth.git
cd SealAuth
```

### 2. Variáveis de ambiente

```bash
cp .env.template .env
```

O `.env` está no `.gitignore`: **nunca o commite**. Troque os valores de exemplo do banco:

| Variável | O que colocar |
|---|---|
| `BANCO_NOME` | Nome do banco, ex.: `seal_postgres` |
| `BANCO_USUARIO` | Usuário **administrador** do banco, ex.: `guardiao_app` (cria as tabelas e aplica as proteções) |
| `BANCO_SENHA` | Senha forte: `openssl rand -hex 24` |
| `BANCO_APP_USUARIO` | Usuário **restrito** usado pela API, ex.: `seal_app` |
| `BANCO_APP_SENHA` | Senha forte: `openssl rand -hex 24` |
| `ADMIN_SENHA_INICIAL` | Opcional. Vazia: o admin inicial recebe uma senha aleatória, exibida uma única vez no log |
| `HSTS_MAX_AGE` | `300` em desenvolvimento; `31536000` em produção |

Os demais valores já funcionam em desenvolvimento. `SMTP_*` pode ficar vazio: os links de e-mail vão para o log.

### 3. Chaves criptográficas e certificado TLS

```bash
pip install cryptography
python src/backend/scripts/gerar_chaves.py
```

Cria em `keys/` as chaves AES e HMAC, o par RSA-3072 e o certificado autoassinado do proxy (`cert.pem`/`cert.key`). O script não sobrescreve chaves existentes. Com `--forcar` ele gera chaves novas, mas **os e-mails cifrados e os logs assinados deixam de ser legíveis e verificáveis**: use apenas em banco vazio.

### 4. Subir

```bash
make up          # ou: docker compose up -d --build
make logs        # aguarde "Application startup complete"
```

Se o `docker compose up --build` pedir `--allow=fs.read=...` (acontece com o *bake* do Buildx), construa as imagens separadamente:

```bash
docker build -t sealauth-backend src/backend
docker build -t sealauth-frontend src/frontend
docker compose up -d --no-build
```

O certificado de desenvolvimento é **autoassinado**. Abra https://localhost:8443/docs **e** https://localhost e aceite o aviso nas duas: são portas diferentes, e sem aceitar a da API o frontend não consegue chamá-la.

> Os contêineres não montam o código como volume: depois de editar o código, rode `make up` de novo.

## Primeiro acesso

1. **Administrador inicial.** Com o banco vazio, a API cria o usuário `admin`. Sem `ADMIN_SENHA_INICIAL`, a senha é aleatória (24 caracteres) e aparece uma única vez no log (`make logs`, procure "Administrador inicial criado"). Troque-a em "Meu perfil".
2. **Conta comum:** https://localhost/registrar. O nome de usuário aceita de 3 a 32 caracteres (letras sem acento, dígitos, `.`, `_` e `-`).
3. A conta nasce **pendente**. Sem SMTP, o link de ativação aparece em `make logs` (procure `ativar-conta?token=`).
4. Todo cadastro novo recebe o papel `usuario`; o administrador muda o papel na aba "Usuários".

| Papel | Acesso |
|---|---|
| `admin` | Usuários (bloquear, desbloquear, mudar papel, excluir), alertas (criar e verificar), bloqueios de IP, logs |
| `analista` | Alertas e logs, somente leitura |
| `usuario` | Apenas o próprio perfil (nome de usuário e senha) |

### Contas de teste (somente desenvolvimento)

Cria contas já ativas, com hash Argon2id e registro na trilha, sem cadastro nem e-mail:

```bash
docker exec -i seal_backend python - <<'PY'
from datetime import UTC, datetime
from uuid import uuid4
import auditoria  # liga o índice do e-mail e a trilha de auditoria
from database.database import SessaoLocal
from database.entidades import Usuario
from seguranca import gerar_hash_senha

SENHA = "Fluxo#Demo2026x"
CONTAS = [("teste_usuario", "usuario"), ("teste_analista", "analista"), ("teste_admin", "admin")]
db = SessaoLocal()
for nome, papel in CONTAS:
    if db.query(Usuario).filter(Usuario.nome_usuario == nome).first():
        print(f"ja existe: {nome}"); continue
    db.add(Usuario(id=uuid4(), nome_usuario=nome, email=f"{nome}@exemplo.com",
        senha=gerar_hash_senha(SENHA), papel=papel, status="ativo",
        falhas_consecutivas=0, bloqueado_ate=None, criado_em=datetime.now(UTC)))
    print(f"criado: {nome} ({papel})")
db.commit(); db.close()
PY
```

> No PowerShell, troque `<<'PY' ... PY` por `@' ... '@ | docker exec -i seal_backend python -`.

**Destravar durante os testes** (contas bloqueadas, bloqueios de IP e rate limit da API):

```bash
docker exec -i seal_banco sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"' <<'SQL'
UPDATE "USUARIOS" SET status = 'ativo', falhas_consecutivas = 0, bloqueado_ate = NULL WHERE status = 'bloqueado';
DELETE FROM "BLOQUEIOS_IP";
SQL
docker exec seal_redis sh -c 'redis-cli --scan --pattern "rl:*" | xargs -r redis-cli del'
```

O limite do proxy (Nginx) zera sozinho em 1 minuto.

## Testes automatizados

```bash
# T01–T15 (não precisam da stack)
python -m pytest tests/unit tests/integration -q

# Suíte da equipe
cd src/backend && python -m pytest tests -q && cd ../..

# Segurança E2E (precisam da stack no ar; gravam tentativas no banco)
SEALAUTH_E2E=1 python -m pytest tests/security -v -rs        # PowerShell: $env:SEALAUTH_E2E = "1"

# Frontend
cd tests/frontend && npm ci && npx vitest run && npx playwright install chromium && npx playwright test
```

Detalhes dos testes de segurança, inclusive a captura do tráfego com TShark ou tcpdump, estão em [`tests/security/README.md`](tests/security/README.md).

## Comandos úteis

| Comando | O que faz |
|---|---|
| `make up` | Sobe (e reconstrói) tudo |
| `make down` | Derruba os contêineres, mantendo os dados (`docker compose down -v` apaga banco e Redis) |
| `make ps` | Status dos contêineres |
| `make logs` | Logs do backend (inclui os links de e-mail em dev) |
| `make shell-backend` / `shell-db` / `shell-redis` / `shell-frontend` | Terminal dentro do contêiner |
| `make psql` | Cliente SQL no banco |
| `make redis-cli` | Cliente do Redis |
| `make test` | Suíte da equipe dentro do contêiner |
| `make test-unit` / `make test-integration` | T01–T15 no host |
| `make test-e2e` | Testes de segurança E2E contra a stack no ar |
| `make help` | Lista todos os alvos |

> Os contêineres usam `restart: always`: se você não derrubar a stack, ela volta a subir com o Docker e ocupa as portas 80, 443 e 8443.

## Modo desenvolvimento x produção

A configuração padrão é de **desenvolvimento** (frontend com `yarn dev`, certificado autoassinado, HSTS curto). Para produção:

1. **`.env` de produção:** `AMBIENTE_PYTHON=production` (exige SMTP), `VITE_AMBIENTE_NODE=production`, `FRONTEND_URL` com o domínio público, `HSTS_MAX_AGE=31536000`, `SMTP_*` de um servidor real e senhas de banco fortes e únicas.
2. **Chaves novas** geradas no servidor (passo 3), com backup seguro de `keys/`.
3. **Certificado válido** (ex.: Let's Encrypt) em `keys/cert.pem` e `keys/cert.key`; ajuste `VITE_API_URL` no `docker-compose.yml`.
4. **Rede:** troque o bind do serviço `proxy` de `127.0.0.1` para o IP público e libere no firewall apenas 80 e 443 (e 8443, se a API ficar em outra porta).
5. **Imagens de produção:** `--workers 2` (ou mais) no `CMD` do backend; frontend com `yarn build` servido como estático; remova `'unsafe-inline'` do `script-src` da CSP em `proxy/default.conf.template`.
6. Anote a senha do administrador inicial (ou defina `ADMIN_SENHA_INICIAL` só na primeira subida) e troque-a no primeiro acesso.

### Notas de segurança para quem for mexer no código

- A trilha de auditoria e os alertas são **imutáveis por design**: gatilhos recusam `UPDATE`, `DELETE` e `TRUNCATE`. Não há (nem deve haver) rota para editá-los.
- Hash e assinatura dos alertas são calculados **só pelo servidor**. Alertas criados antes da v2.0 aparecem em `GET /alertas/verificar` como `legados`.
- A API conecta ao banco com um usuário **restrito**; só o usuário administrador do banco altera o esquema.
- `init.sql` roda uma única vez, na criação do volume; `protecoes.sql` roda a cada início da API.
- A API só aceita `X-Forwarded-For` vindo do proxy (IP fixo `172.28.10.10`), e o proxy sobrescreve o cabeçalho.
- Limites: login com 10/min por IP no proxy e 7/min por IP e por usuário na API; recuperação de senha e reenvio de ativação com 5/min por IP no proxy e 5/min por IP e por e-mail na API.
- Fora de `ENV=development`, a API **recusa** enviar e-mail sem `SMTP_HOST`, em vez de gravar tokens no log.

## Solução de problemas

### 1. "Sua conexão não é particular", ou o frontend não consegue chamar a API

O certificado de desenvolvimento é autoassinado. Aceite o aviso em https://localhost **e** em https://localhost:8443/docs. Se o proxy nem sobe, confira se `keys/cert.pem` e `keys/cert.key` existem (passo 3).

### 2. A API não sobe: `password authentication failed` ou `role "seal_app" does not exist`

`BANCO_USUARIO`, `BANCO_SENHA` ou `BANCO_APP_SENHA` mudaram **depois** da primeira subida. Os usuários do banco só são criados na criação do volume. Volte o `.env` aos valores originais ou recrie o banco (**apaga os dados**): `docker compose down -v` e `make up`.

### 3. O login funciona, mas a sessão cai ao recarregar a página

O cookie do refresh token é `Secure` e só trafega em HTTPS. Acesse sempre por https://localhost.

### 4. A API cai ao subir com `Chave ... não encontrada`

A pasta `keys/` está vazia. Gere as chaves (passo 3) e rode `make up`.

### 5. Erro de CORS ou "não foi possível conectar ao servidor"

Confira a API em https://localhost:8443/docs (aceite o certificado). `FRONTEND_URL` precisa ser exatamente `https://localhost`, sem barra no fim; `127.0.0.1` e `localhost` são origens diferentes. Depois de mudar o `.env`, rode `make up`.

### 6. A conta não ativa: o e-mail nunca chega

Sem `SMTP_HOST`, o link fica nos logs (`make logs`, procure `ativar-conta?token=`). O token expira em `ATIVACAO_TOKEN_TTL_HORAS`; peça outro em `POST /auth/reenviar-ativacao`.

### 7. "Muitas tentativas" ou conta bloqueada nos testes

São as proteções funcionando (cenários 2 a 4). No Docker Desktop, todas as requisições do seu computador chegam com o mesmo IP, então os limites por IP valem para todos os testes juntos. Use os comandos de [destravar](#contas-de-teste-somente-desenvolvimento).

### 8. Porta já em uso (`80`, `443` ou `8443`)

Pare o outro programa ou troque o lado esquerdo do mapeamento do serviço `proxy` no `docker-compose.yml` (ex.: `"127.0.0.1:8444:8443"`). Se mudar a porta da API, ajuste `VITE_API_URL` e o `connect-src` da CSP no `proxy/default.conf.template`.

### 9. Mudei o código e nada mudou

Rode `make up` para reconstruir as imagens. Se persistir: `docker compose build --no-cache backend frontend && make up`.

### 10. Alterei o `init.sql` e o banco não reflete

O `init.sql` só roda na criação do volume. Em desenvolvimento, `docker compose down -v && make up` (**apaga os dados**).

### 11. Erros de permissão em `keys/` no Linux

As chaves privadas são gravadas com permissão `600`. Ajuste o dono da pasta para o seu usuário; não use `chmod 777`.
