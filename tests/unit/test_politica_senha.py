import pytest
from pydantic import ValidationError
from schemas import UsuarioCriar
from schemas.senha import contem_identidade, validar_senha
from scripts.seed import gerar_senha_aleatoria

# =====================================================
# T04 - Política de senhas aplicada no backend (E01)
#
# Critério: o servidor recusa, sem depender do frontend, senhas curtas, longas,
# sem as 4 classes, com repetição, comuns/vazadas ou que contenham o nome de
# usuário ou o e-mail; e a senha gerada para o admin inicial cumpre a política.
# =====================================================

SENHA_BOA = "Rio#Quente2026!"


@pytest.mark.parametrize(
    "senha, motivo",
    [
        ("", "vazia"),
        ("Ab1!", "curta (4)"),
        ("Abcdef1", "curta (7), sem símbolo"),
        ("A" * 30 + "b1!" + "c" * 40, "longa (73)"),
        ("abcdefgh1!", "sem maiúscula"),
        ("ABCDEFGH1!", "sem minúscula"),
        ("Abcdefgh!!", "sem dígito"),
        ("Abcdefgh12", "sem símbolo"),
        ("Aaaaa#2026x", "caractere repetido 5 vezes"),
    ],
)
def test_t04_senha_fora_da_politica_e_recusada(senha, motivo):
    with pytest.raises(ValueError):
        validar_senha(senha)


@pytest.mark.parametrize(
    "senha", ["Senha@123", "Admin@123", "Mudar@123", "Password@123", "Brasil#123"]
)
def test_t04_senha_comum_com_simbolo_e_recusada(senha):
    # Cumprem o formato (4 classes), mas são palavras da lista com um símbolo inserido.
    # Antes da correção a lista nunca disparava, pois só comparava a senha exata.
    with pytest.raises(ValueError, match="muito comum"):
        validar_senha(senha)


def test_t04_senha_boa_e_aceita():
    assert validar_senha(SENHA_BOA) == SENHA_BOA


@pytest.mark.parametrize(
    "senha",
    [
        "Mariana#2026x",          # contém o nome de usuário
        "x#MARIANA2026",          # sem diferenciar maiúsculas
        "Mariana.Souza#26",       # contém a parte local do e-mail
        "A1!mariana.souza@ex.com",  # contém o e-mail inteiro
    ],
)
def test_t04_senha_com_identidade_e_recusada(senha):
    assert contem_identidade(senha, "mariana", "mariana.souza@ex.com")


def test_t04_trecho_curto_nao_gera_falso_positivo():
    # Nome de 2 letras ("jo") não deve impedir senhas que o contenham por acaso
    assert not contem_identidade("Joia#Rara2026", "jo", "jo@ex.com")


def test_t04_cadastro_recusa_senha_com_nome_de_usuario():
    with pytest.raises(ValidationError) as erro:
        UsuarioCriar(nome_usuario="mariana", email="m@ex.com", senha="Mariana#2026x")
    assert "nome de usuário" in str(erro.value)


def test_t04_cadastro_aceita_senha_valida():
    dados = UsuarioCriar(nome_usuario="mariana", email="m@ex.com", senha=SENHA_BOA)
    assert dados.senha == SENHA_BOA


def test_t04_senha_gerada_para_o_admin_cumpre_a_politica():
    senhas = {gerar_senha_aleatoria() for _ in range(50)}
    assert len(senhas) == 50, "a senha gerada precisa ser aleatória"
    for senha in senhas:
        assert len(senha) == 24
        assert validar_senha(senha) == senha
        assert not contem_identidade(senha, "admin", "admin@sealauth.local")


# ------- Formato do nome de usuário e do e-mail (E10) -------------
@pytest.mark.parametrize(
    "nome, email",
    [
        ("an", "ana@exemplo.com"),  # nome curto
        ("a" * 33, "ana@exemplo.com"),  # nome longo
        ("ana silva", "ana@exemplo.com"),  # espaço
        ("<script>", "ana@exemplo.com"),  # caracteres fora do padrão
        ("ana", "nao-e-um-email"),
        ("ana", "ana@"),
        ("ana", "a" * 250 + "@exemplo.com"),  # e-mail acima de 254 caracteres
    ],
)
def test_t04_nome_e_email_fora_do_formato_sao_recusados(nome, email):
    with pytest.raises(ValidationError):
        UsuarioCriar(nome_usuario=nome, email=email, senha=SENHA_BOA)


def test_t04_nome_e_email_validos_sao_aceitos():
    dados = UsuarioCriar(nome_usuario="ana.silva_2", email="ana.silva@exemplo.com", senha=SENHA_BOA)
    assert (dados.nome_usuario, dados.email) == ("ana.silva_2", "ana.silva@exemplo.com")
