from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, StringConstraints, model_validator

from schemas.base import Entidade
from schemas.senha import SenhaForte, recusar_senha_com_identidade

Papel = Literal["admin", "analista", "usuario"]
Status = Literal["pendente", "ativo", "bloqueado"]

# Formato e tamanho das entradas de identidade (E10). O nome de usuário vai para logs,
# alertas e telas: só letras sem acento, dígitos, ponto, hífen e sublinhado.
NomeUsuario = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=3, max_length=32, pattern=r"^[A-Za-z0-9._-]+$"
    ),
]
# EmailStr valida o formato (email-validator, sem consulta de DNS); 254 é o limite da RFC 5321
Email = Annotated[EmailStr, StringConstraints(max_length=254)]


class Usuario(Entidade):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "id": "3f2a9c1e-8b7d-4e6f-9a1b-2c3d4e5f6a7b",
                    "nome_usuario": "ana",
                    "papel": "usuario",
                    "status": "ativo",
                    "falhas_consecutivas": 0,
                    "bloqueado_ate": None,
                    "criado_em": "2026-10-18T12:00:00Z",
                }
            ]
        }
    )
    id: UUID
    nome_usuario: str
    papel: Papel
    status: Status
    falhas_consecutivas: int
    bloqueado_ate: datetime | None
    criado_em: datetime


class UsuarioCriar(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "nome_usuario": "ana",
                    "email": "ana@exemplo.com",
                    "senha": "MinhaSenha#Forte2026!",
                }
            ]
        }
    )
    nome_usuario: NomeUsuario
    email: Email
    senha: SenhaForte

    @model_validator(mode="after")
    def _senha_sem_identidade(self) -> "UsuarioCriar":
        recusar_senha_com_identidade(self.senha, self.nome_usuario, self.email)
        return self


class UsuarioAtualizarNome(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={"examples": [{"nome_usuario": "ana.silva"}]}
    )
    nome_usuario: NomeUsuario


class UsuarioAtualizarSenha(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {"senha_atual": "MinhaSenha#Forte2026!", "nova_senha": "NovaSenha#Forte2026!"}
            ]
        }
    )
    senha_atual: str
    nova_senha: SenhaForte


class UsuarioAtualizarPapel(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={"examples": [{"papel": "analista"}]})
    papel: Papel


class EsqueciSenha(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={"examples": [{"email": "ana@exemplo.com"}]}
    )
    email: Email


class RedefinirSenha(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {"token": "token-recebido-por-email",
                    "nova_senha": "NovaSenha#Forte2026!"}
            ]
        }
    )
    token: str
    nova_senha: SenhaForte


class AtivarConta(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={"examples": [{"token": "token-recebido-por-email"}]}
    )
    token: str


class ReenviarAtivacao(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={"examples": [{"email": "ana@exemplo.com"}]}
    )
    email: Email


# O refresh token fica em um cookie HttpOnly
class Token(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.exemplo.assinatura",
                    "token_type": "bearer",
                    "avisos": None,
                }
            ]
        }
    )
    access_token: str
    token_type: str = "bearer"
    avisos: list[str] | None = None
