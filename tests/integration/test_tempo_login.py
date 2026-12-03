import statistics
import time
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import controllers.auth_con as auth_mod
import pytest
from controllers.auth_con import AuthController
from database.database import obter_db
from fastapi import FastAPI
from fastapi.testclient import TestClient
from seguranca import gerar_hash_senha

# =====================================================
# T08 - Tempo e status das respostas de login (enumeração de usuários)
#
# Critério: usuário inexistente e senha incorreta devolvem o mesmo status e o
# mesmo corpo, e o tempo de resposta não revela se a conta existe: em todos os
# ramos de falha o Argon2id é executado (contra o hash real ou o fictício).
# O Argon2id é o real (≈ 76 ms); só o banco e o Redis são simulados.
# =====================================================

SENHA_CORRETA = "SenhaCorreta#2026!"
REPETICOES = 7
# Diferença máxima aceita entre as medianas. Antes da correção a diferença era o
# custo inteiro de um Argon2id (≈ 75 ms); um limite de 25 ms separa bem os dois casos
TOLERANCIA_MS = 25


@pytest.fixture(scope="module")
def hash_real():
    return gerar_hash_senha(SENHA_CORRETA)


@pytest.fixture
def ambiente_t08(monkeypatch, hash_real):
    estado = {"usuario": None}
    banco = MagicMock()
    banco.query.return_value.filter.return_value.first.side_effect = lambda: estado["usuario"]

    # Espião: conta quantas vezes o hash fictício foi usado, sem trocar o comportamento
    simular_real = auth_mod.simular_verificacao_senha
    espiao = MagicMock(side_effect=simular_real)
    monkeypatch.setattr(auth_mod, "simular_verificacao_senha", espiao)

    monkeypatch.setattr(auth_mod, "verificar_rate_limit", lambda *args: True)
    monkeypatch.setattr(auth_mod, "limpar_bloqueios_expirados", lambda db: 0)

    api = FastAPI()
    api.include_router(AuthController().router)
    api.dependency_overrides[obter_db] = lambda: banco

    def definir_usuario(status=None, bloqueado_ate=None):
        if status is None:
            estado["usuario"] = None
            return
        estado["usuario"] = SimpleNamespace(
            id=uuid4(),
            senha=hash_real,
            papel="usuario",
            status=status,
            falhas_consecutivas=0,
            bloqueado_ate=bloqueado_ate,
        )

    with TestClient(api) as cliente:
        yield cliente, definir_usuario, espiao


def login(cliente, senha="SenhaErrada#2026!"):
    return cliente.post("/auth/login", data={"username": "ana", "password": senha})


def mediana_ms(cliente, preparar, repeticoes=REPETICOES):
    tempos = []
    for _ in range(repeticoes):
        preparar()  # estado novo a cada tentativa (o contador de falhas não acumula)
        inicio = time.perf_counter()
        login(cliente)
        tempos.append((time.perf_counter() - inicio) * 1000)
    return statistics.median(tempos)


# CENÁRIO 1 - Mesmo status e mesmo corpo para usuário inexistente e senha incorreta
def test_t08_inexistente_e_senha_incorreta_sao_indistinguiveis(ambiente_t08):
    cliente, definir_usuario, _ = ambiente_t08

    definir_usuario(None)
    inexistente = login(cliente)
    definir_usuario("ativo")
    senha_errada = login(cliente)

    assert inexistente.status_code == senha_errada.status_code == 401
    assert inexistente.json() == senha_errada.json()
    assert inexistente.headers.get("www-authenticate") == senha_errada.headers.get(
        "www-authenticate"
    )


# CENÁRIO 2 - O Argon2id roda em todos os ramos de falha
@pytest.mark.parametrize(
    "status, bloqueado_ate, http_esperado",
    [
        (None, None, 401),  # usuário inexistente
        ("bloqueado", datetime.now(UTC) + timedelta(minutes=10), 423),
        ("pendente", None, 403),
    ],
)
def test_t08_hash_ficticio_nos_ramos_sem_senha(
    ambiente_t08, status, bloqueado_ate, http_esperado
):
    cliente, definir_usuario, espiao = ambiente_t08
    definir_usuario(status, bloqueado_ate)

    resposta = login(cliente)

    assert resposta.status_code == http_esperado
    espiao.assert_called_once()


def test_t08_senha_incorreta_nao_usa_hash_ficticio(ambiente_t08):
    cliente, definir_usuario, espiao = ambiente_t08
    definir_usuario("ativo")

    assert login(cliente).status_code == 401
    espiao.assert_not_called()


# CENÁRIO 3 - Medição: as medianas de tempo ficam próximas
def test_t08_tempo_nao_revela_se_a_conta_existe(ambiente_t08):
    cliente, definir_usuario, _ = ambiente_t08
    login(cliente)  # aquecimento

    inexistente = mediana_ms(cliente, lambda: definir_usuario(None))
    senha_errada = mediana_ms(cliente, lambda: definir_usuario("ativo"))
    bloqueada = mediana_ms(
        cliente,
        lambda: definir_usuario("bloqueado", datetime.now(UTC) + timedelta(minutes=10)),
    )

    print(
        f"\n[T08] mediana de {REPETICOES} logins: inexistente={inexistente:.1f} ms, "
        f"senha incorreta={senha_errada:.1f} ms, conta bloqueada={bloqueada:.1f} ms, "
        f"diferença inexistente x senha={abs(inexistente - senha_errada):.1f} ms"
    )
    assert abs(inexistente - senha_errada) < TOLERANCIA_MS
    assert abs(bloqueada - senha_errada) < TOLERANCIA_MS
