import base64
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import auditoria
import controllers.auth_con as auth_mod
import pytest
from controllers.alertas_con import AlertasController
from controllers.auth_con import AuthController
from database import entidades
from database.database import obter_db
from deteccao import criar_alerta_assinado, verificar_alerta
from fastapi import FastAPI
from fastapi.testclient import TestClient
from seguranca import verificar_usuario

# =====================================================
# T13 - Eventos sem escrita no banco entram na trilha de auditoria (E07)
#
# Critério: o pedido de recuperação de senha é auditado sem gravar o e-mail e
# sem mudar a resposta genérica, e acima do rate limit não grava nada;
# registrar_evento encadeia e assina a entrada como as demais, na sessão da
# requisição; uma falha do banco na auditoria não derruba a rota.
# =====================================================


class SessaoFalsa:
    """Sessão mínima para o _gravar_eventos: devolve o último hash e guarda o que foi inserido."""

    def __init__(self, hash_anterior=None, falhar=False):
        self.hash_anterior = hash_anterior
        self.falhar = falhar
        self.inseridos = []
        self.commits = 0
        self.rollbacks = 0

    def connection(self):
        if self.falhar:
            raise RuntimeError("banco fora do ar")
        conexao = MagicMock()
        conexao.execute.return_value.scalar.return_value = self.hash_anterior
        return conexao

    def add(self, obj):
        self.inseridos.append(obj)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        pass


def test_t13_registrar_evento_encadeia_e_assina():
    anterior = "a" * 64
    sessao = SessaoFalsa(hash_anterior=anterior)
    id_usuario = uuid4()

    auditoria.registrar_evento(sessao, id_usuario, "acesso_negado", {"permissao": "ler_logs"})

    assert sessao.commits == 1
    [registro] = sessao.inseridos
    assert isinstance(registro, entidades.LogAuditoria)
    assert registro.evento == "acesso_negado"
    assert registro.hash_anterior == anterior
    # Mesmo cálculo do verificador da trilha: hash encadeado e assinatura RSA-PSS válidos
    assert registro.hash_atual == auditoria.calcular_hash(
        anterior,
        registro.criado_em,
        registro.id_usuario,
        registro.evento,
        registro.ip,
        registro.jsonb,
    )
    assert auditoria.verificar_assinatura(
        registro.hash_atual.encode(), registro.assinatura
    )


def test_t13_primeiro_evento_parte_da_genese():
    sessao = SessaoFalsa(hash_anterior=None)  # trilha vazia

    auditoria.registrar_evento(sessao, None, "recuperacao_solicitada", {})

    [registro] = sessao.inseridos
    registro.id = 1
    assert auditoria.verificar_registros([registro])["integra"]


def test_t13_falha_do_banco_nao_derruba_a_rota():
    sessao = SessaoFalsa(falhar=True)

    auditoria.registrar_evento(sessao, None, "acesso_negado", {})  # não levanta exceção

    assert sessao.rollbacks == 1
    assert sessao.inseridos == []


@pytest.fixture
def cliente_recuperacao(monkeypatch):
    banco = MagicMock()
    eventos = MagicMock()
    monkeypatch.setattr(auth_mod.auditoria, "registrar_evento", eventos)
    monkeypatch.setattr(auth_mod, "criar_token_redefinicao", lambda *_: "token")
    monkeypatch.setattr(auth_mod, "enviar_email_redefinicao", lambda *_: None)
    limite = {"dentro": True}
    monkeypatch.setattr(auth_mod, "verificar_rate_limit", lambda *_: limite["dentro"])

    api = FastAPI()
    api.include_router(AuthController().router)
    api.dependency_overrides[obter_db] = lambda: banco
    with TestClient(api) as cliente:
        yield cliente, banco, eventos, limite


@pytest.mark.parametrize("existe", [True, False])
def test_t13_pedido_de_recuperacao_e_auditado(cliente_recuperacao, existe):
    cliente, banco, eventos, _ = cliente_recuperacao
    usuario = SimpleNamespace(id=uuid4(), status="ativo") if existe else None
    banco.query.return_value.filter.return_value.first.return_value = usuario

    resposta = cliente.post("/auth/esqueci-senha", json={"email": "ana@exemplo.com"})

    # A resposta continua genérica, exista ou não a conta
    assert resposta.status_code == 202
    assert resposta.json() == {
        "detail": "Se o e-mail existir, enviaremos as instruções de redefinição"
    }
    eventos.assert_called_once()
    sessao, id_usuario, evento, detalhes = eventos.call_args.args
    assert sessao is banco  # sessão da própria requisição, sem segunda conexão
    assert evento == "recuperacao_solicitada"
    assert id_usuario == (usuario.id if existe else None)
    assert detalhes == {"conta_encontrada": existe, "link_enviado": existe}
    assert "ana@exemplo.com" not in str(detalhes)  # dado pessoal fora da trilha


def test_t13_recuperacao_acima_do_limite_nao_grava_na_trilha(cliente_recuperacao):
    cliente, banco, eventos, limite = cliente_recuperacao
    limite["dentro"] = False

    resposta = cliente.post("/auth/esqueci-senha", json={"email": "ana@exemplo.com"})

    assert resposta.status_code == 429
    assert resposta.headers["retry-after"] == "60"
    banco.query.assert_not_called()
    eventos.assert_not_called()


# =====================================================
# T14 - Alertas assinados só pelo servidor (E04/E07)
#
# Critério: a rota que assinava conteúdo arbitrário não existe mais; o cliente
# não consegue enviar hash nem assinatura prontos; o alerta criado é assinado
# pelo servidor e qualquer adulteração é detectada pelo verificador.
# =====================================================


@pytest.fixture
def cliente_alertas():
    admin = SimpleNamespace(id=uuid4(), papel="admin")
    banco = MagicMock()
    banco.refresh.side_effect = lambda obj: setattr(obj, "id", 1)

    api = FastAPI()
    api.include_router(AlertasController().router)
    api.dependency_overrides[verificar_usuario] = lambda: admin
    api.dependency_overrides[obter_db] = lambda: banco
    with TestClient(api) as cliente:
        yield cliente, banco


ALERTA = {
    "id_usuario": str(uuid4()),
    "evento": "login_suspeito",
    "ip": "203.0.113.7",
    "jsonb": {"motivo": "teste"},
}


def test_t14_rota_de_assinatura_arbitraria_removida(cliente_alertas):
    cliente, _ = cliente_alertas
    resposta = cliente.post(
        "/alertas/gerar-assinatura", json={**ALERTA, "hash_anterior": "x"}
    )
    assert resposta.status_code in (404, 405)


def test_t14_cliente_nao_envia_hash_nem_assinatura(cliente_alertas):
    cliente, banco = cliente_alertas
    forjado = {
        **ALERTA,
        "hash_anterior": "",
        "hash_atual": "0" * 64,
        "assinatura": base64.b64encode(b"assinatura-forjada").decode(),
    }
    resposta = cliente.post("/alertas", json=forjado)
    assert resposta.status_code == 422
    banco.add.assert_not_called()


def test_t14_alerta_criado_e_assinado_pelo_servidor(cliente_alertas):
    cliente, banco = cliente_alertas

    resposta = cliente.post("/alertas", json=ALERTA)

    assert resposta.status_code == 201
    [alerta] = [c.args[0] for c in banco.add.call_args_list]
    assert verificar_alerta(alerta)
    assert resposta.json()["hash_atual"] == alerta.hash_atual


def test_t14_ip_invalido_e_recusado(cliente_alertas):
    cliente, banco = cliente_alertas
    resposta = cliente.post("/alertas", json={**ALERTA, "ip": "nao-e-um-ip"})
    assert resposta.status_code == 422
    banco.add.assert_not_called()


@pytest.mark.parametrize(
    "campo, valor",
    [
        ("jsonb", {"motivo": "alterado no banco"}),
        ("evento", "outro_evento"),
        ("ip", "198.51.100.1"),
        ("assinatura", b"\x00" * 384),
    ],
)
def test_t14_verificador_detecta_alerta_adulterado(campo, valor):
    alerta = criar_alerta_assinado(MagicMock(), "forca_bruta", "203.0.113.7", {"falhas": 5})
    assert verificar_alerta(alerta)

    setattr(alerta, campo, valor)

    assert not verificar_alerta(alerta)


def test_t14_rota_de_verificacao_aponta_o_alerta_adulterado(cliente_alertas):
    cliente, banco = cliente_alertas
    integro = criar_alerta_assinado(MagicMock(), "forca_bruta", "203.0.113.7", {"falhas": 5})
    adulterado = criar_alerta_assinado(MagicMock(), "enumeracao", "203.0.113.8", {"n": 5})
    integro.id, adulterado.id = 1, 2
    adulterado.jsonb = {"n": 1}
    banco.query.return_value.order_by.return_value.yield_per.return_value = [
        integro,
        adulterado,
    ]

    resposta = cliente.get("/alertas/verificar")

    assert resposta.status_code == 200
    assert resposta.json() == {
        "integros": False,
        "total": 2,
        "invalidos": [2],
        "legados": [],
    }


def test_t14_alerta_legado_nao_e_acusado_como_adulterado(cliente_alertas):
    # Alerta criado até a v1.0 pela rota removida: hash_anterior e hash vindos do cliente
    cliente, banco = cliente_alertas
    integro = criar_alerta_assinado(MagicMock(), "forca_bruta", "203.0.113.7", {"falhas": 5})
    legado = criar_alerta_assinado(MagicMock(), "login_suspeito", "203.0.113.9", {})
    integro.id, legado.id = 1, 2
    legado.hash_anterior, legado.hash_atual = "hash-colado-pelo-admin", "0" * 64
    banco.query.return_value.order_by.return_value.yield_per.return_value = [integro, legado]

    resposta = cliente.get("/alertas/verificar")

    assert resposta.json() == {
        "integros": True,
        "total": 2,
        "invalidos": [],
        "legados": [2],
    }
