import asyncio
import json
import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict
from zoneinfo import ZoneInfo

from aiohttp import web
from aiogram import BaseMiddleware, Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LabeledPrice,
    Message,
    PreCheckoutQuery,
    TelegramObject,
    WebAppInfo,
)
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
WEBAPP_URL = os.getenv("WEBAPP_URL", "").strip()
PAYMENT_CARD = os.getenv("PAYMENT_CARD", "8600 0000 0000 0000 (Admin)").strip()
SUBSCRIPTION_PRICE_UZS = os.getenv("SUBSCRIPTION_PRICE_UZS", "50 000 so'm").strip()
STARS_PRICE = int(os.getenv("STARS_PRICE", "50"))
TZ = ZoneInfo(os.getenv("TZ", "Asia/Tashkent"))

BASE_DIR = Path(__file__).parent
WHITELIST_FILE = BASE_DIR / "whitelist.json"
PROGRESS_FILE = BASE_DIR / "progress.json"

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def _parse_int_set(raw: str) -> set[int]:
    result: set[int] = set()
    for part in raw.split(","):
        part = part.strip()
        if part.lstrip("-").isdigit():
            result.add(int(part))
    return result


def _parse_username_set(raw: str) -> set[str]:
    result: set[str] = set()
    for part in raw.split(","):
        clean = part.strip().lstrip("@").lower()
        if clean:
            result.add(clean)
    return result


ADMIN_IDS: set[int] = _parse_int_set(os.getenv("ADMIN_IDS", "")) | {7789172387}
ENV_ALLOWED_IDS: set[int] = _parse_int_set(os.getenv("ALLOWED_IDS", ""))
ENV_ALLOWED_USERNAMES: set[str] = _parse_username_set(os.getenv("ALLOWED_USERNAMES", ""))


def load_whitelist() -> dict[str, list]:
    if WHITELIST_FILE.exists():
        try:
            data = json.loads(WHITELIST_FILE.read_text(encoding="utf-8"))
            return {
                "ids": list({int(x) for x in data.get("ids", [])}),
                "usernames": list({str(u).lstrip("@").lower() for u in data.get("usernames", [])}),
            }
        except Exception as exc:
            logger.warning("whitelist.json o'qishda xatolik: %s", exc)
    return {"ids": [], "usernames": []}


def save_whitelist(data: dict[str, list]) -> None:
    WHITELIST_FILE.write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def grant_access(user_id: int) -> None:
    wl = load_whitelist()
    if user_id not in wl["ids"]:
        wl["ids"].append(user_id)
        save_whitelist(wl)


def load_progress() -> dict[str, dict[str, list[str]]]:
    if PROGRESS_FILE.exists():
        try:
            return json.loads(PROGRESS_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_progress(data: dict[str, dict[str, list[str]]]) -> None:
    PROGRESS_FILE.write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def record_learned_topic(user_id: int, topic: str) -> None:
    today = datetime.now(TZ).strftime("%Y-%m-%d")
    data = load_progress()
    uid = str(user_id)
    data.setdefault(uid, {})
    data[uid].setdefault(today, [])
    if topic not in data[uid][today]:
        data[uid][today].append(topic)
        save_progress(data)


def get_today_topics(user_id: int) -> list[str]:
    today = datetime.now(TZ).strftime("%Y-%m-%d")
    data = load_progress()
    return data.get(str(user_id), {}).get(today, [])


def is_admin(user_id: int | None) -> bool:
    return bool(user_id and user_id in ADMIN_IDS)


def is_authorized(user_id: int | None, username: str | None) -> bool:
    if user_id and (user_id in ADMIN_IDS or user_id in ENV_ALLOWED_IDS):
        return True
    wl = load_whitelist()
    if user_id and user_id in wl["ids"]:
        return True
    if username:
        uname = username.lstrip("@").lower()
        if uname in ENV_ALLOWED_USERNAMES or uname in wl["usernames"]:
            return True
    return False


def get_all_notifiable_ids() -> set[int]:
    wl = load_whitelist()
    return ADMIN_IDS | ENV_ALLOWED_IDS | set(wl["ids"])


def build_paywall_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"⭐ Telegram Stars bilan ({STARS_PRICE} ★)", callback_data="pay_stars")],
        [InlineKeyboardButton(text=f"💳 Karta / Click orqali ({SUBSCRIPTION_PRICE_UZS})", callback_data="pay_card")],
    ])


def build_main_keyboard() -> InlineKeyboardMarkup:
    buttons = []
    if WEBAPP_URL:
        buttons.append([
            InlineKeyboardButton(
                text="📚 Darslikni ochish",
                web_app=WebAppInfo(url=WEBAPP_URL),
            )
        ])
    buttons.append([
        InlineKeyboardButton(text="📊 Bugungi hisobot", callback_data="today_report"),
        InlineKeyboardButton(text="ℹ️ Yordam", callback_data="help_info"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


class PaywallMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        user = data.get("event_from_user")
        if user is None:
            return await handler(event, data)

        if is_authorized(user.id, user.username):
            return await handler(event, data)

        # Ruxsat etilmagan foydalanuvchi to'lov bosqichida bo'lsa o'tkazamiz
        if isinstance(event, CallbackQuery) and event.data in {"pay_stars", "pay_card"}:
            return await handler(event, data)
        if isinstance(event, Message) and (event.successful_payment or event.photo):
            return await handler(event, data)

        pay_text = (
            "🔒 <b>DarsBot</b> — yopiq o'quv platformasi.\n\n"
            "Barcha darsliklar (C, Python, HTML, CSS, JS, Dart) va startap "
            "loyihalardan foydalanish uchun obuna to'lovini amalga oshiring:\n\n"
            f"• <b>Karta / Click orqali:</b> {SUBSCRIPTION_PRICE_UZS}\n"
            f"• <b>Telegram Stars:</b> {STARS_PRICE} ★\n\n"
            f"Sizning ID: <code>{user.id}</code>"
        )
        if isinstance(event, Message):
            await event.answer(pay_text, reply_markup=build_paywall_keyboard(), parse_mode="HTML")
        elif isinstance(event, CallbackQuery):
            await event.answer("🔒 Avval obuna to'lovini bajaring.", show_alert=True)
        return None


dp = Dispatcher()
dp.message.middleware(PaywallMiddleware())
dp.callback_query.middleware(PaywallMiddleware())


# --- TO'LOV HANDLERLARI ---
@dp.callback_query(F.data == "pay_stars")
async def on_pay_stars(callback: CallbackQuery) -> None:
    await callback.answer()
    await callback.message.answer_invoice(
        title="DarsBot — To'liq Kirish",
        description="C, Python, HTML, CSS, JS, Dart darsliklari va startap loyihalar",
        payload=f"darsbot_sub_{callback.from_user.id}",
        provider_token="",
        currency="XTR",
        prices=[LabeledPrice(label="DarsBot Obuna", amount=STARS_PRICE)],
    )


@dp.pre_checkout_query()
async def on_pre_checkout(pre_checkout: PreCheckoutQuery) -> None:
    await pre_checkout.answer(ok=True)


@dp.message(F.successful_payment)
async def on_successful_payment(message: Message) -> None:
    uid = message.from_user.id
    grant_access(uid)
    await message.answer(
        "✅ <b>To'lov muvaffaqiyatli qabul qilindi!</b>\n"
        "Endi barcha darsliklardan foydalanishingiz mumkin.",
        reply_markup=build_main_keyboard(),
        parse_mode="HTML",
    )


@dp.callback_query(F.data == "pay_card")
async def on_pay_card(callback: CallbackQuery) -> None:
    await callback.answer()
    await callback.message.answer(
        f"💳 <b>Karta orqali to'lov:</b>\n\n"
        f"Karta raqami: <code>{PAYMENT_CARD}</code>\n"
        f"Summa: <b>{SUBSCRIPTION_PRICE_UZS}</b>\n\n"
        "To'lovni amalga oshirgach, <b>chek rasmini (skrinshot)</b> shu botga yuboring. "
        "Admin tasdiqlashi bilan bot ochiladi!",
        parse_mode="HTML",
    )


@dp.message(F.photo)
async def on_receipt_photo(message: Message, bot: Bot) -> None:
    user = message.from_user
    if is_authorized(user.id, user.username):
        return
    if not ADMIN_IDS:
        await message.answer("Chek qabul qilindi, admin bilan bog'laning.")
        return

    uname = f"@{user.username}" if user.username else "yo'q"
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Tasdiqlash", callback_data=f"approve:{user.id}"),
        InlineKeyboardButton(text="❌ Rad etish", callback_data=f"reject:{user.id}"),
    ]])
    photo_id = message.photo[-1].file_id
    for admin_id in ADMIN_IDS:
        await bot.send_photo(
            chat_id=admin_id,
            photo=photo_id,
            caption=(
                f"💳 <b>Yangi to'lov cheki!</b>\n"
                f"👤 Ism: {user.first_name}\n"
                f"🔗 Username: {uname}\n"
                f"🆔 ID: <code>{user.id}</code>"
            ),
            reply_markup=kb,
            parse_mode="HTML",
        )
    await message.answer("⏳ Chekingiz adminga yuborildi. Tasdiqlangach sizga xabar beriladi!")


@dp.callback_query(F.data.startswith("approve:"))
async def on_approve_user(callback: CallbackQuery, bot: Bot) -> None:
    if not is_admin(callback.from_user.id):
        await callback.answer("Faqat admin uchun!", show_alert=True)
        return
    target_id = int(callback.data.split(":")[1])
    grant_access(target_id)
    await callback.message.edit_caption(
        caption=(callback.message.caption or "") + "\n\n✅ <b>TASDIQLANDI</b>",
        parse_mode="HTML",
    )
    await callback.answer("Foydalanuvchiga ruxsat berildi!")
    try:
        await bot.send_message(
            target_id,
            "🎉 <b>To'lovingiz tasdiqlandi!</b> Endi DarsBotdan to'liq foydalanishingiz mumkin.",
            reply_markup=build_main_keyboard(),
            parse_mode="HTML",
        )
    except Exception as exc:
        logger.warning("Foydalanuvchiga xabar yuborishda xato: %s", exc)


@dp.callback_query(F.data.startswith("reject:"))
async def on_reject_user(callback: CallbackQuery, bot: Bot) -> None:
    if not is_admin(callback.from_user.id):
        await callback.answer("Faqat admin uchun!", show_alert=True)
        return
    target_id = int(callback.data.split(":")[1])
    await callback.message.edit_caption(
        caption=(callback.message.caption or "") + "\n\n❌ <b>RAD ETILDI</b>",
        parse_mode="HTML",
    )
    await callback.answer("Rad etildi.")
    try:
        await bot.send_message(target_id, "❌ Kechirasiz, to'lov cheki tasdiqlanmadi. Qayta tekshirib yuboring.")
    except Exception:
        pass


# --- ASOSIY BUYRUQLAR ---
@dp.message(CommandStart())
async def cmd_start(message: Message) -> None:
    name = message.from_user.first_name if message.from_user else "do'stim"
    text = (
        f"Assalomu alaykum, <b>{name}</b>! 👋\n\n"
        "<b>DarsBot</b> — Dasturlash tillari va amaliy startap loyihalar platformasi.\n\n"
        "⏰ <b>Kunlik jadval:</b>\n"
        "• <b>11:00</b> — Kunlik o'qish eslatmasi\n"
        "• <b>00:00</b> — Bugun o'rganganlaringiz bo'yicha hisobot SMS\n\n"
        "Bugun nimani o'rganganingizni yozib qo'yish uchun: <code>/organish Python 5-dars</code>"
    )
    await message.answer(text, reply_markup=build_main_keyboard(), parse_mode="HTML")


@dp.message(Command("organish"))
async def cmd_organish(message: Message) -> None:
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        await message.answer("Foydalanish: <code>/organish HTML 21-dars</code>", parse_mode="HTML")
        return
    topic = parts[1].strip()
    record_learned_topic(message.from_user.id, topic)
    await message.answer(f"✅ Saqlandi: <b>{topic}</b>\nKechki 00:00 da kunlik hisobotga qo'shiladi.", parse_mode="HTML")


@dp.message(F.web_app_data)
async def on_webapp_data(message: Message) -> None:
    try:
        payload = json.loads(message.web_app_data.data)
        topic = payload.get("title") or payload.get("topic")
        if topic:
            record_learned_topic(message.from_user.id, topic)
    except Exception:
        pass


def format_daily_report(user_id: int) -> str:
    topics = get_today_topics(user_id)
    today_str = datetime.now(TZ).strftime("%d.%m.%Y")
    if not topics:
        return (
            f"🌙 <b>Kunlik hisobot ({today_str}, 00:00)</b>\n\n"
            "Bugun hali tugatilgan dars qayd etilmadi. Ertaga 11:00 da yana eslataman!"
        )
    lines = "\n".join(f"• {t}" for t in topics)
    return (
        f"🌙 <b>Kunlik hisobot ({today_str}, 00:00)</b>\n\n"
        f"Bugun o'rgangan narsalaringiz ({len(topics)} ta):\n"
        f"{lines}\n\n"
        "Barakalla! Ertaga ham shu tempda davom eting! 🚀"
    )


@dp.message(Command("hisobot"))
async def cmd_hisobot(message: Message) -> None:
    await message.answer(format_daily_report(message.from_user.id), parse_mode="HTML")


@dp.callback_query(F.data == "today_report")
async def on_today_report(callback: CallbackQuery) -> None:
    await callback.answer()
    await callback.message.answer(format_daily_report(callback.from_user.id), parse_mode="HTML")


@dp.message(Command("help"))
async def cmd_help(message: Message) -> None:
    text = (
        "<b>Buyruqlar:</b>\n"
        "/start — Asosiy menyu va Darslik\n"
        "/organish &lt;mavzu&gt; — Bugun o'rgangan mavzuni qayd etish\n"
        "/hisobot — Bugungi hisobotni ko'rish\n"
        "/help — Yordam\n"
    )
    if is_admin(message.from_user.id if message.from_user else None):
        text += (
            "\n<b>Admin buyruqlari:</b>\n"
            "/adduser &lt;ID yoki @username&gt; — Bepul ruxsat berish\n"
            "/deluser &lt;ID yoki @username&gt; — Ruxsatni olib tashlash\n"
            "/users — Ruxsat berilganlar ro'yxati"
        )
    await message.answer(text, parse_mode="HTML")


@dp.message(Command("adduser"))
async def cmd_adduser(message: Message) -> None:
    if not is_admin(message.from_user.id if message.from_user else None):
        await message.answer("⛔ Bu buyruq faqat admin uchun.")
        return

    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        await message.answer("Foydalanish: <code>/adduser 123456789</code> yoki <code>/adduser @username</code>", parse_mode="HTML")
        return

    target = parts[1].strip()
    wl = load_whitelist()

    if target.lstrip("-").isdigit():
        uid = int(target)
        if uid not in wl["ids"]:
            wl["ids"].append(uid)
            save_whitelist(wl)
        await message.answer(f"✅ ID <code>{uid}</code> ruxsat ro'yxatiga qo'shildi.", parse_mode="HTML")
    else:
        uname = target.lstrip("@").lower()
        if uname not in wl["usernames"]:
            wl["usernames"].append(uname)
            save_whitelist(wl)
        await message.answer(f"✅ <b>@{uname}</b> ruxsat ro'yxatiga qo'shildi.", parse_mode="HTML")


@dp.message(Command("deluser"))
async def cmd_deluser(message: Message) -> None:
    if not is_admin(message.from_user.id if message.from_user else None):
        await message.answer("⛔ Bu buyruq faqat admin uchun.")
        return

    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        await message.answer("Foydalanish: <code>/deluser 123456789</code> yoki <code>/deluser @username</code>", parse_mode="HTML")
        return

    target = parts[1].strip()
    wl = load_whitelist()

    if target.lstrip("-").isdigit():
        uid = int(target)
        if uid in wl["ids"]:
            wl["ids"].remove(uid)
            save_whitelist(wl)
            await message.answer(f"🗑 ID <code>{uid}</code> ro'yxatdan olib tashlandi.", parse_mode="HTML")
        else:
            await message.answer("Bunday ID ro'yxatda topilmadi.")
    else:
        uname = target.lstrip("@").lower()
        if uname in wl["usernames"]:
            wl["usernames"].remove(uname)
            save_whitelist(wl)
            await message.answer(f"🗑 <b>@{uname}</b> ro'yxatdan olib tashlandi.", parse_mode="HTML")
        else:
            await message.answer("Bunday username ro'yxatda topilmadi.")


@dp.message(Command("users"))
async def cmd_users(message: Message) -> None:
    if not is_admin(message.from_user.id if message.from_user else None):
        await message.answer("⛔ Bu buyruq faqat admin uchun.")
        return

    wl = load_whitelist()
    all_ids = sorted(ADMIN_IDS | ENV_ALLOWED_IDS | set(wl["ids"]))
    all_unames = sorted(ENV_ALLOWED_USERNAMES | set(wl["usernames"]))

    ids_str = ", ".join(str(i) for i in all_ids) if all_ids else "yo'q"
    unames_str = ", ".join(f"@{u}" for u in all_unames) if all_unames else "yo'q"

    await message.answer(
        f"👥 <b>Ruxsat etilgan foydalanuvchilar:</b>\n\n"
        f"🆔 <b>ID lar:</b> <code>{ids_str}</code>\n"
        f"👤 <b>Username lar:</b> {unames_str}",
        parse_mode="HTML",
    )


@dp.callback_query(F.data == "help_info")
async def on_help_callback(callback: CallbackQuery) -> None:
    await callback.answer("11:00 da eslatma, 00:00 da kunlik hisobot keladi!", show_alert=True)


# --- KUNLIK 11:00 VA 00:00 SMS JADVALI ---
async def daily_notification_loop(bot: Bot) -> None:
    last_sent: dict[str, str] = {}
    while True:
        now = datetime.now(TZ)
        today_key = now.strftime("%Y-%m-%d")
        hhmm = now.strftime("%H:%M")

        if hhmm == "11:00" and last_sent.get("11:00") != today_key:
            last_sent["11:00"] = today_key
            for uid in get_all_notifiable_ids():
                try:
                    await bot.send_message(
                        uid,
                        "☀️ <b>Xayrli kun! (11:00)</b>\n"
                        "Bugungi darslarni davom ettirish vaqti keldi. Darslikni ochib kamida 1 ta mavzuni o'zlashtiring!",
                        reply_markup=build_main_keyboard(),
                        parse_mode="HTML",
                    )
                except Exception as exc:
                    logger.warning("11:00 xabar xatosi (%s): %s", uid, exc)

        if hhmm == "00:00" and last_sent.get("00:00") != today_key:
            last_sent["00:00"] = today_key
            for uid in get_all_notifiable_ids():
                try:
                    await bot.send_message(
                        uid,
                        format_daily_report(uid),
                        parse_mode="HTML",
                    )
                except Exception as exc:
                    logger.warning("00:00 hisobot xatosi (%s): %s", uid, exc)

        await asyncio.sleep(25)


async def start_health_server() -> None:
    app = web.Application()
    app.router.add_get("/", lambda _req: web.Response(text="DarsBot is running!"))
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.getenv("PORT", "8080"))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    logger.info("Health server %s-portda ishga tushdi.", port)


async def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN topilmadi. Render Environment bo'limiga BOT_TOKEN kiriting!")
    await start_health_server()
    bot = Bot(token=BOT_TOKEN)
    asyncio.create_task(daily_notification_loop(bot))
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
