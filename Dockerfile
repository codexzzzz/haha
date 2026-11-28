FROM python:3.11-slim-bookworm

# Установка системных зависимостей для компиляции zsign и работы с сертификатами
RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    g++ \
    make \
    cmake \
    libssl-dev \
    unzip \
    zip \
    ca-certificates \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Сборка zsign из исходников (быстрый и надежный подписыватель IPA для Linux)
RUN git clone https://github.com/zhlynn/zsign.git /tmp/zsign \
    && cd /tmp/zsign \
    && g++ *.cpp common/*.cpp -lcrypto -O3 -o /usr/local/bin/zsign \
    && rm -rf /tmp/zsign

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Создаем директории для временных файлов и раздачи подписанных IPA
RUN mkdir -p /app/signed_ipas /app/temp_certs

# Railway прокидывает переменную PORT, по умолчанию 8080
EXPOSE 8080

CMD ["python", "main.py"]
