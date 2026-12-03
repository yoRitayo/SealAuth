import os
import shutil
import socket
import ssl
import subprocess
from http.client import HTTPConnection, HTTPSConnection
from urllib.parse import urlsplit

import pytest

# Testes contra a stack real (docker compose up), sem dublês.
pytestmark = pytest.mark.e2e

HOST = "127.0.0.1"
PORTA_FRONTEND = 443
PORTA_API = 8443
CONTAINER_BANCO = os.getenv("SEALAUTH_DB_CONTAINER", "seal_banco")


def _contexto(minimo=None, maximo=None):
    # Certificado autoassinado: aqui se avalia o protocolo e as cifras, não a cadeia
    contexto = ssl.create_default_context()
    contexto.check_hostname = False
    contexto.verify_mode = ssl.CERT_NONE
    if minimo:
        contexto.minimum_version = minimo
    if maximo:
        contexto.maximum_version = maximo
    return contexto


def _handshake(porta, versao):
    contexto = _contexto(versao, versao)
    # SECLEVEL=0: o cliente aceita oferecer TLS 1.0/1.1; assim quem recusa é o servidor
    contexto.set_ciphers("DEFAULT:@SECLEVEL=0")
    with (
        socket.create_connection((HOST, porta), timeout=5) as bruto,
        contexto.wrap_socket(bruto, server_hostname="localhost") as tls,
    ):
        return tls.version(), tls.cipher()


def _get(porta, caminho="/", https=True):
    if https:
        conexao = HTTPSConnection(HOST, porta, timeout=10, context=_contexto())
    else:
        conexao = HTTPConnection(HOST, porta, timeout=10)
    conexao.request("GET", caminho, headers={"Host": "localhost"})
    resposta = conexao.getresponse()
    resposta.read()
    conexao.close()
    return resposta


@pytest.fixture(scope="module", autouse=True)
def stack_no_ar():
    try:
        socket.create_connection((HOST, PORTA_API), timeout=3).close()
    except OSError as erro:
        pytest.skip(f"Proxy TLS indisponível em {HOST}:{PORTA_API} ({erro}). Rode 'make up'.")


# =====================================================
# SEC-3 - TLS na borda (E08)
# Critério: só TLS 1.2 e 1.3; TLS 1.2 com ECDHE (forward secrecy); HTTP redireciona
# para HTTPS; HSTS e cabeçalhos de segurança presentes no frontend e na API.
# =====================================================
@pytest.mark.parametrize("porta", [PORTA_FRONTEND, PORTA_API])
@pytest.mark.parametrize(
    "versao", [ssl.TLSVersion.TLSv1_2, ssl.TLSVersion.TLSv1_3]
)
def test_sec3_tls_moderno_e_aceito(porta, versao):
    negociada, cifra = _handshake(porta, versao)
    assert negociada == {"TLSv1_2": "TLSv1.2", "TLSv1_3": "TLSv1.3"}[versao.name]
    if versao is ssl.TLSVersion.TLSv1_2:
        assert cifra[0].startswith("ECDHE-"), f"TLS 1.2 sem forward secrecy: {cifra}"
        assert "GCM" in cifra[0] or "CHACHA20" in cifra[0], f"Cifra não AEAD: {cifra}"


@pytest.mark.parametrize("porta", [PORTA_FRONTEND, PORTA_API])
@pytest.mark.parametrize(
    "versao", [ssl.TLSVersion.TLSv1, ssl.TLSVersion.TLSv1_1]
)
def test_sec3_tls_obsoleto_e_recusado(porta, versao):
    with pytest.raises(ssl.SSLError):
        _handshake(porta, versao)


def test_sec3_http_redireciona_para_https():
    resposta = _get(80, "/login", https=False)
    assert resposta.status == 301
    assert resposta.getheader("Location") == "https://localhost/login"


@pytest.mark.parametrize("porta, caminho", [(PORTA_FRONTEND, "/"), (PORTA_API, "/auth/login")])
def test_sec3_cabecalhos_de_seguranca(porta, caminho):
    resposta = _get(porta, caminho)
    hsts = resposta.getheader("Strict-Transport-Security") or ""
    assert hsts.startswith("max-age="), "HSTS ausente"
    assert int(hsts.split("=", 1)[1].split(";")[0]) > 0
    assert resposta.getheader("X-Content-Type-Options") == "nosniff"
    assert resposta.getheader("X-Frame-Options") == "DENY"
    csp = resposta.getheader("Content-Security-Policy") or ""
    assert "frame-ancestors 'none'" in csp
    assert "nginx/" not in (resposta.getheader("Server") or ""), "versão do Nginx exposta"


def test_sec3_api_enxerga_https():
    # Atrás do proxy, a API recebe X-Forwarded-Proto=https; o Swagger continua acessível
    resposta = _get(PORTA_API, "/docs")
    assert resposta.status == 200


# =====================================================
# SEC-4 - Superfície de rede e credencial padrão
# Critério: API (8001), frontend (3006) e PostgreSQL (5433) não ficam mais
# publicados; o proxy só escuta no loopback; o admin "Admin@123" não existe mais.
# =====================================================
@pytest.mark.parametrize("porta", [8001, 3006, 5433])
def test_sec4_portas_antigas_fechadas(porta):
    with pytest.raises(OSError):
        socket.create_connection((HOST, porta), timeout=2).close()


def _ip_da_rede_local():
    # Descobre o IP da interface de saída sem enviar pacotes (UDP não conecta de fato)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))  # TEST-NET-1, não roteável
            return s.getsockname()[0]
        except OSError:
            return None


@pytest.mark.parametrize("porta", [PORTA_FRONTEND, PORTA_API])
def test_sec4_proxy_nao_escuta_na_rede_local(porta):
    ip = _ip_da_rede_local()
    if not ip or ip.startswith("127."):
        pytest.skip("Sem interface de rede local para testar")
    with pytest.raises(OSError):
        socket.create_connection((ip, porta), timeout=2).close()


def test_sec4_senha_padrao_do_admin_nao_funciona(api_url):
    endereco = urlsplit(api_url)
    if endereco.scheme != "https":
        pytest.skip("Defina SEALAUTH_API_URL=https://localhost:8443")
    corpo = "username=admin&password=Admin%40123"
    conexao = HTTPSConnection(endereco.hostname, endereco.port, timeout=10, context=_contexto())
    conexao.request(
        "POST", "/auth/login", body=corpo,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    resposta = conexao.getresponse()
    resposta.read()
    assert resposta.status == 401


# =====================================================
# SEC-5 - Imutabilidade da trilha e dos alertas no banco real (E07)
# Critério: nem o superusuário do banco consegue TRUNCATE, UPDATE ou DELETE na
# trilha de auditoria e nos alertas (os gatilhos recusam).
# =====================================================
def _psql(sql):
    docker = shutil.which("docker")
    if docker is None:
        pytest.skip("Docker indisponível")
    estado = subprocess.run(
        [docker, "inspect", "-f", "{{.State.Running}}", CONTAINER_BANCO],
        capture_output=True,
        text=True,
        check=False,  # o código de saída é avaliado por quem chama
    )
    if estado.stdout.strip() != "true":
        # Pré-requisito do ambiente, não falha do sistema: aparece com o motivo em -rs
        pytest.skip(f"Contêiner {CONTAINER_BANCO} não está rodando")
    comando ='psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "$SQL"'
    return subprocess.run(
        [docker, "exec", "-e", f"SQL={sql}", CONTAINER_BANCO, "sh", "-c", comando],
        capture_output=True,
        text=True,
        check=False,  # o código de saída é avaliado por quem chama
    )


@pytest.mark.parametrize(
    "sql",
    [
        'TRUNCATE "LOGS_AUDITORIA"',
        'DELETE FROM "LOGS_AUDITORIA"',
        "UPDATE \"LOGS_AUDITORIA\" SET evento = 'adulterado'",
        'TRUNCATE "ALERTAS" CASCADE',
        'DELETE FROM "ALERTAS"',
        "UPDATE \"ALERTAS\" SET evento = 'adulterado'",
    ],
)
def test_sec5_superusuario_nao_altera_trilha_nem_alertas(sql):
    # O gatilho por linha só dispara se houver linha: um alerta de teste é inserido no
    # mesmo comando (uma única transação). Quando o gatilho recusa, tudo é desfeito e
    # nada fica gravado. A trilha já tem linhas desde o cadastro do admin inicial.
    if '"ALERTAS"' in sql:
        sql = (
            'INSERT INTO "ALERTAS" (evento, ip, jsonb, hash_anterior, hash_atual, '
            "assinatura, criado_em) VALUES ('teste_sec5', '127.0.0.1', '{}', '', 'x', "
            "'\\x00', now()); " + sql
        )
    resultado = _psql(sql)
    assert resultado.returncode != 0, f"O banco aceitou: {sql}"
    assert "somente insercao" in resultado.stderr, resultado.stderr
