# Testes de segurança (E2E)

Testes que atacam a stack **de verdade** (proxy TLS, API, PostgreSQL e Redis), sem dublês. Por isso ficam desligados por padrão e só rodam com `SEALAUTH_E2E=1`.

| ID | Arquivo | O que verifica | Resultado esperado |
|---|---|---|---|
| ID | Arquivo | Testes | O que verifica |
|---|---|---|---|
| SEC-1 | `test_injecao_sql.py` | 1 | Login com `' OR '1'='1' --` no usuário recebe 401: a consulta parametrizada não é contornada |
| SEC-2a | `test_seguranca_trafego.py` | 1 | A senha não aparece no tráfego capturado com o **TShark** no loopback |
| SEC-2b | `test_seguranca_trafego.py` | 1 | O mesmo, capturando com **tcpdump** num contêiner que entra na rede do proxy; confere também que o handshake TLS está na captura |
| SEC-3 | `test_tls_rede.py` | 12 | TLS 1.2 e 1.3 aceitos (o 1.2 só com ECDHE e cifra AEAD) e TLS 1.0 e 1.1 recusados, nas portas 443 e 8443; HTTP 301 para HTTPS; HSTS, CSP, `X-Frame-Options` e `nosniff` no frontend e na API; versão do Nginx oculta; Swagger acessível atrás do proxy |
| SEC-4 | `test_tls_rede.py` | 6 | Portas antigas (8001, 3006, 5433) fechadas; o proxy não escuta no IP da rede local; o login `admin` / `Admin@123` recebe 401 |
| SEC-5 | `test_tls_rede.py` | 6 | Nem o superusuário do banco consegue `TRUNCATE`, `DELETE` ou `UPDATE` na trilha de auditoria e nos alertas |

**Última execução (v2.0, Windows 11 com Docker Desktop):** 26 aprovados e 1 pulado. O pulado é o SEC-2a, porque o TShark não estava instalado; a mesma verificação passou pelo SEC-2b. Na versão 1.0, sem o proxy TLS, o SEC-2 **reprovava**: a senha aparecia em texto legível no `POST /auth/login`.

Os testes SEC-3 a SEC-5 verificam a stack local nas portas fixas do `docker-compose.yml` (`127.0.0.1`, 80, 443 e 8443) e nos contêineres `seal_proxy` e `seal_banco`. Eles não seguem o `SEALAUTH_API_URL`.

## Atenção

- **Use só um ambiente de desenvolvimento ou descartável, nunca produção.** Cada execução faz login na API e grava tentativas no banco. O SEC-5 tenta alterar as tabelas de log como superusuário; as tentativas são recusadas e nada é gravado.
- **O SEC-4 erra a senha da conta `admin` a cada execução.** Como o contador de falhas só zera num login bem-sucedido, 5 execuções seguidas sem um login do admin no meio bloqueiam essa conta por 15 minutos. Para liberar, entre com o admin depois que o bloqueio expirar ou use os comandos de destravar do [README principal](../../README.md#contas-de-teste-somente-desenvolvimento).
- **Rate limit:** 10 logins por minuto por IP no proxy e 7 por minuto na API. Se aparecer HTTP 429, espere 1 minuto e rode de novo.
- **IDS:** as tentativas dos testes (com 3 a 4 nomes de usuário por execução) contam para as regras de detecção. Somadas a testes manuais, 10 usuários distintos com falha em 5 minutos bloqueiam o IP por 30 minutos. No Docker Desktop, o IP bloqueado é o mesmo para todos os clientes locais.

## Pré-requisitos

1. A stack no ar: `make up` (o proxy publica https://localhost e https://localhost:8443).
2. Python 3.11 ou superior (o projeto usa 3.13) com as dependências do backend, que já incluem o pytest, porque o `tests/conftest.py` importa o backend:
   ```
   pip install -r src/backend/requirements.txt
   ```
3. SEC-2b e SEC-5: o `docker` no PATH, com os contêineres `seal_proxy` e `seal_banco` rodando. O SEC-2b baixa a imagem `alpine:3.20` e instala o `tcpdump` dentro dela a cada execução (precisa de internet).
4. Só para o SEC-2a: o TShark, que vem com o Wireshark.
   - **Windows:** Wireshark com o **Npcap**, marcando o suporte a loopback na instalação.
   - **Linux:** `sudo apt install tshark` e permissão de captura (`sudo usermod -aG wireshark $USER`, depois sair e entrar de novo na sessão).
   - **macOS:** `brew install --cask wireshark` (já inclui a permissão de captura).

Sem o TShark, o Docker, os contêineres ou a API no ar, o teste correspondente é **pulado**, e o motivo aparece com `-rs`. Pular não é aprovar: confira a lista de pulados no fim da execução.

## Como rodar

Na raiz do repositório:

**Windows (PowerShell)**
```powershell
$env:SEALAUTH_E2E = "1"
python -m pytest tests/security -v -rs
```

**Linux ou macOS**
```bash
SEALAUTH_E2E=1 python -m pytest tests/security -v -rs
```

Ou `make test-e2e`.

## Variáveis opcionais

| Variável | Padrão | Para quê |
|---|---|---|
| `SEALAUTH_API_URL` | `https://localhost:8443` | Endereço da API usado pelo SEC-1, pelo SEC-2 e pelo login do SEC-4. O SEC-2 exige uma API nesta máquina. Com uma API em `http://` (como na v1.0), o SEC-2 reprova, mostrando a senha em claro |
| `SEALAUTH_PROXY_CONTAINER` | `seal_proxy` | Contêiner em cuja rede o SEC-2b captura |
| `SEALAUTH_DB_CONTAINER` | `seal_banco` | Contêiner do PostgreSQL usado pelo SEC-5 |
| `TSHARK_PATH` | `PATH` do sistema ou `C:\Program Files\Wireshark\tshark.exe` | Caminho do `tshark`, se ele estiver em outro lugar |
| `TSHARK_INTERFACE` | Detectada pelo nome "loopback" | Interface de captura, se a detecção falhar (ex.: `lo`) |

O certificado local é autoassinado: os testes desligam a verificação da cadeia porque avaliam o protocolo, as cifras e o sigilo do canal, não a autoridade certificadora.
