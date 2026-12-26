FROM devlikeapro/waha@sha256:1c2fa502d42b62ba10ee9b623a8090469d6baa47b82b8d6ba23b2f9f8e39341e AS whatsapp_media

# Use a imagem oficial do Python que já suporta Playwright ou uma base leve
FROM python:3.12-slim

# Dependências do Chromium/Playwright
RUN apt-get update && apt-get install -y \
    wget \
    gnupg \
    libglib2.0-0 \
    libnss3 \
    libnspr4 \
    libatk1.0-0 \
    libatk-bridge2.0-0 \
    libcups2 \
    libdrm2 \
    libxkbcommon0 \
    libxcomposite1 \
    libxdamage1 \
    libxext6 \
    libxfixes3 \
    libxrandr2 \
    libgbm1 \
    libpango-1.0-0 \
    libcairo2 \
    libasound2 \
    libgtk-3-0 \
    libx11-xcb1 \
    fonts-liberation \
    xdg-utils \
    && rm -rf /var/lib/apt/lists/*

COPY --from=whatsapp_media /usr/local/bin/node /usr/local/bin/node
COPY --from=whatsapp_media /app/node_modules /opt/whatsapp-media/node_modules

WORKDIR /app

# Copiar apenas os requisitos primeiro para aproveitar o cache do Docker
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Instalar os navegadores do Playwright
RUN playwright install chromium

# Criar o diretório de dados
RUN mkdir -p /app/data

# Copiar o restante do código
COPY . .
RUN test -s backend/worker/status_template.png

# Comando para rodar o bot
CMD ["python", "run.py"]
