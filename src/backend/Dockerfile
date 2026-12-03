FROM python:3.13-slim

# Evita gravação de ficheiros .pyc no disco
ENV PYTHONDONTWRITEBYTECODE=1

# Logs no terminal
ENV PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copia o código do projeto backend
COPY . .

# Expõe a porta interna do container
EXPOSE 8000

# Sem --reload: o código é copiado para a imagem (não há volume montado), então o reload
# não tinha efeito. --proxy-headers lê o IP real do X-Forwarded-For, mas só quando a
# requisição vem de FORWARDED_ALLOW_IPS (o proxy TLS, definido no docker-compose.yml).
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]