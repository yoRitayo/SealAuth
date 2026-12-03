import os
import re
import shutil
import ssl
import subprocess
import tempfile
import time
from pathlib import Path
from urllib import request, parse, error
from urllib.parse import urlsplit
from uuid import uuid4

import pytest

# Precisa da API nesta máquina e do TShark; grava a tentativa no banco da API.
# Reprova enquanto a API rodar sem TLS: a senha aparece em texto legível no tráfego.
pytestmark = pytest.mark.e2e


TSHARK_WINDOWS = Path(r"C:\Program Files\Wireshark\tshark.exe")
LOCAIS = ("127.0.0.1", "localhost", "::1")


def localizar_tshark():
    # Ordem: variável TSHARK_PATH, PATH do sistema e instalação padrão do Windows
    for caminho in (os.getenv("TSHARK_PATH"), shutil.which("tshark"), str(TSHARK_WINDOWS)):
        if caminho and Path(caminho).exists():
            return caminho
    return None


def localizar_loopback(tshark):
    escolhida = os.getenv("TSHARK_INTERFACE")
    if escolhida:
        return escolhida

    resultado = subprocess.run(
        [tshark, "-D"],
        capture_output=True,
        text=True,
        check=True,
    )

    # Windows: \Device\NPF_Loopback; Linux: lo; macOS: lo0
    for linha in resultado.stdout.splitlines():
        if "loopback" in linha.lower():
            encontrado = re.match(r"^\s*\d+\.\s+(\S+)", linha)
            if encontrado:
                return encontrado.group(1)

    pytest.skip(
        "Interface de loopback nao encontrada no TShark "
        "(no Windows, instale o Npcap com suporte a loopback ou defina TSHARK_INTERFACE)."
    )


def test_senha_nao_deve_aparecer_no_trafego(api_url):
    endereco = urlsplit(api_url)
    if endereco.hostname not in LOCAIS:
        pytest.skip("A captura e feita no loopback: a API precisa estar nesta maquina.")

    tshark = localizar_tshark()
    if tshark is None:
        pytest.skip("TShark nao encontrado (instale o Wireshark ou defina TSHARK_PATH).")

    porta = endereco.port or (443 if endereco.scheme == "https" else 80)
    interface = localizar_loopback(tshark)
    # Senha única por execução: só conta o que este teste enviou
    senha = f"SenhaFicticiaT20_{uuid4().hex[:8]}"

    with tempfile.TemporaryDirectory() as pasta:
        captura = Path(pasta) / "t20.pcapng"

        # Captura a porta da API no loopback por 8 segundos
        processo = subprocess.Popen(
            [
                tshark,
                "-i", interface,
                "-f", f"tcp port {porta}",
                "-w", str(captura),
                "-a", "duration:8",
                "-q",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )

        try:
            # Dá tempo do TShark começar a capturar
            time.sleep(2)

            assert processo.poll() is None, (
                "TShark encerrou antes da requisicao: "
                f"{processo.stderr.read().decode(errors='replace')}"
            )

            dados = parse.urlencode({
                "username": "usuario_ficticio_t20",
                "password": senha,
            }).encode()

            requisicao = request.Request(
                f"{api_url}/auth/login",
                data=dados,
                method="POST",
            )

            # Com HTTPS e certificado autoassinado, a senha ainda precisa ser enviada para
            # o teste valer: aqui se avalia o sigilo do canal, não o certificado
            contexto = ssl._create_unverified_context() if endereco.scheme == "https" else None

            try:
                with request.urlopen(requisicao, timeout=5, context=contexto):
                    pass
            except error.HTTPError:
                pass  # o usuário não existe, então o 401 é esperado

            _, erros = processo.communicate(timeout=12)

        finally:
            if processo.poll() is None:
                processo.terminate()
                processo.wait(timeout=5)

        assert processo.returncode == 0, (
            f"Erro na captura: {erros.decode(errors='replace')}"
        )

        assert captura.exists() and captura.stat().st_size > 0, (
            "Nenhum arquivo de captura foi gerado."
        )

        resultado = subprocess.run(
            [
                tshark,
                "-r", str(captura),
                "-Y", f"tcp.dstport == {porta} && tcp.len > 0",
                "-T", "fields",
                "-e", "tcp.payload",
            ],
            capture_output=True,
            text=True,
            check=True,
        )

        # Junta os payloads TCP enviados para a API
        trafego = b"".join(
            bytes.fromhex(linha.strip().replace(":", ""))
            for linha in resultado.stdout.splitlines()
            if linha.strip()
        )

        assert trafego, "Nenhum dado enviado a API foi capturado."

        # Com HTTPS o pedido vai cifrado, então só dá para conferir o texto em HTTP
        if endereco.scheme == "http":
            assert b"POST /auth/login" in trafego, (
                "Requisicao de login nao capturada."
            )

        assert senha.encode() not in trafego, (
            "FALHA DE SEGURANCA T20: "
            "senha encontrada em texto legivel no trafego HTTP."
        )


# ------- SEC-2 (variante): captura com tcpdump na interface do proxy -------------
# Para máquinas sem o TShark/Npcap. Um contêiner descartável entra no namespace de rede
# do proxy TLS (--net container:seal_proxy) e grava, com o tcpdump, os pacotes que
# chegam à porta publicada da API: é o mesmo trecho de rede que o cliente atravessa.
CONTAINER_PROXY = os.getenv("SEALAUTH_PROXY_CONTAINER", "seal_proxy")


def _docker_disponivel():
    docker = shutil.which("docker")
    if docker is None:
        return None
    estado = subprocess.run(
        [docker, "inspect", "-f", "{{.State.Running}}", CONTAINER_PROXY],
        capture_output=True,
        text=True,
    )
    return docker if estado.stdout.strip() == "true" else None


def test_senha_nao_deve_aparecer_no_trafego_captura_docker(api_url):
    endereco = urlsplit(api_url)
    if endereco.hostname not in LOCAIS:
        pytest.skip("A captura usa o proxy desta máquina.")
    docker = _docker_disponivel()
    if docker is None:
        pytest.skip(f"Docker ou contêiner {CONTAINER_PROXY} indisponível.")

    porta = endereco.port or (443 if endereco.scheme == "https" else 80)
    senha = f"SenhaFicticiaSEC2_{uuid4().hex[:8]}"

    processo = subprocess.Popen(
        [
            docker, "run", "--rm", "-i",
            "--net", f"container:{CONTAINER_PROXY}",
            "--cap-add", "NET_RAW", "--cap-add", "NET_ADMIN",
            "alpine:3.20", "sh", "-c",
            "apk add --no-cache -q tcpdump >/dev/null && "
            f"timeout 6 tcpdump -i any -U -s 0 -w - tcp port {porta}",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        # Espera o tcpdump anunciar que está ouvindo antes de mandar a senha
        inicio = time.time()
        linha = b""
        while b"listening on" not in linha:
            linha = processo.stderr.readline()
            if not linha and processo.poll() is not None:
                pytest.fail("tcpdump encerrou antes de capturar")
            if time.time() - inicio > 60:
                pytest.fail("tcpdump não iniciou em 60 s")

        dados = parse.urlencode(
            {"username": "usuario_ficticio_sec2", "password": senha}
        ).encode()
        contexto = (
            ssl._create_unverified_context() if endereco.scheme == "https" else None
        )
        try:
            with request.urlopen(
                request.Request(f"{api_url}/auth/login", data=dados, method="POST"),
                timeout=5,
                context=contexto,
            ):
                pass
        except error.HTTPError:
            pass  # 401: o usuário não existe

        captura, _ = processo.communicate(timeout=30)
    finally:
        if processo.poll() is None:
            processo.kill()

    assert len(captura) > 24, "Nenhum pacote capturado."
    if endereco.scheme == "https":
        # Registro TLS de handshake (0x16 0x03) presente: o canal foi de fato cifrado
        assert b"\x16\x03" in captura, "Handshake TLS não encontrado na captura."
    else:
        assert b"POST /auth/login" in captura, "Requisição de login não capturada."

    assert senha.encode() not in captura, (
        "FALHA DE SEGURANCA: senha encontrada em texto legivel no trafego."
    )
