# Política de senha aplicada no servidor: mesma regra e mensagens do ValidadorDeSenha
# do frontend (src/frontend/pages/utils.ts). Se a regra mudar lá, precisa mudar aqui.
import re
from typing import Annotated

from pydantic import AfterValidator
from pydantic_core import PydanticCustomError

SENHAS_IMPEDIDAS = frozenset(
    {
        "12345678", "123456789", "1234567890", "00000000", "11111111", "87654321",
        "qwertyuiop", "asdfghjkl", "zxcvbnm1", "qwerty1234", "qwertyui",
        "password", "password123", "administrator", "password1", "welcome1",
        "iloveyou", "sunshine", "princess", "football", "superman",
        "senha123", "senha1234", "mudar123", "mudar1234", "administrador",
        "usuario123", "bemvindo", "bemvindo123", "deusereirei", "brasil123",
        "admin123",
    }
)

TAMANHO_MAXIMO = 64
# Minúscula, maiúscula, dígito, símbolo e no mínimo 8 caracteres ([0-9] igual ao \d do JavaScript)
_FORMATO = re.compile(r"(?=.*[a-z])(?=.*[A-Z])(?=.*[0-9])(?=.*[^A-Za-z0-9]).{8,}")
# Mesmo caractere 4 vezes seguidas ou mais
_REPETIDOS = re.compile(r"(.)\1{3,}")
# Tudo o que não é letra ou dígito: "Senha@123" vira "senha123" para a consulta à lista
_NAO_ALFANUMERICO = re.compile(r"[^a-z0-9]")


def _variantes_para_lista(senha: str) -> set[str]:
    # A lista guarda as bases (minúsculas, sem símbolo). Como a política exige símbolo e
    # maiúscula, comparar só a senha exata nunca encontrava nada: "Senha@123" passava.
    # Compara-se também a senha sem símbolos, que é a mutação típica do ataque de dicionário.
    normalizada = senha.lower().strip()
    return {normalizada, _NAO_ALFANUMERICO.sub("", normalizada)}


def _recusar(mensagem: str) -> None:
    # PydanticCustomError: o 422 sai só com a mensagem, sem o prefixo "Value error,"
    raise PydanticCustomError("senha_fraca", mensagem)


def validar_senha(senha: str) -> str:
    if len(senha) > TAMANHO_MAXIMO:
        _recusar("A senha não deve exceder 64 caracteres.")
    if _REPETIDOS.search(senha):
        _recusar("A senha não pode conter caracteres idênticos repetidos consecutivamente.")
    if not _FORMATO.fullmatch(senha):
        _recusar(
            "A senha deve ter no mínimo 8 caracteres, com letras maiúscula/minúscula, "
            "1 dígito e ao menos um símbolo especial"
        )
    if _variantes_para_lista(senha) & SENHAS_IMPEDIDAS:
        _recusar("Esta senha é muito comum ou foi vazada. Escolha outra.")
    return senha


# Usado nos campos de senha nova (cadastro, alteração e redefinição); o login não valida
SenhaForte = Annotated[str, AfterValidator(validar_senha)]


# ------- SENHA x IDENTIDADE (NIST SP 800-63B, 3.1.1.2) -------------
MENSAGEM_SENHA_COM_IDENTIDADE = "A senha não pode conter o nome de usuário nem o e-mail."
# Trechos muito curtos ("ana", "jo") gerariam falsos positivos
TAMANHO_MINIMO_TRECHO = 3


def contem_identidade(senha: str, nome_usuario: str | None, email: str | None) -> bool:
    """A senha contém o nome de usuário, o e-mail ou a parte local do e-mail?"""
    senha_normalizada = senha.casefold()
    trechos = [nome_usuario or ""]
    if email:
        trechos += [email, email.split("@", 1)[0]]
    return any(
        len(trecho.strip()) >= TAMANHO_MINIMO_TRECHO
        and trecho.strip().casefold() in senha_normalizada
        for trecho in trechos
    )


def recusar_senha_com_identidade(
    senha: str, nome_usuario: str | None, email: str | None
) -> None:
    if contem_identidade(senha, nome_usuario, email):
        _recusar(MENSAGEM_SENHA_COM_IDENTIDADE)
