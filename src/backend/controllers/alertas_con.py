from typing import Annotated
from uuid import UUID

from controle_acesso import ChecadorPermissao
from database import entidades
from database.database import obter_db
from deteccao import criar_alerta_assinado, verificar_alerta
from fastapi import APIRouter, Depends, HTTPException, status
from schemas import Alerta, AlertaCriar
from sqlalchemy.orm import Session


class AlertasController:
    def __init__(self):
        self.router = APIRouter(tags=["alertas"])
        # A antiga rota /alertas/gerar-assinatura foi removida: ela devolvia uma assinatura
        # válida da chave do servidor para qualquer conteúdo enviado.
        self.router.add_api_route(
            "/alertas",
            self.criar_alerta,
            methods=["POST"],
            status_code=status.HTTP_201_CREATED,
            response_model=Alerta,
            dependencies=[Depends(ChecadorPermissao("gerenciar_bloqueios"))],
        )
        self.router.add_api_route(
            "/alertas",
            self.listar_alertas,
            methods=["GET"],
            response_model=list[Alerta],
            dependencies=[Depends(ChecadorPermissao("ler_alertas"))],
        )
        self.router.add_api_route(
            "/alertas/verificar",
            self.verificar_alertas,
            methods=["GET"],
            dependencies=[Depends(ChecadorPermissao("ler_alertas"))],
        )
        self.router.add_api_route(
            "/usuarios/{id_usuario}/alertas",
            self.obter_alerta_usuario,
            methods=["GET"],
            response_model=list[Alerta],
            dependencies=[Depends(ChecadorPermissao("ler_alertas"))],
        )

    async def listar_alertas(
        self,
        db: Annotated[Session, Depends(obter_db)],
        pulo: int = 0,
        limite: int = 100,
    ) -> list[entidades.Alerta]:
        return (
            db.query(entidades.Alerta)
            .order_by(entidades.Alerta.criado_em.desc())
            .offset(pulo)
            .limit(limite)
            .all()
        )

    # def (e não async def): o FastAPI roda em thread separada, e as verificações RSA de
    # muitos alertas não bloqueiam o laço de eventos que atende as demais requisições
    def verificar_alertas(self, db: Annotated[Session, Depends(obter_db)]) -> dict:
        # Recalcula o hash e confere a assinatura RSA-PSS de cada alerta gravado.
        # Alertas do servidor sempre têm hash_anterior vazio. Os criados até a v1.0 pela
        # rota removida /alertas/gerar-assinatura trazem hash_anterior preenchido pelo
        # cliente e um hash calculado com outro instante: não são verificáveis e são
        # listados à parte como legados, não como adulterados.
        invalidos: list[int] = []
        legados: list[int] = []
        total = 0
        consulta = db.query(entidades.Alerta).order_by(entidades.Alerta.id)
        for alerta in consulta.yield_per(500):
            total += 1
            if alerta.hash_anterior:
                legados.append(alerta.id)
            elif not verificar_alerta(alerta):
                invalidos.append(alerta.id)
        return {
            "integros": not invalidos,
            "total": total,
            "invalidos": invalidos,
            "legados": legados,
        }

    async def criar_alerta(
        self, dados: AlertaCriar, db: Annotated[Session, Depends(obter_db)]
    ) -> entidades.Alerta:
        alerta = criar_alerta_assinado(
            db, dados.evento, str(dados.ip), dados.jsonb, dados.id_usuario
        )
        db.commit()
        db.refresh(alerta)
        return alerta

    async def obter_alerta_usuario(
        self, id_usuario: UUID, db: Annotated[Session, Depends(obter_db)]
    ) -> list[entidades.Alerta]:
        alertas = (
            db.query(entidades.Alerta)
            .filter(entidades.Alerta.id_usuario == id_usuario)
            .all()
        )
        if not alertas:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Alertas não encontrados"
            )
        return alertas
