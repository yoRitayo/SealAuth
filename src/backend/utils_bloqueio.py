import logging
from datetime import UTC, datetime

from database import entidades
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, defer

logger = logging.getLogger("sealauth.bloqueio")


def limpar_bloqueios_expirados(db: Session) -> int:
    """Remove bloqueios temporários que já expiraram.

    Returns:
        Número de usuários desbloqueados
    """
    agora = datetime.now(UTC)
    try:
        # defer: o e-mail cifrado não é carregado nem decifrado aqui. Sem isso, um único
        # e-mail ilegível (InvalidTag) derrubaria todo login e a listagem de usuários.
        usuarios_bloqueados = db.query(entidades.Usuario).options(
            defer(entidades.Usuario.email)
        ).filter(
            entidades.Usuario.status == "bloqueado",
            entidades.Usuario.bloqueado_ate.isnot(None),
            entidades.Usuario.bloqueado_ate <= agora,
        ).all()

        for usuario in usuarios_bloqueados:
            usuario.status = "ativo"
            usuario.bloqueado_ate = None
            usuario.falhas_consecutivas = 0

        if usuarios_bloqueados:
            db.commit()
    except SQLAlchemyError:
        # Só erros de banco são tolerados: a rota segue e o bloqueio expirado é tratado
        # depois (o login também confere bloqueado_ate). Antes, qualquer exceção era engolida.
        db.rollback()
        logger.exception("Falha ao limpar bloqueios expirados")
        return 0
    return len(usuarios_bloqueados)
