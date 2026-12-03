import ssl
from urllib import error, parse, request

import pytest

# Precisa da API no ar (SEALAUTH_API_URL, padrão https://localhost:8443) e grava a tentativa no banco dela
pytestmark = pytest.mark.e2e


def test_login_rejeita_injecao_sql(api_url):
    # Payload clássico de SQL injection no campo de usuário
    dados = parse.urlencode({
        "username": "' OR '1'='1' --",
        "password": "SenhaFicticia#123",
    }).encode()

    requisicao = request.Request(
        f"{api_url}/auth/login",
        data=dados,
        headers={
            "Content-Type": "application/x-www-form-urlencoded"
        },
        method="POST",
    )

    try:
        # Certificado autoassinado no ambiente local: o teste avalia a injeção, não a cadeia
        contexto = ssl._create_unverified_context() if api_url.startswith("https") else None
        with request.urlopen(requisicao, timeout=10, context=contexto) as resposta:
            status = resposta.status
    except error.HTTPError as excecao:
        status = excecao.code

    # 429 é o rate limit (7 tentativas por minuto), não o resultado do teste
    dica = " (rate limit: aguarde 1 minuto e rode de novo)" if status == 429 else ""
    assert status == 401, (
        f"Esperado HTTP 401, mas recebido HTTP {status}{dica}"
    )
