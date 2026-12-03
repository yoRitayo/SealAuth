# Configurações lidas do ambiente (.env na raiz do projeto)
import os

from dotenv import load_dotenv

load_dotenv()


# O access token é assinado com RS256 (chaves em keys/, ver cripto.py). O segredo simétrico
# JWT_SECRET não assina nada e deixou de ser obrigatório para a API subir.
JWT_EXPIRAMENTO_MINUTOS = int(os.getenv("JWT_EXPIRAMENTO_MINUTOS", "15"))
REFRESH_TOKEN_EXPIRAMENTO_DIAS = int(os.getenv("REFRESH_TOKEN_EXPIRAMENTO_DIAS", "1"))

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

# Cookie Secure só trafega em HTTPS. Com o proxy TLS do docker-compose (https://localhost)
# o valor padrão true funciona também no ambiente local.
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "true").lower() == "true"

# Bloqueio automático após falhas de login consecutivas
LIMITE_FALHAS_LOGIN = 5
MINUTOS_BLOQUEIO_LOGIN = 15

# Rate limiting do login
LIMITE_REQUISICOES_LOGIN = 7
JANELA_RATE_LIMIT_SEGUNDOS = 60

# Rate limiting dos pedidos de e-mail (recuperação de senha e reenvio de ativação),
# por IP e por e-mail: cada pedido grava na trilha de auditoria e pode enviar e-mail
LIMITE_REQUISICOES_EMAIL = 5

# Ambiente de execução: controla o fallback de e-mail (nunca logar tokens em produção)
AMBIENTE = os.getenv("ENV", "development").strip().lower()

# URL pública do frontend: usada no CORS e nos links enviados por e-mail
FRONTEND_URL = os.getenv("FRONTEND_URL", "https://localhost")

# E-mail (ativação de conta e redefinição de senha)
SMTP_HOST = os.getenv("SMTP_HOST", "").strip()
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_SENHA = os.getenv("SMTP_SENHA", "")
SMTP_REMETENTE = os.getenv("SMTP_REMETENTE", "nao-responda@sealauth.local")

ATIVACAO_TOKEN_TTL_HORAS = int(os.getenv("ATIVACAO_TOKEN_TTL_HORAS", "24"))
REDEFINICAO_TOKEN_TTL_MINUTOS = int(os.getenv("REDEFINICAO_TOKEN_TTL_MINUTOS", "30"))
