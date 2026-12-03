
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import controle_acesso
import pytest
from controllers.usuarios_con import UsuariosController
from database.database import obter_db
from fastapi import FastAPI
from fastapi.testclient import TestClient
from seguranca import verificar_usuario

# =====================================================
# T11 - Controle de acesso por papel (RBAC)
#
# Critério: quem não tem permissão recebe 403 na rota de admin
# e o acesso negado é registrado na trilha de auditoria (cenário 5)
# =====================================================


@pytest.fixture
def criar_cliente_t11(monkeypatch):
    # Captura o registro do 403 na auditoria sem gravar no banco
    registrar_mock = MagicMock()
    monkeypatch.setattr(controle_acesso.auditoria, "registrar_evento", registrar_mock)

    @contextmanager
    def preparar(papel):
        usuario = SimpleNamespace(
            id=uuid4(),
            papel=papel,
        )

        banco = MagicMock()

        # Lista vazia para quando o acesso é liberado
        banco.query.return_value.order_by.return_value.offset.return_value.limit.return_value.all.return_value = []

        api = FastAPI()
        api.include_router(UsuariosController().router)

        # Só a identificação do usuário é simulada; o ChecadorPermissao é o real
        api.dependency_overrides[verificar_usuario] = lambda: usuario
        api.dependency_overrides[obter_db] = lambda: banco

        with TestClient(api) as cliente:
            yield cliente, banco, registrar_mock, usuario

    return preparar


# CENÁRIOS 1, 2 e 3 - Papéis sem permissão
@pytest.mark.parametrize(
    "papel",
    ["usuario", "analista", "desconhecido"],
)
def test_t11_acesso_sem_permissao_retorna_403(
    criar_cliente_t11, papel
):
    with criar_cliente_t11(papel) as (cliente, banco, _, _):

        resposta = cliente.get("/usuarios")

        assert resposta.status_code == 403, (
            f"O papel {papel} nao deveria acessar "
            f"a rota administrativa. "
            f"HTTP recebido: {resposta.status_code}"
        )

        assert resposta.json() == {
            "detail": "Você não tem permissão para acessar este recurso."
        }

        # O 403 tem que vir antes de qualquer consulta ao banco
        banco.query.assert_not_called()


# CENÁRIO 4 - Admin consegue acessar
def test_t11_admin_consegue_acessar(criar_cliente_t11):
    with criar_cliente_t11("admin") as (cliente, banco, registrar, _):

        resposta = cliente.get("/usuarios")

        assert resposta.status_code == 200
        assert resposta.json() == []

        # A rota chegou à consulta da listagem (order_by/offset/limit). Antes a asserção
        # exigia exatamente uma chamada a query(), o que quebrava quando a rota passou a
        # limpar bloqueios expirados antes de listar: fragilidade do teste, não do RBAC.
        listagem = banco.query.return_value.order_by.return_value.offset.return_value.limit.return_value.all
        listagem.assert_called_once()
        registrar.assert_not_called()


# CENÁRIO 5 - O 403 entra na trilha de auditoria
@pytest.mark.parametrize("papel", ["usuario", "analista", "desconhecido"])
def test_t11_acesso_negado_e_auditado(criar_cliente_t11, papel):
    with criar_cliente_t11(papel) as (cliente, banco, registrar, usuario):

        resposta = cliente.get("/usuarios")

        assert resposta.status_code == 403
        registrar.assert_called_once()
        sessao, id_usuario, evento, detalhes = registrar.call_args.args
        assert sessao is banco  # sessão da própria requisição, sem segunda conexão
        assert id_usuario == usuario.id
        assert evento == "acesso_negado"
        assert detalhes["permissao"] == "gerenciar_usuarios"
        assert detalhes["rota"] == "GET /usuarios"
        assert detalhes["papel"] == papel


# CENÁRIO 6 - Os 403 de "só o próprio usuário" também são auditados
@pytest.mark.parametrize(
    "metodo, caminho, corpo, regra",
    [
        ("get", "", None, "perfil_de_outro_usuario"),
        ("patch", "/nome_usuario", {"nome_usuario": "intruso"}, "nome_de_outro_usuario"),
        (
            "patch",
            "/senha",
            {"senha_atual": "Qualquer#2026x", "nova_senha": "Outra#Senha2026x"},
            "senha_de_outro_usuario",
        ),
    ],
)
def test_t11_acesso_a_outro_usuario_e_auditado(
    criar_cliente_t11, metodo, caminho, corpo, regra
):
    with criar_cliente_t11("usuario") as (cliente, _, registrar, usuario):
        outro = uuid4()
        argumentos = {"json": corpo} if corpo else {}

        resposta = getattr(cliente, metodo)(f"/usuarios/{outro}{caminho}", **argumentos)

        assert resposta.status_code == 403
        registrar.assert_called_once()
        _, id_usuario, evento, detalhes = registrar.call_args.args
        assert (id_usuario, evento) == (usuario.id, "acesso_negado")
        assert detalhes["permissao"] == regra
        assert str(outro) in detalhes["rota"]
