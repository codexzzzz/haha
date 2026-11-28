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

# Сборка zsign (исходники в актуальном репозитории zhlynn/zsign находятся в src/ и src/common/)
RUN git clone --depth 1 https://github.com/zhlynn/zsign.git /tmp/zsign \
    && cd /tmp/zsign \
    && if [ -d "src" ]; then \
         g++ src/*.cpp src/common/*.cpp -Isrc -lcrypto -O3 -o /usr/local/bin/zsign; \
       else \
         g++ *.cpp common/*.cpp -lcrypto -O3 -o /usr/local/bin/zsign; \
       fi \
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
