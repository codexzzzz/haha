# SideInstaller Telegram Signer Bot (Railway Ready)

## Что в архиве:
- `main.py` — Telegram-бот (aiogram 3) + встроенный OTA-сервер (`itms-services://`) для прямой установки IPA через Safari.
- `apple_signer.py` — модуль генерации RSA-ключей, CSR, ротации Anisette-серверов и подписи IPA через `zsign`.
- `Dockerfile` — собирает окружение с компилятором C++ и утилитой `zsign` для мгновенной подписи IPA на Linux.
- `requirements.txt` — зависимости Python.

## Как задеплоить на Railway:
1. Создайте репозиторий на GitHub и загрузите туда все файлы из этого архива **вместе с вашим файлом `sideinstaller.ipa`** (он должен лежать в корне рядом с `main.py`).
2. На Railway создайте новый проект (`Deploy from GitHub repo`). Railway автоматически подхватит `Dockerfile`.
3. В разделе **Variables** добавьте переменную:
   - `BOT_TOKEN` = токен вашего бота от `@BotFather`
4. В разделе **Settings → Networking** нажмите **Generate Domain**, чтобы Railway выдал публичный HTTPS-домен (`*.up.railway.app`). Переменную `RAILWAY_PUBLIC_DOMAIN` Railway прокинет сам.
