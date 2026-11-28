FROM python:3.11-slim-bookworm

# Установка системных зависимостей для компиляции zsign и работы с сертификатами
RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    g++ \
    gcc \
    make \
    cmake \
    libssl-dev \
    zlib1g-dev \
    unzip \
    zip \
    ca-certificates \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Сборка zsign с включением C++ (.cpp) и C (.c) исходников minizip
RUN git clone --depth 1 https://github.com/zhlynn/zsign.git /tmp/zsign \
    && cd /tmp/zsign \
    && if [ -f "CMakeLists.txt" ]; then \
         cmake -B build && cmake --build build -j"$(nproc)" && cp build/zsign /usr/local/bin/zsign; \
       elif [ -f "Makefile" ]; then \
         make -j"$(nproc)" && cp zsign /usr/local/bin/zsign; \
       elif [ -d "src" ]; then \
         g++ $(find src -name "*.cpp") $(find src -name "*.c") -Isrc -Isrc/common -Isrc/third-party/minizip -lcrypto -lz -pthread -O3 -o /usr/local/bin/zsign; \
       else \
         g++ $(find . -maxdepth 3 -name "*.cpp") $(find . -maxdepth 3 -name "*.c") -lcrypto -lz -pthread -O3 -o /usr/local/bin/zsign; \
       fi \
    && chmod +x /usr/local/bin/zsign \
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
