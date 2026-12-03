"""Cria o administrador inicial quando o banco não tem nenhum usuário.

Antes, a senha "Admin@123" estava escrita no código-fonte (repositório público) e qualquer
pessoa conhecia a credencial do admin. Agora a senha vem de ADMIN_SENHA_INICIAL (que precisa
cumprir a política de senhas) ou é gerada aleatoriamente com o CSPRNG do sistema e mostrada
uma única vez no log da primeira inicialização. Ela nunca é gravada em arquivo nem no banco
(só o hash Argon2id).
"""
import os
import secrets
import string
from datetime import UTC, datetime
from uuid import uuid4

from database.database import SessaoLocal
from database.entidades import Usuario
from schemas.senha import contem_identidade, validar_senha
from seguranca import gerar_hash_senha

NOME_ADMIN = os.getenv("ADMIN_NOME_INICIAL", "admin")
EMAIL_ADMIN = os.getenv("ADMIN_EMAIL_INICIAL", "admin@sealauth.local")
TAMANHO_SENHA_GERADA = 24
_SIMBOLOS = "!@#$%&*-_=+?"


def gerar_senha_aleatoria(tamanho: int = TAMANHO_SENHA_GERADA) -> str:
    """Senha aleatória que sempre cumpre a política (4 classes, sem repetições longas)."""
    alfabeto = string.ascii_letters + string.digits + _SIMBOLOS
    while True:
        senha = "".join(secrets.choice(alfabeto) for _ in range(tamanho))
        try:
            validar_senha(senha)
        except ValueError:  # PydanticCustomError herda de ValueError
            continue
        if not contem_identidade(senha, NOME_ADMIN, EMAIL_ADMIN):
            return senha


def _senha_inicial() -> tuple[str, bool]:
    """Devolve (senha, foi_gerada)."""
    informada = os.getenv("ADMIN_SENHA_INICIAL", "").strip()
    if not informada:
        return gerar_senha_aleatoria(), True
    try:
        validar_senha(informada)
    except ValueError as erro:
        raise RuntimeError(
            f"ADMIN_SENHA_INICIAL não cumpre a política de senhas: {erro}"
        ) from erro
    if contem_identidade(informada, NOME_ADMIN, EMAIL_ADMIN):
        raise RuntimeError("ADMIN_SENHA_INICIAL não pode conter o nome nem o e-mail do admin")
    return informada, False


def criar_usuario_admin() -> None:
    """Cria o admin inicial se não existir nenhum usuário no banco."""
    db = SessaoLocal()
    try:
        if db.query(Usuario).first():
            print("✓ Usuários já existem no banco, pulando seed")
            return

        senha, gerada = _senha_inicial()
        admin = Usuario(
            id=uuid4(),
            nome_usuario=NOME_ADMIN,
            email=EMAIL_ADMIN,
            senha=gerar_hash_senha(senha),
            papel="admin",
            status="ativo",
            falhas_consecutivas=0,
            bloqueado_ate=None,
            criado_em=datetime.now(UTC),
        )
        db.add(admin)
        db.commit()
        print(f"✓ Administrador inicial criado: usuário '{admin.nome_usuario}'")
        if gerada:
            # Exibida uma única vez: as próximas inicializações não chegam a este ponto
            print("  Senha gerada aleatoriamente (anote agora; ela não será exibida de novo):")
            print(f"  {senha}")
            print("  Troque-a no primeiro acesso em 'Meu perfil'.")
        else:
            print("  Senha definida por ADMIN_SENHA_INICIAL (remova a variável depois do primeiro uso).")
    except Exception as e:
        db.rollback()
        print(f"✗ Erro ao criar usuário admin: {e}")
        raise
    finally:
        db.close()


if __name__ == "__main__":
    criar_usuario_admin()
