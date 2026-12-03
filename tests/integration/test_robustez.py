from unittest.mock import MagicMock
from uuid import uuid4

import controllers.auth_con as auth_mod
import pytest
from controllers.auth_con import AuthController
from cryptography.exceptions import InvalidTag
from database.database import obter_db
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Query, Session
from utils_bloqueio import limpar_bloqueios_expirados

# =====================================================
# T15 - Robustez diante de um e-mail cifrado ilegível
#
# Critério: um único e-mail que não decifra (chave trocada, linha adulterada)
# não derruba o login nem a listagem de usuários (a limpeza de bloqueios não
# carrega o e-mail), e a ativação dessa conta responde 400, e não 500.
# =====================================================


def test_t15_limpeza_de_bloqueios_nao_carrega_o_email(monkeypatch):
    # Captura o SELECT que a rotina monta, sem executar no banco
    capturado = {}

    def all_falso(consulta):
        capturado["sql"] = str(consulta.statement.compile(dialect=postgresql.dialect()))
        return []

    monkeypatch.setattr(Query, "all", all_falso)

    assert limpar_bloqueios_expirados(Session()) == 0

    sql = capturado["sql"]
    assert "status" in sql and "bloqueado_ate" in sql
    # A coluna cifrada fica de fora: nada é decifrado nesta rotina
    assert '"USUARIOS".email,' not in sql
    assert '"USUARIOS".email_indice' in sql


@pytest.fixture
def cliente_ativacao(monkeypatch):
    banco = MagicMock()
    monkeypatch.setattr(auth_mod, "consumir_token_ativacao", lambda token: str(uuid4()))
    api = FastAPI()
    api.include_router(AuthController().router)
    api.dependency_overrides[obter_db] = lambda: banco
    with TestClient(api, raise_server_exceptions=False) as cliente:
        yield cliente, banco


def test_t15_ativacao_com_email_ilegivel_responde_400(cliente_ativacao):
    cliente, banco = cliente_ativacao
    # O tipo EmailCifrado decifra ao carregar a linha: o erro surge no db.get
    banco.get.side_effect = InvalidTag()

    resposta = cliente.post("/auth/ativar-conta", json={"token": "qualquer"})

    assert resposta.status_code == 400
    assert resposta.json() == {"detail": "Falha ao validar email da conta."}
    banco.commit.assert_not_called()
