# Configuração dos testes E2E de segurança: endereço da API e checagem de que ela está no ar
import os
import ssl
from urllib import error, request

import pytest

# Padrão: a API atrás do proxy TLS do docker-compose. SEALAUTH_API_URL aponta outro endereço
# (por exemplo, http://127.0.0.1:8001 para reproduzir a versão sem TLS).
API_PADRAO = "https://localhost:8443"


@pytest.fixture(scope="session")
def api_url():
    url = os.getenv("SEALAUTH_API_URL", API_PADRAO).rstrip("/")
    # Certificado autoassinado no ambiente local: a checagem aqui é só "está no ar?"
    contexto = ssl._create_unverified_context() if url.startswith("https") else None
    try:
        request.urlopen(f"{url}/docs", timeout=5, context=contexto)
    except error.HTTPError:
        pass  # respondeu com erro, mas a API está no ar
    except (error.URLError, OSError) as erro:
        # Pré-requisito do ambiente, não falha do sistema: aparece com o motivo em -rs
        pytest.skip(f"API indisponivel em {url} ({erro}). Suba a stack com 'make up'.")
    return url
