import os
import re
import uuid
import shutil
import logging
import asyncio
from aiohttp import web
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage

from apple_signer import AppleDeveloperSigner, AppleAuthError, TwoFactorRequired

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("sideinstaller-bot")

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
# Railway автоматически задает RAILWAY_PUBLIC_DOMAIN (например, my-bot.up.railway.app)
PUBLIC_DOMAIN = os.getenv("RAILWAY_PUBLIC_DOMAIN", os.getenv("PUBLIC_DOMAIN", "localhost:8080"))
BASE_URL = f"https://{PUBLIC_DOMAIN}" if not PUBLIC_DOMAIN.startswith("http") else PUBLIC_DOMAIN
PORT = int(os.getenv("PORT", 8080))

BASE_IPA_PATH = os.path.join(os.path.dirname(__file__), "sideinstaller.ipa")
SIGNED_DIR = os.path.join(os.path.dirname(__file__), "signed_ipas")
TEMP_DIR = os.path.join(os.path.dirname(__file__), "temp_certs")

os.makedirs(SIGNED_DIR, exist_ok=True)
os.makedirs(TEMP_DIR, exist_ok=True)

# Словарь метаданных активных сборок: {build_id: {"bundle_id": ..., "expires": ...}}
ACTIVE_BUILDS = {}

class SignStates(StatesGroup):
    waiting_for_email = State()
    waiting_for_password = State()
    waiting_for_2fa = State()
    waiting_for_udid = State()

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

# ==================== TELEGRAM BOT HANDLERS ====================

@dp.message(CommandStart())
async def cmd_start(message: types.Message, state: FSMContext):
    await state.clear()
    if not os.path.exists(BASE_IPA_PATH):
        await message.answer(
            "⚠️ <b>Внимание администратору:</b> файл <code>sideinstaller.ipa</code> еще не загружен в корень проекта!",
            parse_mode="HTML"
        )
    await message.answer(
        "🍏 <b>Генератор iOS Free Certificate & Установщик SideInstaller</b>\n\n"
        "Я выпущу бесплатный 7-дневный сертификат разработчика Apple, подпишу им <b>SideInstaller</b> "
        "и дам прямую ссылку для установки прямо через Safari (без ПК).\n\n"
        "1️⃣ Введите ваш <b>Apple ID (почту iCloud)</b>:\n"
        "<i>(Рекомендуется использовать пустой/второй Apple ID)</i>",
        parse_mode="HTML"
    )
    await state.set_state(SignStates.waiting_for_email)

@dp.message(SignStates.waiting_for_email)
async def process_email(message: types.Message, state: FSMContext):
    email = message.text.strip()
    if not re.match(r"[^@]+@[^@]+\.[^@]+", email):
        await message.answer("❌ Некорректный формат email. Попробуйте еще раз:")
        return
    await state.update_data(email=email)
    await message.answer(
        "2️⃣ Теперь введите <b>пароль от Apple ID</b>:\n"
        "<i>(Сообщение с паролем будет автоматически удалено из чата сразу после получения)</i>",
        parse_mode="HTML"
    )
    await state.set_state(SignStates.waiting_for_password)

@dp.message(SignStates.waiting_for_password)
async def process_password(message: types.Message, state: FSMContext):
    password = message.text.strip()
    # Удаляем сообщение с паролем для безопасности пользователя
    try:
        await message.delete()
    except Exception:
        pass

    data = await state.get_data()
    email = data["email"]
    status_msg = await message.answer("⏳ Подключаюсь к серверам Apple (Anisette & GSA)...")

    job_id = str(uuid.uuid4())[:8]
    work_dir = os.path.join(TEMP_DIR, job_id)
    signer = AppleDeveloperSigner(work_dir)

    try:
        await signer.authenticate_step1(email, password)
    except TwoFactorRequired as e:
        await state.update_data(session_state=e.session_data, work_dir=work_dir)
        await status_msg.edit_text(
            "🔐 <b>Требуется двухфакторная аутентификация (2FA)</b>\n\n"
            "На ваш iPhone или доверенное устройство отправлен 6-значный код подтверждения.\n"
            "Введите его сюда (только 6 цифр):",
            parse_mode="HTML"
        )
        await state.set_state(SignStates.waiting_for_2fa)
    except Exception as e:
        shutil.rmtree(work_dir, ignore_errors=True)
        await status_msg.edit_text(f"❌ <b>Ошибка авторизации:</b> {e}", parse_mode="HTML")
        await state.clear()

@dp.message(SignStates.waiting_for_2fa)
async def process_2fa(message: types.Message, state: FSMContext):
    code = message.text.strip().replace(" ", "")
    data = await state.get_data()
    session_state = data["session_state"]
    work_dir = data["work_dir"]

    status_msg = await message.answer("⚙️ Выпускаю сертификат, создаю Provisioning Profile и подписываю IPA...")
    signer = AppleDeveloperSigner(work_dir)

    try:
        # Выпуск сертификата
        p12_path, prov_path = await signer.submit_2fa_and_issue_cert(session_state, code)
        
        # Уникальный Bundle ID обязателен для Free аккаунтов, иначе Apple заблокирует регистрацию App ID
        build_id = uuid.uuid4().hex[:10]
        unique_bundle_id = f"com.sideinstaller.app.{build_id}"
        output_ipa = os.path.join(SIGNED_DIR, f"{build_id}.ipa")

        # Подпись в отдельном потоке, чтобы не блокировать event loop бота
        await asyncio.to_thread(
            signer.sign_ipa_with_zsign,
            BASE_IPA_PATH,
            output_ipa,
            p12_path,
            "123456",
            prov_path,
            unique_bundle_id
        )

        ACTIVE_BUILDS[build_id] = {
            "bundle_id": unique_bundle_id,
            "created_at": asyncio.get_event_loop().time()
        }

        # Ссылка на страницу установки (в Safari открывается по HTTPS и триггерит itms-services://)
        install_page_url = f"{BASE_URL}/install/{build_id}"

        await status_msg.edit_text(
            "✅ <b>SideInstaller успешно подписан вашим личным сертификатом!</b>\n\n"
            "📲 <b>Как установить:</b>\n"
            "1. Скопируйте ссылку ниже:\n"
            f"<code>{install_page_url}</code>\n\n"
            "2. Откройте <b>Safari</b> на iPhone и вставьте её в адресную строку.\n"
            "3. Нажмите «Установить» во всплывающем окне iOS.\n"
            "4. После загрузки перейдите в <i>Настройки → Основные → VPN и управление устройством</i> и нажмите «Доверять».\n\n"
            "⏳ <i>Срок действия сертификата: 7 дней. Ссылка активна 30 минут.</i>",
            parse_mode="HTML"
        )
    except Exception as e:
        await status_msg.edit_text(f"❌ <b>Сбой при подписи:</b>\n<code>{e}</code>", parse_mode="HTML")
    finally:
        # Удаляем приватные ключи и пароли из временной папки
        shutil.rmtree(work_dir, ignore_errors=True)
        await state.clear()

# ==================== WEB SERVER (OTA MANIFEST & IPA HOSTING) ====================

async def handle_install_page(request: web.Request):
    """HTML-страница для Safari с кнопкой и автозапуском itms-services://."""
    build_id = request.match_info["build_id"]
    if build_id not in ACTIVE_BUILDS:
        return web.Response(text="Ссылка устарела или не существует. Сгенерируйте IPA заново в боте.", status=404)

    manifest_url = f"{BASE_URL}/manifest/{build_id}.plist"
    itms_link = f"itms-services://?action=download-manifest&url={manifest_url}"

    html = f"""<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Установка SideInstaller</title>
    <style>
        body {{
            font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", sans-serif;
            background-color: #121214;
            color: #ffffff;
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            height: 100vh;
            margin: 0;
            text-align: center;
            padding: 20px;
        }}
        .card {{
            background: #1c1c1e;
            padding: 32px 24px;
            border-radius: 20px;
            max-width: 360px;
            width: 100%;
            box-shadow: 0 10px 30px rgba(0,0,0,0.5);
        }}
        h1 {{ font-size: 22px; margin-bottom: 8px; }}
        p {{ color: #8e8e93; font-size: 14px; line-height: 1.5; margin-bottom: 24px; }}
        .btn {{
            display: block;
            background: #0a84ff;
            color: white;
            text-decoration: none;
            font-weight: 600;
            padding: 14px 20px;
            border-radius: 12px;
            font-size: 16px;
        }}
        .hint {{ margin-top: 16px; font-size: 12px; color: #636366; }}
    </style>
</head>
<body>
    <div class="card">
        <h1>SideInstaller</h1>
        <p>Ваш персональный сертификат готов. Нажмите кнопку ниже, чтобы начать установку на iPhone.</p>
        <a class="btn" href="{itms_link}">Установить приложение</a>
        <div class="hint">Открывайте эту страницу только в стандартном браузере Safari</div>
    </div>
    <script>
        // Автоматический вызов окна установки iOS через 1 секунду
        setTimeout(function() {{
            window.location.href = "{itms_link}";
        }}, 1000);
    </script>
</body>
</html>"""
    return web.Response(text=html, content_type="text/html")

async def handle_manifest_plist(request: web.Request):
    """Отдает Apple OTA manifest.plist с HTTPS-ссылкой на подписанный .ipa."""
    build_id = request.match_info["build_id"]
    if build_id not in ACTIVE_BUILDS:
        return web.Response(text="Not Found", status=404)

    bundle_id = ACTIVE_BUILDS[build_id]["bundle_id"]
    ipa_url = f"{BASE_URL}/download/{build_id}.ipa"

    plist_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>items</key>
    <array>
        <dict>
            <key>assets</key>
            <array>
                <dict>
                    <key>kind</key>
                    <string>software-package</string>
                    <key>url</key>
                    <string>{ipa_url}</string>
                </dict>
            </array>
            <key>metadata</key>
            <dict>
                <key>bundle-identifier</key>
                <string>{bundle_id}</string>
                <key>bundle-version</key>
                <string>1.0</string>
                <key>kind</key>
                <string>software</string>
                <key>title</key>
                <string>SideInstaller</string>
            </dict>
        </dict>
    </array>
</dict>
</plist>"""
    return web.Response(text=plist_xml, content_type="application/xml")

async def handle_download_ipa(request: web.Request):
    """Отдает сам подписанный .ipa файл для iOS itunesstored."""
    build_id = request.match_info["build_id"]
    ipa_path = os.path.join(SIGNED_DIR, f"{build_id}.ipa")
    if not os.path.exists(ipa_path):
        return web.Response(text="IPA expired", status=404)
    return web.FileResponse(ipa_path, headers={"Content-Type": "application/octet-stream"})

async def cleanup_old_files():
    """Фоновая задача: удаляет подписанные IPA старше 30 минут, чтобы не забить диск на Railway."""
    while True:
        await asyncio.sleep(300)
        now = asyncio.get_event_loop().time()
        expired = [bid for bid, meta in ACTIVE_BUILDS.items() if now - meta["created_at"] > 1800]
        for bid in expired:
            ACTIVE_BUILDS.pop(bid, None)
            ipa_file = os.path.join(SIGNED_DIR, f"{bid}.ipa")
            if os.path.exists(ipa_file):
                os.remove(ipa_file)

async def main():
    if not BOT_TOKEN:
        raise RuntimeError("Не задана переменная окружения BOT_TOKEN!")

    app = web.Application()
    app.router.add_get("/install/{build_id}", handle_install_page)
    app.router.add_get("/manifest/{build_id}.plist", handle_manifest_plist)
    app.router.add_get("/download/{build_id}.ipa", handle_download_ipa)
    app.router.add_get("/health", lambda r: web.Response(text="OK"))

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()
    logger.info(f"OTA Web Server запущен на порту {PORT}, публичный адрес: {BASE_URL}")

    asyncio.create_task(cleanup_old_files())
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
