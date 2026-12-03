# Hash de senha (argon2id), tokens JWT de acesso, refresh tokens e controle de acesso
import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from config import JWT_EXPIRAMENTO_MINUTOS
from cripto import CHAVE_PRIVADA, CHAVE_PUBLICA
from database import entidades
from database.database import obter_db
from deteccao import alertar_token_invalido
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

# ------- AUTENTICAÇÃO -------------
# PasswordHasher usa argon2id com parâmetros default
hasher = PasswordHasher()


def gerar_hash_senha(senha: str) -> str:
    return hasher.hash(senha)


def verificar_senha(senha_hash: str, senha: str) -> bool:
    try:
        return hasher.verify(senha_hash, senha)
    except (VerificationError, InvalidHashError):
        return False


# Hash de uma senha aleatória, com os mesmos parâmetros do hasher. Quando o login falha
# antes de chegar ao Argon2id (usuário inexistente, conta bloqueada ou pendente), a API
# verifica a senha contra este hash: o tempo de resposta fica igual ao de senha incorreta
# e deixa de revelar se a conta existe (timing attack / enumeração de usuários).
_HASH_FICTICIO = hasher.hash(secrets.token_urlsafe(32))


def simular_verificacao_senha(senha: str) -> None:
    verificar_senha(_HASH_FICTICIO, senha)


# ------- REFRESH TOKEN -------------
def gerar_refresh_token() -> str:
    # 32 bytes de entropia (256 bits), codificados em base64url
    return secrets.token_urlsafe(32)


def hash_refresh_token(token: str) -> str:
    # É o hash que vai para o Redis; o token em claro só existe no cookie do cliente
    return hashlib.sha256(token.encode()).hexdigest()


# ------- AUTORIZAÇÃO -------------
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/login")
# RS256: assina com a chave privada, valida com a pública
JWT_ALGORITHM = "RS256"


def criar_token_acesso(usuario_id: UUID, papel: str | None = None) -> str:
    agora = datetime.now(UTC)
    payload = {
        "sub": str(usuario_id),  # subject
        "iat": agora,  # issued_at, quando o token foi emitido
        "exp": agora + timedelta(minutes=JWT_EXPIRAMENTO_MINUTOS),  # expiration
        "type": "access",
        "papel": papel,
    }
    return jwt.encode(payload, CHAVE_PRIVADA, algorithm=JWT_ALGORITHM)


def decodificar_token(token: str) -> dict:
    # Levanta jwt.InvalidTokenError se o token for inválido ou expirado
    return jwt.decode(token, CHAVE_PUBLICA, algorithms=[JWT_ALGORITHM])


def verificar_usuario(
    token: Annotated[str, Depends(oauth2_scheme)],
    db: Annotated[Session, Depends(obter_db)],
) -> entidades.Usuario:
    credenciais_invalidas = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Credenciais inválidas",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decodificar_token(token)
        usuario_id = UUID(payload["sub"])
        if payload.get("type") != "access":
            raise credenciais_invalidas
    except (jwt.InvalidSignatureError, jwt.InvalidAlgorithmError) as erro:
        # Assinatura que não confere ou algoritmo trocado: regra "token inválido" do IDS
        alertar_token_invalido(db, type(erro).__name__)
        raise credenciais_invalidas
    except (jwt.InvalidTokenError, KeyError, ValueError):
        raise credenciais_invalidas

    usuario = db.get(entidades.Usuario, usuario_id)
    if usuario is None:
        raise credenciais_invalidas
    if usuario.status == "bloqueado":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Conta bloqueada"
        )
    db.info["ator_id"] = usuario.id  # quem fez a ação, para o log de auditoria
    return usuario
