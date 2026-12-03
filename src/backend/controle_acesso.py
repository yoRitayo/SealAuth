from typing import Annotated

import auditoria
from database import entidades
from database.database import obter_db
from fastapi import Depends, HTTPException, Request, status
from seguranca import verificar_usuario
from sqlalchemy.orm import Session

# Checagem de permissão (RBAC) usada como dependência nas rotas
PERMISSOES: dict[str, frozenset[str]] = {
    "admin": frozenset(
        {
            "ler_perfil",
            "ler_logs",
            "ler_alertas",
            "gerenciar_usuarios",
            "gerenciar_bloqueios",
        }
    ),
    "analista": frozenset({"ler_perfil", "ler_logs", "ler_alertas"}),
    "usuario": frozenset({"ler_perfil"}),
}


def registrar_acesso_negado(
    db: Session, usuario: entidades.Usuario, permissao: str, rota: str
) -> None:
    # O 403 não altera dados, então o listener da auditoria não o veria sozinho.
    # Usado pelo ChecadorPermissao e pelas regras de "só o próprio usuário" das rotas.
    auditoria.registrar_evento(
        db,
        usuario.id,
        "acesso_negado",
        {
            "ator_id": str(usuario.id),
            "papel": usuario.papel,
            "permissao": permissao,
            "rota": rota,
        },
    )


class ChecadorPermissao:
    def __init__(self, permissao: str):
        # Permissão exigida pela rota
        self.permissao = permissao

    def __call__(
        self,
        requisicao: Request,
        usuario: Annotated[entidades.Usuario, Depends(verificar_usuario)],
        db: Annotated[Session, Depends(obter_db)],
    ) -> entidades.Usuario:
        permissoes_do_papel = PERMISSOES.get(usuario.papel, frozenset())
        if self.permissao not in permissoes_do_papel:
            registrar_acesso_negado(
                db, usuario, self.permissao, f"{requisicao.method} {requisicao.url.path}"
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Você não tem permissão para acessar este recurso.",
            )
        return usuario
