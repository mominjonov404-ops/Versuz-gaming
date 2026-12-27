import os, asyncio, random, logging, html, hashlib, re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import httpx
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton,
    ReplyKeyboardMarkup, KeyboardButton
)
from aiogram.enums import ChatType, ParseMode
from aiogram.client.default import DefaultBotProperties
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
from aiohttp import web

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("versuz")

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",") if x.isdigit()}
BOT_USERNAME = os.getenv("BOT_USERNAME", "versuzgame_bot").lstrip("@")
WEBHOOK_BASE_URL = os.getenv("WEBHOOK_BASE_URL", os.getenv("RENDER_EXTERNAL_URL", "")).rstrip("/")
WEBHOOK_PATH = "/telegram/webhook"
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", hashlib.sha256(BOT_TOKEN.encode()).hexdigest())
if not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", WEBHOOK_SECRET):
    raise RuntimeError("WEBHOOK_SECRET faqat harf, raqam, _ va - belgilaridan iborat bo‘lishi kerak.")
PORT = int(os.getenv("PORT", "10000"))
TZ = ZoneInfo("Asia/Tashkent")

if not BOT_TOKEN or not SUPABASE_URL or not SUPABASE_SERVICE_ROLE_KEY:
    raise RuntimeError("BOT_TOKEN, SUPABASE_URL va SUPABASE_SERVICE_ROLE_KEY sozlanishi kerak.")

GAMES = {
    "impostor": ("🕵️", "Impostor", 3, "Bir kishi yashirin impostor. Boshqalar uni aniqlaydi."),
    "mafia": ("🌙", "Mafia", 5, "Yashirin rollar, kunduzgi muhokama va ovoz berish."),
    "who_am_i": ("🎭", "Men kimman?", 2, "Har kim maxfiy personaj oladi va savollar bilan topadi."),
    "rps": ("✊", "Tosh, qaychi, qog‘oz", 2, "Barcha tanlov qiladi, bot g‘olibni aniqlaydi."),
    "two_truths": ("🤥", "Ikki haqiqat, bir yolg‘on", 3, "Uchta gapdan yolg‘onini toping."),
    "draw_guess": ("🎨", "Rasmni top", 2, "Bir o‘yinchi rasm yuboradi, boshqalar topadi."),
    "taboo": ("🤐", "Taqiqlangan so‘z", 2, "Maxfiy so‘zni taqiqlangan so‘zlarsiz tushuntiring."),
    "word_chain": ("🔤", "So‘z zanjiri", 2, "Oxirgi harfdan yangi so‘z toping."),
    "secret_number": ("🔢", "Sirli raqam", 2, "1–50 oralig‘idagi raqamni toping."),
    "emoji_guess": ("😎", "Emoji orqali top", 2, "Emoji jumboq nimani anglatishini toping."),
    "quick_answer": ("⚡", "Tezkor javob", 2, "Savolga birinchi bo‘lib to‘g‘ri javob bering."),
}
SOLO_GAMES = {"rps", "secret_number", "quick_answer", "emoji_guess", "word_chain"}
QUICK_QUESTIONS = [
    ("O‘zbekiston poytaxti qaysi shahar?", ["toshkent"]),
    ("Haftada necha kun bor?", ["7", "yetti"]),
    ("2 × 8 nechaga teng?", ["16", "o'n olti", "on olti"]),
    ("Yerning tabiiy yo‘ldoshi nima?", ["oy"]),
    ("Bir soatda necha daqiqa bor?", ["60", "oltmish"]),
]
EMOJI_PUZZLES = [
    ("🦁👑", ["qirol sher", "sher qirol", "lion king"]),
    ("🚢🧊", ["titanik", "titanic"]),
    ("🕷️🧑", ["spiderman", "o'rgimchak odam", "orgimchak odam"]),
    ("🌧️☂️", ["yomg'ir", "soyabon"]),
]
WORDS = ["anor", "kitob", "daraxt", "maktab", "telefon", "sayohat", "quyosh", "dengiz"]
CHARACTERS = ["Sherlok Xolms", "Alisher Navoiy", "Supermen", "Garri Potter", "Lionel Messi", "Tom va Jerri", "Robot", "Astronavt"]
TABOO = [
    ("Quyosh", ["issiq", "osmon", "nur"]),
    ("Kitob", ["o‘qish", "sahifa", "muqova"]),
    ("Futbol", ["to‘p", "darvoza", "gol"]),
    ("Telefon", ["qo‘ng‘iroq", "ekran", "aloqa"]),
]

class DB:
    def __init__(self):
        self.client = httpx.AsyncClient(
            base_url=f"{SUPABASE_URL}/rest/v1/",
            headers={
                "apikey": SUPABASE_SERVICE_ROLE_KEY,
                "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
                "Content-Type": "application/json",
            },
            timeout=20
        )

    async def request(self, method, table, params=None, data=None, prefer=None):
        headers = {}
        if prefer:
            headers["Prefer"] = prefer
        r = await self.client.request(method, table, params=params, json=data, headers=headers)
        if r.status_code >= 400:
            log.error("DB %s %s: %s", method, table, r.text[:600])
            r.raise_for_status()
        if not r.text:
            return []
        try:
            return r.json()
        except Exception:
            return []

    async def get(self, table, params=None):
        return await self.request("GET", table, params=params)

    async def insert(self, table, data, upsert=False):
        prefer = "return=representation"
        if upsert:
            prefer += ",resolution=merge-duplicates"
        return await self.request("POST", table, data=data, prefer=prefer)

    async def patch(self, table, params, data):
        return await self.request("PATCH", table, params=params, data=data, prefer="return=representation")

    async def close(self):
        await self.client.aclose()

db = DB()
bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()

def main_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🎮 Barcha o‘yinlar", callback_data="menu:games"),
         InlineKeyboardButton(text="🏆 Reyting", callback_data="menu:rating")],
        [InlineKeyboardButton(text="👤 Profilim", callback_data="menu:profile"),
         InlineKeyboardButton(text="🎁 Kunlik bonus", callback_data="menu:bonus")],
        [InlineKeyboardButton(text="💎 Donat", callback_data="menu:donate"),
         InlineKeyboardButton(text="💡 Taklif yuborish", callback_data="menu:suggest")],
        [InlineKeyboardButton(text="📩 Adminga murojaat", callback_data="menu:support"),
         InlineKeyboardButton(text="⚙️ Sozlamalar", callback_data="menu:settings")],
    ])

def games_keyboard():
    rows = []
    items = list(GAMES.items())
    for i in range(0, len(items), 2):
        row = []
        for key, (emoji, title, _, _) in items[i:i+2]:
            row.append(InlineKeyboardButton(text=f"{emoji} {title}", callback_data=f"gameinfo:{key}"))
        rows.append(row)
    rows.append([InlineKeyboardButton(text="⬅️ Bosh menyu", callback_data="menu:home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)

def game_action_keyboard(key, chat_id):
    if chat_id < 0:
        rows = [[InlineKeyboardButton(text="🚀 Shu guruhda xona yaratish", callback_data=f"new:{key}")]]
    else:
        rows = [[InlineKeyboardButton(text="➕ Guruhga o‘yin taklif qilish", url=f"https://t.me/{BOT_USERNAME}?startgroup={key}")]]
        if key in SOLO_GAMES:
            rows.append([InlineKeyboardButton(text="🤖 Bot bilan mashq", callback_data=f"solo:{key}")])
    rows.append([InlineKeyboardButton(text="⬅️ O‘yinlar", callback_data="menu:games")])
    return InlineKeyboardMarkup(inline_keyboard=rows)

async def ensure_user(user, private_started=None):
    payload = {
        "telegram_id": user.id,
        "username": user.username,
        "first_name": user.first_name or "",
        "last_name": user.last_name or "",
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "last_active_at": datetime.now(timezone.utc).isoformat(),
    }
    if private_started is not None:
        payload["private_started"] = private_started
    await db.insert("vg_users", payload, upsert=True)

async def ensure_group(chat):
    await db.insert("vg_groups", {
        "chat_id": chat.id,
        "title": chat.title or "",
        "updated_at": datetime.now(timezone.utc).isoformat()
    }, upsert=True)

async def log_activity(chat_id, user_id, activity_type="message"):
    now = datetime.now(timezone.utc).isoformat()
    await db.insert("vg_group_activity", {
        "chat_id": chat_id, "telegram_id": user_id,
        "activity_at": now, "activity_type": activity_type
    })
    await db.patch("vg_users", {"telegram_id": f"eq.{user_id}"}, {"last_active_at": now})

async def active_players(chat_id, minutes=60):
    since = (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()
    rows = await db.get("vg_group_activity", {
        "select": "telegram_id", "chat_id": f"eq.{chat_id}",
        "activity_at": f"gte.{since}", "limit": "200"
    })
    return len({r["telegram_id"] for r in rows})

async def send_home(target, name=""):
    text = (
        f"🎮 <b>VERSUZ GAME</b>\n"
        f"<i>PLAY • COMPETE • ENJOY</i>\n\n"
        f"Salom, {html.escape(name or 'o‘yinchi')}! 👋\n"
        f"Do‘stlaringni yig‘, o‘yinni tanla va kim eng zo‘r ekanini isbotla!\n\n"
        f"🔥 <b>11 ta qiziqarli o‘yin</b>\n"
        f"👥 Guruhda do‘stlar bilan\n"
        f"🤖 Ayrim o‘yinlarda botga qarshi\n"
        f"🏆 Ochko va reyting uchun bellash!"
    )
    await target.answer(text, reply_markup=main_keyboard())

@dp.message(CommandStart())
async def start(message: Message):
    await ensure_user(message.from_user, private_started=True if message.chat.type == ChatType.PRIVATE else None)
    if message.chat.type == ChatType.PRIVATE:
        await send_home(message, message.from_user.first_name)
    else:
        await message.answer("🎮 VERSUZ GAME tayyor! O‘yinni boshlash uchun /play buyrug‘ini yuboring.")

@dp.message(Command("help"))
async def help_cmd(message: Message):
    await message.answer(
        "🎮 <b>VERSUZ GAME yordam</b>\n\n"
        "Guruhda: /play — o‘yin tanlash\n"
        "/rules — o‘yin qoidalari\n"
        "/endgame — faol o‘yinni yakunlash (tashkilotchi)\n"
        "Shaxsiy chatda /start — menyu\n\n"
        "Maxfiy rollar va topshiriqlar bot orqali lichkaga yuboriladi. "
        "Buning uchun avval botga /start bosgan bo‘lishingiz kerak."
    )

@dp.message(Command("rules"))
async def rules(message: Message):
    await message.answer("🎮 O‘yinlar ro‘yxatini ko‘rish uchun /play buyrug‘ini yuboring.")

@dp.message(Command("endgame"))
async def end_game_command(message: Message):
    if message.chat.type == ChatType.PRIVATE:
        await message.answer("Bu buyruq guruhdagi faol o‘yinni yakunlaydi."); return
    rows=await db.get("vg_games", {"select":"*", "chat_id":f"eq.{message.chat.id}", "status":"eq.active", "order":"created_at.desc", "limit":"1"})
    if not rows:
        await message.answer("Faol o‘yin topilmadi."); return
    game=rows[0]
    if message.from_user.id!=game["host_telegram_id"] and message.from_user.id not in ADMIN_IDS:
        await message.answer("Faqat tashkilotchi yoki admin o‘yinni yakunlay oladi."); return
    await db.patch("vg_games", {"id":f"eq.{game['id']}"}, {"status":"finished", "finished_at":datetime.now(timezone.utc).isoformat()})
    await message.answer("🏁 O‘yin tashkilotchi tomonidan yakunlandi.")

@dp.message(Command("play"))
async def play(message: Message):
    if message.chat.type == ChatType.PRIVATE:
        await message.answer("O‘yinni guruhda boshlash uchun botni guruhga qo‘shing va guruhda /play yuboring.")
        return
    await ensure_user(message.from_user)
    await ensure_group(message.chat)
    await log_activity(message.chat.id, message.from_user.id, "command")
    await message.answer("🎮 <b>Qaysi o‘yinni boshlaymiz?</b>\nQuyidan tanlang:", reply_markup=games_keyboard())

@dp.callback_query(F.data == "menu:home")
async def menu_home(call: CallbackQuery):
    await call.answer()
    await send_home(call.message, call.from_user.first_name)

@dp.callback_query(F.data == "menu:games")
async def menu_games(call: CallbackQuery):
    await call.answer()
    await call.message.edit_text("🎮 <b>VERSUZ GAME — O‘YINLAR</b>\nO‘yin turini tanlang:", reply_markup=games_keyboard())

async def game_is_enabled(key):
    rows=await db.get("vg_settings", {"select":"value", "key":f"eq.game_enabled:{key}", "limit":"1"})
    return bool(rows[0].get("value",{}).get("enabled",True)) if rows else True

@dp.callback_query(F.data.startswith("gameinfo:"))
async def game_info(call: CallbackQuery):
    key = call.data.split(":", 1)[1]
    if key not in GAMES:
        await call.answer("O‘yin topilmadi.", show_alert=True)
        return
    emoji, title, minimum, desc = GAMES[key]
    if not await game_is_enabled(key):
        await call.answer("Bu o‘yin admin tomonidan vaqtincha o‘chirilgan.", show_alert=True); return
    await call.answer()
    solo_hint = "🤖 Yakka tartibda botga qarshi mashq ham mavjud." if key in SOLO_GAMES else "👥 Bu o‘yin faqat guruhda o‘ynaladi."
    await call.message.edit_text(
        f"{emoji} <b>{html.escape(title)}</b>\n\n{desc}\n\n"
        f"👥 Kamida {minimum} nafar o‘yinchi kerak.\n{solo_hint}",
        reply_markup=game_action_keyboard(key, call.message.chat.id)
    )

@dp.callback_query(F.data.startswith("menu:"))
async def menu_pages(call: CallbackQuery):
    page = call.data.split(":", 1)[1]
    await call.answer()
    if page == "profile":
        rows = await db.get("vg_users", {"select":"*", "telegram_id":f"eq.{call.from_user.id}", "limit":"1"})
        u = rows[0] if rows else {}
        await call.message.edit_text(
            f"👤 <b>Profil</b>\n\n"
            f"Ism: {html.escape(call.from_user.full_name)}\n"
            f"🏆 Ochko: {u.get('total_points',0)}\n"
            f"🎮 O‘yinlar: {u.get('games_played',0)}\n"
            f"🥇 G‘alabalar: {u.get('wins',0)}\n"
            f"📉 Mag‘lubiyatlar: {u.get('losses',0)}",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ Menyu", callback_data="menu:home")]])
        )
    elif page == "rating":
        rows = await db.get("vg_users", {"select":"telegram_id,first_name,total_points,wins", "order":"total_points.desc", "limit":"10"})
        text = "🏆 <b>VERSUZ GAME — TOP 10</b>\n\n"
        for i, r in enumerate(rows, 1):
            text += f"{i}. {html.escape(r.get('first_name') or 'O‘yinchi')} — <b>{r.get('total_points',0)}</b> ochko\n"
        await call.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ Menyu", callback_data="menu:home")]]))
    elif page == "bonus":
        today = datetime.now(TZ).date().isoformat()
        exists = await db.get("vg_daily_claims", {"select":"telegram_id", "telegram_id":f"eq.{call.from_user.id}", "claim_date":f"eq.{today}", "limit":"1"})
        if exists:
            msg = "🎁 Bugungi bonusingizni allaqachon olgansiz. Ertaga yana keling!"
        else:
            points = random.randint(5, 15)
            await db.insert("vg_daily_claims", {"telegram_id":call.from_user.id,"claim_date":today,"points":points})
            rows = await db.get("vg_users", {"select":"total_points","telegram_id":f"eq.{call.from_user.id}","limit":"1"})
            current = rows[0]["total_points"] if rows else 0
            await db.patch("vg_users", {"telegram_id":f"eq.{call.from_user.id}"}, {"total_points":current+points})
            msg = f"🎉 Tabriklaymiz! Sizga <b>{points} ochko</b> bonus berildi."
        await call.message.edit_text(msg, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ Menyu", callback_data="menu:home")]]))
    elif page == "donate":
        settings = await db.get("vg_settings", {"select":"value","key":"eq.donation_info","limit":"1"})
        info = settings[0]["value"] if settings else {"enabled":False}
        if info.get("enabled"):
            msg = "💎 <b>VERSUZ GAME'ni qo‘llab-quvvatlash</b>\n\n" + html.escape(info.get("text",""))
        else:
            msg = "💎 <b>Donat</b>\n\nDonat rekvizitlari hozircha sozlanmagan. Keyinroq qayta tekshiring."
        await call.message.edit_text(msg, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ Menyu", callback_data="menu:home")]]))
    elif page in ("support", "suggest"):
        await call.message.answer(
            "Xabaringizni bitta xabar qilib yuboring. U bosh adminga yetkaziladi.\n"
            "Bekor qilish uchun /cancel yuboring."
        )
        PENDING[call.from_user.id] = "support" if page == "support" else "suggestion"
    elif page == "settings":
        await call.message.edit_text(
            "⚙️ <b>Sozlamalar</b>\n\nTilni tanlang:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🇺🇿 O‘zbekcha", callback_data="lang:uz"),
                 InlineKeyboardButton(text="🇷🇺 Русский", callback_data="lang:ru")],
                [InlineKeyboardButton(text="⬅️ Menyu", callback_data="menu:home")]
            ])
        )

@dp.callback_query(F.data.startswith("lang:"))
async def set_lang(call: CallbackQuery):
    lang = call.data.split(":")[1]
    await db.patch("vg_users", {"telegram_id":f"eq.{call.from_user.id}"}, {"language":lang})
    await call.answer("Til saqlandi.")
    await send_home(call.message, call.from_user.first_name)

PENDING = {}
SOLO = {}

@dp.message(Command("cancel"))
async def cancel(message: Message):
    PENDING.pop(message.from_user.id, None)
    SOLO.pop(message.from_user.id, None)
    await message.answer("Bekor qilindi.")

@dp.message(F.chat.type == ChatType.PRIVATE, F.text, ~F.text.startswith("/"))
async def private_text(message: Message):
    state = PENDING.get(message.from_user.id)
    if not state:
        who_rows=await db.get("vg_game_players", {"select":"game_id,private_data", "telegram_id":f"eq.{message.from_user.id}", "private_role":"eq.character", "order":"joined_at.desc", "limit":"5"})
        for who in who_rows:
            game_rows=await db.get("vg_games", {"select":"*", "id":f"eq.{who['game_id']}", "status":"eq.active", "game_key":"eq.who_am_i", "limit":"1"})
            if not game_rows: continue
            private_data=who.get("private_data") or {}
            character=private_data.get("character", "")
            if private_data.get("solved"): continue
            guess=" ".join((message.text or "").lower().strip().split())
            answer=" ".join(character.lower().strip().split())
            if guess == answer:
                private_data["solved"]=True
                await db.patch("vg_game_players", {"game_id":f"eq.{who['game_id']}", "telegram_id":f"eq.{message.from_user.id}"}, {"private_data":private_data,"status":"won"})
                await db.insert("vg_game_results", {"game_id":who["game_id"],"telegram_id":message.from_user.id,"result":"win","points":8})
                await add_points(message.from_user.id,8,win=True)
                await message.answer("🎉 To‘g‘ri topdingiz! +8 ochko")
                await bot.send_message(game_rows[0]["chat_id"], f"🎭 <a href='tg://user?id={message.from_user.id}'>O‘yinchi</a> o‘z personajini topdi!")
                remaining=await db.get("vg_game_players", {"select":"telegram_id,status", "game_id":f"eq.{who['game_id']}"})
                if remaining and all(x["status"] in ("won","left") for x in remaining):
                    await db.patch("vg_games", {"id":f"eq.{who['game_id']}"}, {"status":"finished","finished_at":datetime.now(timezone.utc).isoformat()})
                    await bot.send_message(game_rows[0]["chat_id"], "🏁 Barcha o‘yinchilar personajlarini topdi. O‘yin yakunlandi!")
            else:
                await message.answer(f"❌ Hali emas. Maslahat: ismingiz <b>{character[:1].upper()}</b> harfidan boshlanadi.")
            return
        solo = SOLO.get(message.from_user.id)
        if not solo:
            return
        text = (message.text or "").strip().lower()
        key = solo.get("key")
        if key == "secret_number":
            try: guess = int(text)
            except ValueError:
                await message.answer("Faqat 1 dan 50 gacha butun son yuboring."); return
            if not 1 <= guess <= 50:
                await message.answer("Son 1–50 oralig‘ida bo‘lishi kerak."); return
            solo["tries"] = solo.get("tries",0)+1
            if guess == solo["number"]:
                SOLO.pop(message.from_user.id,None); await add_points(message.from_user.id,10,win=True)
                await message.answer(f"🎉 To‘g‘ri! {solo['tries']} urinishda topdingiz. +10 ochko!")
            else: await message.answer("⬆️ Kattaroq son!" if guess < solo["number"] else "⬇️ Kichikroq son!")
            return
        if key in ("quick_answer","emoji_guess"):
            if text in [str(x).lower() for x in solo.get("answers",[])]:
                SOLO.pop(message.from_user.id,None); await add_points(message.from_user.id,5,win=True)
                await message.answer("✅ To‘g‘ri javob! +5 ochko")
            else: await message.answer("❌ Hali topilmadi. Yana urinib ko‘ring.")
            return
        if key == "word_chain":
            word=text.replace(" ",""); last=solo.get("last","")
            if not word.isalpha() or len(word)<2 or word in solo.get("used",[]) or (last and word[0]!=last):
                await message.answer(f"So‘z {last.upper()} harfidan boshlansin, takrorlanmasin."); return
            solo["used"].append(word); solo["last"]=word[-1]
            await add_score_only(message.from_user.id,1)
            bot_word=next((w for w in WORDS if w[0]==solo["last"] and w not in solo["used"]),None)
            if bot_word:
                solo["used"].append(bot_word); solo["last"]=bot_word[-1]
                await message.answer(f"✅ Siz: {word}\n🤖 Bot: {bot_word}\nKeyingi so‘z <b>{solo['last'].upper()}</b> harfidan boshlansin.")
            else:
                SOLO.pop(message.from_user.id,None); await add_points(message.from_user.id,5,win=True)
                await message.answer(f"🤖 Bot mos so‘z topolmadi. Siz yutdingiz! +5 bonus")
            return
        return
    if state == "broadcast" and message.from_user.id in ADMIN_IDS:
        PENDING.pop(message.from_user.id, None)
        rows = await db.insert("vg_broadcasts", {
            "created_by": message.from_user.id, "target_type": "all",
            "message": message.text[:4000], "status": "queued"
        })
        await message.answer(f"✅ Reklama navbatga qo‘shildi. ID: {rows[0]['id'] if rows else '—'}")
        return
    if state.startswith("reply:") and message.from_user.id in ADMIN_IDS:
        PENDING.pop(message.from_user.id, None)
        ticket_id=state.split(":",1)[1]
        tickets=await db.get("vg_support_messages", {"select":"*", "id":f"eq.{ticket_id}", "limit":"1"})
        if not tickets:
            await message.answer("Murojaat topilmadi."); return
        ticket=tickets[0]
        try:
            await bot.send_message(ticket["telegram_id"], "📩 <b>Admin javobi</b>\n\n"+html.escape(message.text[:3500]))
            await db.patch("vg_support_messages", {"id":f"eq.{ticket_id}"}, {"status":"answered", "admin_reply":message.text[:4000], "replied_at":datetime.now(timezone.utc).isoformat()})
            await message.answer("✅ Javob foydalanuvchiga yuborildi.")
        except Exception:
            await message.answer("⚠️ Foydalanuvchiga xabar yuborilmadi. U botni bloklagan bo‘lishi mumkin.")
        return
    if state == "donate" and message.from_user.id in ADMIN_IDS:
        PENDING.pop(message.from_user.id, None)
        parts = message.text.split("|", 1)
        enabled = parts[0].strip().lower() in ("ha", "yes", "true", "1", "on")
        body = parts[1].strip() if len(parts) > 1 else ""
        await db.insert("vg_settings", {"key":"donation_info", "value":{"enabled":enabled,"text":body}}, upsert=True)
        await message.answer("✅ Donat bo‘limi sozlamasi saqlandi.")
        return
    PENDING.pop(message.from_user.id, None)
    category = "suggestion" if state == "suggestion" else "support"
    rows = await db.insert("vg_support_messages", {
        "telegram_id": message.from_user.id, "category": category,
        "message": message.text[:4000]
    })
    record_id = rows[0]["id"] if rows else "?"
    delivered = 0
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id,
                f"📩 <b>Yangi murojaat</b>\nTuri: {category}\n"
                f"Foydalanuvchi: {html.escape(message.from_user.full_name)} "
                f"(@{html.escape(message.from_user.username or 'username yo‘q')})\n"
                f"ID: <code>{message.from_user.id}</code>\n"
                f"Murojaat: {html.escape(message.text[:3500])}\nTicket: <code>{record_id}</code>")
            delivered += 1
        except Exception:
            log.exception("Admin xabarini yuborib bo‘lmadi")
    if delivered:
        await message.answer("✅ Xabaringiz adminga yuborildi. Rahmat!")
    else:
        await message.answer("⚠️ Xabar saqlandi, lekin adminlarga yetkazilmadi. Keyinroq qayta urinib ko‘ring.")

def admin_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📊 Statistika", callback_data="admin:stats"),
         InlineKeyboardButton(text="📩 Murojaatlar", callback_data="admin:support")],
        [InlineKeyboardButton(text="📢 Reklama yuborish", callback_data="admin:broadcast"),
         InlineKeyboardButton(text="💎 Donat sozlash", callback_data="admin:donate")],
        [InlineKeyboardButton(text="🎮 O‘yinlarni boshqarish", callback_data="admin:games")]
    ])

async def admin_games_keyboard():
    rows=[]
    for key,(emoji,title,_,_) in GAMES.items():
        enabled=await game_is_enabled(key)
        status="🟢 Yoqilgan" if enabled else "🔴 O‘chirilgan"
        rows.append([InlineKeyboardButton(text=f"{emoji} {title} — {status}", callback_data=f"admin_toggle:{key}")])
    rows.append([InlineKeyboardButton(text="⬅️ Admin panel", callback_data="admin:back")])
    return InlineKeyboardMarkup(inline_keyboard=rows)

@dp.message(Command("admin"))
async def admin_panel(message: Message):
    if message.from_user.id not in ADMIN_IDS:
        return
    await message.answer("🛠 <b>VERSUZ GAME — ADMIN PANEL</b>", reply_markup=admin_keyboard())

@dp.callback_query(F.data.startswith("admin:"))
async def admin_actions(call: CallbackQuery):
    if call.from_user.id not in ADMIN_IDS:
        await call.answer("Ruxsat yo‘q.", show_alert=True)
        return
    action = call.data.split(":")[1]
    await call.answer()
    if action == "stats":
        users = await db.get("vg_users", {"select":"telegram_id","limit":"10000"})
        groups = await db.get("vg_groups", {"select":"chat_id","limit":"10000"})
        games = await db.get("vg_games", {"select":"id","limit":"10000"})
        await call.message.answer(f"📊 <b>Statistika</b>\n👤 Foydalanuvchilar: {len(users)}\n👥 Guruhlar: {len(groups)}\n🎮 O‘yin sessiyalari: {len(games)}")
    elif action == "support":
        rows = await db.get("vg_support_messages", {"select":"*","status":"eq.new","order":"created_at.desc","limit":"15"})
        if not rows:
            await call.message.answer("Hozircha yangi murojaatlar yo‘q.")
        else:
            for r in rows:
                await call.message.answer(
                    f"📩 <b>{r['category']}</b>\nID: <code>{r['id']}</code>\n"
                    f"User: <code>{r['telegram_id']}</code>\n{html.escape(r['message'][:3000])}",
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="↩️ Javob berish", callback_data=f"support_reply:{r['id']}")]])
                )
    elif action == "broadcast":
        PENDING[call.from_user.id] = "broadcast"
        await call.message.answer("📢 Reklama matnini yuboring. Bekor qilish: /cancel")
    elif action == "donate":
        PENDING[call.from_user.id] = "donate"
        await call.message.answer("Donat bo‘limi uchun matn yuboring. Format: faol|matn. Masalan: ha|Loyiha rivojiga hissa qo‘shing...")
    elif action == "games":
        await call.message.answer("🎮 O‘yinlarni yoqish/o‘chirish:", reply_markup=await admin_games_keyboard())
    elif action == "back":
        await call.message.answer("🛠 <b>VERSUZ GAME — ADMIN PANEL</b>", reply_markup=admin_keyboard())


@dp.callback_query(F.data.startswith("admin_toggle:"))
async def admin_toggle_game(call: CallbackQuery):
    if call.from_user.id not in ADMIN_IDS:
        await call.answer("Ruxsat yo‘q.",show_alert=True); return
    key=call.data.split(":",1)[1]
    if key not in GAMES:
        await call.answer("O‘yin topilmadi.",show_alert=True); return
    enabled=not await game_is_enabled(key)
    await db.insert("vg_settings", {"key":f"game_enabled:{key}","value":{"enabled":enabled}},upsert=True)
    await call.answer("O‘yin yoqildi." if enabled else "O‘yin o‘chirildi.")
    await call.message.edit_reply_markup(reply_markup=await admin_games_keyboard())

@dp.callback_query(F.data.startswith("support_reply:"))
async def support_reply_start(call: CallbackQuery):
    if call.from_user.id not in ADMIN_IDS:
        await call.answer("Ruxsat yo‘q.",show_alert=True); return
    ticket_id=call.data.split(":",1)[1]
    tickets=await db.get("vg_support_messages", {"select":"id", "id":f"eq.{ticket_id}", "limit":"1"})
    if not tickets:
        await call.answer("Murojaat topilmadi.",show_alert=True); return
    PENDING[call.from_user.id]=f"reply:{ticket_id}"
    await call.answer()
    await call.message.answer("Foydalanuvchiga yuboriladigan javobni yozing. Bekor qilish: /cancel")

@dp.message(F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}))
async def group_activity(message: Message):
    if message.from_user and not message.from_user.is_bot:
        await ensure_user(message.from_user)
        await ensure_group(message.chat)
        await log_activity(message.chat.id, message.from_user.id)
    if not message.from_user:
        return
    await handle_group_game_message(message)


@dp.callback_query(F.data.startswith("solo:"))
async def solo_game(call: CallbackQuery):
    key = call.data.split(":", 1)[1]
    if key not in GAMES:
        await call.answer("O‘yin topilmadi.", show_alert=True)
        return
    if not await game_is_enabled(key):
        await call.answer("Bu o‘yin vaqtincha o‘chirilgan.", show_alert=True); return
    if call.message.chat.type != ChatType.PRIVATE:
        await call.answer("Bot bilan mashq qilish uchun shaxsiy chatni oching.", show_alert=True)
        return
    await ensure_user(call.from_user, private_started=True)
    if key in ("mafia", "impostor", "draw_guess", "two_truths", "taboo", "who_am_i"):
        await call.answer("Bu o‘yin do‘stlar bilan guruhda o‘ynaladi.", show_alert=True)
        return
    if key == "rps":
        SOLO[call.from_user.id] = {"key":"rps"}
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="✊ Tosh", callback_data="solo_rps:rock"), InlineKeyboardButton(text="✂️ Qaychi", callback_data="solo_rps:scissors"), InlineKeyboardButton(text="📄 Qog‘oz", callback_data="solo_rps:paper")]])
        await call.message.answer("🤖 Botga qarshi tanlov qiling:", reply_markup=kb)
    elif key == "secret_number":
        number = random.randint(1, 50)
        SOLO[call.from_user.id] = {"key":"secret_number", "number":number, "tries":0}
        await call.message.answer("🔢 Men 1–50 oralig‘ida son o‘yladim. Taxminingizni yuboring.")
    elif key == "quick_answer":
        question, answers = random.choice(QUICK_QUESTIONS)
        SOLO[call.from_user.id] = {"key":"quick_answer", "answers":answers}
        await call.message.answer(f"⚡ <b>Tezkor savol</b>\n{question}\nJavobni yozing!")
    elif key == "emoji_guess":
        puzzle, answers = random.choice(EMOJI_PUZZLES)
        SOLO[call.from_user.id] = {"key":"emoji_guess", "answers":answers}
        await call.message.answer(f"😎 Bu nimani anglatadi?\n\n{puzzle}\nJavobni yozing!")
    elif key == "word_chain":
        first = random.choice(WORDS)
        SOLO[call.from_user.id] = {"key":"word_chain", "last":first[-1], "used":[first], "score":0}
        await call.message.answer(f"🔤 Boshlang‘ich so‘z: <b>{first}</b>\nEndi <b>{first[-1].upper()}</b> harfidan boshlanadigan so‘z yozing.")
    await call.answer()

@dp.callback_query(F.data.startswith("solo_rps:"))
async def solo_rps(call: CallbackQuery):
    state = SOLO.get(call.from_user.id)
    if not state or state.get("key") != "rps":
        await call.answer("Avval o‘yinni boshlang.", show_alert=True); return
    player = call.data.split(":")[1]
    computer = random.choice(["rock", "paper", "scissors"])
    names = {"rock":"Tosh", "paper":"Qog‘oz", "scissors":"Qaychi"}
    result = "Durang!" if player == computer else ("Siz yutdingiz! +5 ochko" if (player, computer) in (("rock","scissors"),("paper","rock"),("scissors","paper")) else "Bot yutdi. Keyingi safar omad!")
    if result.startswith("Siz yutdingiz"):
        await add_points(call.from_user.id, 5, win=True)
    await call.message.answer(f"Siz: {names[player]}\nBot: {names[computer]}\n<b>{result}</b>")
    await call.answer()

@dp.callback_query(F.data.startswith("new:"))
async def create_lobby(call: CallbackQuery):
    key = call.data.split(":")[1]
    if key not in GAMES:
        await call.answer("O‘yin topilmadi.", show_alert=True)
        return
    if not await game_is_enabled(key):
        await call.answer("Bu o‘yin vaqtincha o‘chirilgan.", show_alert=True); return
    if call.message.chat.type == ChatType.PRIVATE:
        await call.answer("O‘yinni guruhda boshlang.", show_alert=True)
        return
    await ensure_user(call.from_user)
    started = await db.get("vg_users", {"select":"private_started", "telegram_id":f"eq.{call.from_user.id}", "limit":"1"})
    if not started or not started[0].get("private_started"):
        await call.answer("Avval botning shaxsiy chatida /start bosing.", show_alert=True); return
    await ensure_group(call.message.chat)
    emoji, title, minimum, _ = GAMES[key]
    rows = await db.insert("vg_games", {
        "chat_id":call.message.chat.id, "game_key":key,
        "host_telegram_id":call.from_user.id, "min_players":minimum,
        "max_players":20, "status":"lobby",
        "state":{"title":title}
    })
    game_id = rows[0]["id"]
    await db.insert("vg_game_players", {"game_id":game_id,"telegram_id":call.from_user.id})
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🙋 O‘yinga qo‘shilish", callback_data=f"join:{game_id}")],
        [InlineKeyboardButton(text="🚀 Boshlash", callback_data=f"start:{game_id}")],
        [InlineKeyboardButton(text="❌ Bekor qilish", callback_data=f"cancel:{game_id}")]
    ])
    await call.message.answer(
        f"{emoji} <b>{html.escape(title)}</b>\n\n"
        f"🎯 O‘yin tashkilotchisi: {html.escape(call.from_user.full_name)}\n"
        f"👥 Kerakli o‘yinchilar: {minimum}+\n"
        f"🙋 Ishtirok etish uchun tugmani bosing!\n\n"
        f"🔒 Maxfiy ma'lumotlar bot lichkasiga yuboriladi. Avval /start bosing.",
        reply_markup=kb
    )
    await call.answer("O‘yin xonasi yaratildi!")

@dp.callback_query(F.data.startswith("cancel:"))
async def cancel_game(call: CallbackQuery):
    game_id=call.data.split(":",1)[1]
    rows=await db.get("vg_games", {"select":"*", "id":f"eq.{game_id}", "limit":"1"})
    if not rows or rows[0]["status"]!="lobby":
        await call.answer("Xona faol emas.",show_alert=True); return
    game=rows[0]
    if call.message.chat.id != game["chat_id"]:
        await call.answer("Bu xona boshqa guruhga tegishli.",show_alert=True); return
    if call.from_user.id!=game["host_telegram_id"] and call.from_user.id not in ADMIN_IDS:
        await call.answer("Faqat tashkilotchi bekor qila oladi.",show_alert=True); return
    await db.patch("vg_games", {"id":f"eq.{game_id}"}, {"status":"cancelled", "finished_at":datetime.now(timezone.utc).isoformat()})
    await call.message.edit_text("❌ O‘yin xonasi bekor qilindi.")
    await call.answer("Bekor qilindi.")

@dp.callback_query(F.data.startswith("join:"))
async def join_game(call: CallbackQuery):
    game_id = call.data.split(":")[1]
    user_rows = await db.get("vg_users", {"select":"private_started","telegram_id":f"eq.{call.from_user.id}","limit":"1"})
    if not user_rows or not user_rows[0].get("private_started"):
        await call.answer("Avval botning shaxsiy chatida /start bosing.", show_alert=True)
        return
    games = await db.get("vg_games", {"select":"*","id":f"eq.{game_id}","limit":"1"})
    if not games or games[0]["status"] != "lobby":
        await call.answer("Bu o‘yin xonasi faol emas.", show_alert=True)
        return
    if call.message.chat.id != games[0]["chat_id"]:
        await call.answer("Bu tugma boshqa guruh uchun.", show_alert=True); return
    players = await db.get("vg_game_players", {"select":"telegram_id","game_id":f"eq.{game_id}"})
    if any(p["telegram_id"] == call.from_user.id for p in players):
        await call.answer("Siz allaqachon qo‘shilgansiz.")
        return
    if len(players) >= games[0]["max_players"]:
        await call.answer("O‘yinchilar soni to‘ldi.", show_alert=True)
        return
    await db.insert("vg_game_players", {"game_id":game_id,"telegram_id":call.from_user.id})
    await ensure_user(call.from_user)
    await call.answer("Siz o‘yinga qo‘shildingiz!")
    await call.message.answer(f"✅ {html.escape(call.from_user.full_name)} o‘yinga qo‘shildi. Jami: {len(players)+1}")

@dp.callback_query(F.data.startswith("start:"))
async def start_game(call: CallbackQuery):
    game_id = call.data.split(":")[1]
    games = await db.get("vg_games", {"select":"*","id":f"eq.{game_id}","limit":"1"})
    if not games or games[0]["status"] != "lobby":
        await call.answer("O‘yin allaqachon boshlangan yoki topilmadi.", show_alert=True)
        return
    game = games[0]
    if call.message.chat.id != game["chat_id"]:
        await call.answer("Bu o‘yin boshqa guruhga tegishli.", show_alert=True); return
    if call.from_user.id != game["host_telegram_id"] and call.from_user.id not in ADMIN_IDS:
        await call.answer("Faqat tashkilotchi o‘yinni boshlashi mumkin.", show_alert=True)
        return
    players = await db.get("vg_game_players", {"select":"telegram_id","game_id":f"eq.{game_id}"})
    _, title, minimum, _ = GAMES[game["game_key"]]
    if len(players) < minimum:
        await call.answer(f"Kamida {minimum} o‘yinchi kerak. Hozir: {len(players)}", show_alert=True)
        return
    dm_failed=[]
    for player in players:
        uid=int(player["telegram_id"])
        try:
            await bot.send_message(uid, "🔔 VERSUZ GAME: maxfiy xabarlarni qabul qilish kanalingiz tekshirildi.")
        except Exception:
            dm_failed.append(uid)
    if dm_failed:
        await call.answer("Ayrim o‘yinchilarga lichkadan xabar yuborib bo‘lmadi.", show_alert=True)
        await call.message.answer("⚠️ O‘yin boshlanmadi. Quyidagi o‘yinchilar botni ochib /start bosishi va botni bloklamagan bo‘lishi kerak: " + ", ".join(str(x) for x in dm_failed))
        return
    await db.patch("vg_games", {"id":f"eq.{game_id}"}, {"status":"active","started_at":datetime.now(timezone.utc).isoformat()})
    await call.answer("O‘yin boshlandi!")
    try:
        await launch_game(call.message, game, [p["telegram_id"] for p in players])
        await call.message.answer(f"🚀 <b>{html.escape(title)}</b> boshlandi!")
    except Exception:
        log.exception("Game launch failed: %s", game_id)
        await db.patch("vg_games", {"id":f"eq.{game_id}"}, {"status":"cancelled", "finished_at":datetime.now(timezone.utc).isoformat()})
        await call.message.answer("⚠️ O‘yinni ishga tushirishda xatolik yuz berdi. Xona bekor qilindi; qayta urinib ko‘ring.")

async def launch_game(message, game, player_ids):
    key, game_id = game["game_key"], game["id"]
    if key == "impostor":
        word = random.choice(WORDS)
        impostor = random.choice(player_ids)
        for uid in player_ids:
            await db.patch("vg_game_players", {"game_id":f"eq.{game_id}", "telegram_id":f"eq.{uid}"}, {"private_role":"impostor" if uid==impostor else "crew", "private_data":{"word":None if uid==impostor else word}})
            try:
                await bot.send_message(uid, "🕵️ Siz <b>IMPOSTOR</b> siz! Boshqalarning so‘zini toping.")
                if uid != impostor:
                    await bot.send_message(uid, f"🔐 Maxfiy so‘z: <b>{word}</b>")
            except Exception:
                pass
        await message.answer("🕵️ Har kim lichkasini tekshirsin. So‘zga mos ishora bering, keyin kim impostor ekanini ovoz bilan aniqlang.", reply_markup=vote_keyboard(game_id, player_ids))
    elif key == "mafia":
        shuffled = player_ids[:]
        random.shuffle(shuffled)
        roles = {uid:("Mafia" if i < max(1,len(shuffled)//4) else "Tinch aholi") for i,uid in enumerate(shuffled)}
        for uid, role in roles.items():
            await db.patch("vg_game_players", {"game_id":f"eq.{game_id}", "telegram_id":f"eq.{uid}"}, {"private_role":"mafia" if role=="Mafia" else "citizen"})
            try:
                await bot.send_message(uid, f"🌙 Sizning maxfiy rolingiz: <b>{role}</b>")
            except Exception:
                pass
        await message.answer("🌙 Mafia o‘yini boshlandi! Har kim rolini lichkadan oldi. Guruhda muhokama qiling, so‘ng gumondorga ovoz bering.", reply_markup=vote_keyboard(game_id, player_ids))
    elif key == "who_am_i":
        shuffled = player_ids[:]
        random.shuffle(shuffled)
        assigned={uid:random.choice(CHARACTERS) for uid in shuffled}
        for uid, character in assigned.items():
            await db.patch("vg_game_players", {"game_id":f"eq.{game_id}", "telegram_id":f"eq.{uid}"}, {"private_role":"character", "private_data":{"character":character,"solved":False}})
        for uid, character in assigned.items():
            try:
                known_to_others="\n".join(f"• <a href='tg://user?id={other}'>O‘yinchi</a>: <b>{other_character}</b>" for other,other_character in assigned.items() if other!=uid)
                await bot.send_message(uid, "🎭 Sizga personaj biriktirildi, lekin kimligingizni aytmayman. Boshqalardan ha/yo‘q savollar so‘rang va topganingizda javobni shu botga yozing.\n\n🔐 Boshqa o‘yinchilarning personajlari:\n"+known_to_others)
            except Exception:
                log.info("Who-am-I private delivery failed for %s", uid)
        await message.answer("🎭 Har bir o‘yinchining personaji boshqalarga maxfiy yuborildi. Navbat bilan ha/yo‘q savollar bering; topganingizda botga yozing.")
    elif key == "rps":
        for uid in player_ids:
            try:
                await bot.send_message(uid, "✊ Tanlovingizni belgilang:", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                    InlineKeyboardButton(text="✊ Tosh", callback_data=f"rps:{game_id}:rock"),
                    InlineKeyboardButton(text="✂️ Qaychi", callback_data=f"rps:{game_id}:scissors"),
                    InlineKeyboardButton(text="📄 Qog‘oz", callback_data=f"rps:{game_id}:paper")
                ]]))
            except Exception:
                pass
        await message.answer("✊ Har bir o‘yinchi tanlovini bot lichkasida yuboradi. Botga /start bosmaganlar qatnasha olmaydi.")
    elif key == "two_truths":
        host=game["host_telegram_id"]
        kb=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=f"{i+1}-gap yolg‘on", callback_data=f"truthset:{game_id}:{i}")] for i in range(3)])
        try: await bot.send_message(host, "🤥 Avval yolg‘on bo‘ladigan gapni tanlang. Keyin guruhga 3 ta gapni alohida qatorlarda yuboring:", reply_markup=kb)
        except Exception: pass
        await message.answer("🤥 Tashkilotchi 3 ta gap yuboradi. Qolganlar qaysi biri yolg‘onligini tanlaydi.")
    elif key == "draw_guess":
        word=random.choice(WORDS)
        await db.patch("vg_games", {"id":f"eq.{game_id}"}, {"state":{"word":word,"answers":[word.lower()]}})
        try: await bot.send_message(game["host_telegram_id"], f"🎨 Chizishingiz kerak bo‘lgan maxfiy so‘z: <b>{word}</b>. Uni yozmasdan rasm orqali chizing va guruhga yuboring.")
        except Exception: pass
        await message.answer("🎨 Tashkilotchi maxfiy so‘zni oldi. Rasmni chizib guruhga yuboradi, qolganlar topadi.")
    elif key == "taboo":
        word, forbidden = random.choice(TABOO)
        await db.patch("vg_games", {"id":f"eq.{game_id}"}, {"state":{"word":word,"forbidden":forbidden}})
        host = game["host_telegram_id"]
        try:
            await bot.send_message(host, f"🤐 Tushuntiriladigan so‘z: <b>{word}</b>\nIshlatish mumkin bo‘lmagan so‘zlar: {', '.join(forbidden)}")
        except Exception:
            pass
        await message.answer("🤐 Tashkilotchi maxfiy so‘zni lichkadan oldi. Uni taqiqlangan so‘zlarsiz tushuntirsin!")
    elif key == "word_chain":
        first = random.choice(WORDS)
        state = {"last_word": first, "used":[first], "turn":0}
        await db.patch("vg_games", {"id":f"eq.{game_id}"}, {"state":state})
        await message.answer(f"🔤 Boshlang‘ich so‘z: <b>{first}</b>\nKeyingi so‘z <b>{first[-1].upper()}</b> harfidan boshlanishi kerak. Guruhda so‘z yozing.")
    elif key == "secret_number":
        number = random.randint(1,50)
        await db.patch("vg_games", {"id":f"eq.{game_id}"}, {"state":{"number":number}})
        await message.answer("🔢 Men 1 dan 50 gacha son o‘yladim! /guess 25 kabi taxmin yuboring.")
    elif key == "emoji_guess":
        puzzle, answers = random.choice(EMOJI_PUZZLES)
        await db.patch("vg_games", {"id":f"eq.{game_id}"}, {"state":{"answers":answers}})
        await message.answer(f"😎 Bu emoji nimani anglatadi?\n\n<tg-spoiler>{puzzle}</tg-spoiler>\nJavobni guruhga yozing.")
    elif key == "quick_answer":
        question, answers = random.choice(QUICK_QUESTIONS)
        await db.patch("vg_games", {"id":f"eq.{game_id}"}, {"state":{"answers":answers}})
        await message.answer(f"⚡ <b>Tezkor savol!</b>\n{question}\nBirinchi to‘g‘ri javob 10 ochko oladi.")

def vote_keyboard(game_id, player_ids):
    rows = []
    for uid in player_ids:
        rows.append([InlineKeyboardButton(text=f"🗳 Ovoz: {uid}", callback_data=f"vote:{game_id}:{uid}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)

@dp.callback_query(F.data.startswith("vote:"))
async def vote(call: CallbackQuery):
    _, game_id, target = call.data.split(":")
    target = int(target)
    game_rows = await db.get("vg_games", {"select":"*", "id":f"eq.{game_id}", "limit":"1"})
    if not game_rows or game_rows[0]["status"] != "active":
        await call.answer("O‘yin faol emas.", show_alert=True); return
    if call.message.chat.id != game_rows[0]["chat_id"]:
        await call.answer("Bu ovoz boshqa guruh uchun.",show_alert=True); return
    players = await db.get("vg_game_players", {"select":"telegram_id", "game_id":f"eq.{game_id}"})
    player_ids = [int(x["telegram_id"]) for x in players]
    if call.from_user.id not in player_ids or target not in player_ids:
        await call.answer("Faqat o‘yinchilar ovoz bera oladi.", show_alert=True); return
    await db.insert("vg_settings", {"key":f"vote:{game_id}:{call.from_user.id}", "value":{"target":target}}, upsert=True)
    await call.answer("Ovozingiz qabul qilindi.")
    # Count the stored vote records for this game.
    all_votes = await db.get("vg_settings", {"select":"key,value", "key":f"like.vote:{game_id}:*"})
    counts = {}
    for row in all_votes:
        try: counts[int(row["value"]["target"])] = counts.get(int(row["value"]["target"]), 0) + 1
        except Exception: pass
    if len(all_votes) >= len(player_ids):
        if counts:
            max_votes = max(counts.values())
            winners = [uid for uid, n in counts.items() if n == max_votes]
            if len(winners) == 1:
                await settle_vote_game(game_rows[0], player_ids, winners[0])
            else:
                await db.patch("vg_games", {"id":f"eq.{game_id}"}, {"status":"finished", "finished_at":datetime.now(timezone.utc).isoformat()})
                await bot.send_message(call.message.chat.id, "🗳 Ovozlar teng bo‘ldi. Bu raund durang bilan yakunlandi.")

@dp.callback_query(F.data.startswith("rps:"))
async def rps_choice(call: CallbackQuery):
    _, game_id, choice = call.data.split(":")
    if choice not in ("rock", "paper", "scissors"):
        await call.answer("Tanlov noto‘g‘ri.", show_alert=True); return
    games = await db.get("vg_games", {"select":"*", "id":f"eq.{game_id}", "limit":"1"})
    if not games or games[0]["status"] != "active":
        await call.answer("Bu raund faol emas.", show_alert=True); return
    players = await db.get("vg_game_players", {"select":"telegram_id", "game_id":f"eq.{game_id}"})
    ids = [int(x["telegram_id"]) for x in players]
    if call.from_user.id not in ids:
        await call.answer("Siz bu o‘yin ishtirokchisi emassiz.", show_alert=True); return
    await db.insert("vg_settings", {"key":f"rps:{game_id}:{call.from_user.id}", "value":{"choice":choice}}, upsert=True)
    await call.answer("Tanlovingiz saqlandi.")
    choices = await db.get("vg_settings", {"select":"key,value", "key":f"like.rps:{game_id}:*"})
    if len(choices) >= len(ids):
        values = {int(x["key"].split(":")[-1]):x["value"].get("choice") for x in choices}
        await settle_rps(games[0], ids, values)

async def add_score_only(user_id, points):
    rows=await db.get("vg_users", {"select":"total_points", "telegram_id":f"eq.{user_id}", "limit":"1"})
    if rows:
        await db.patch("vg_users", {"telegram_id":f"eq.{user_id}"}, {"total_points":max(0,rows[0]["total_points"]+points)})

async def add_points(user_id, points, win=False, loss=False):
    rows = await db.get("vg_users", {"select":"total_points,wins,losses,games_played", "telegram_id":f"eq.{user_id}", "limit":"1"})
    u = rows[0] if rows else {"total_points":0,"wins":0,"losses":0,"games_played":0}
    await db.patch("vg_users", {"telegram_id":f"eq.{user_id}"}, {"total_points":max(0,u["total_points"]+points), "wins":u["wins"]+(1 if win else 0), "losses":u["losses"]+(1 if loss else 0), "games_played":u["games_played"]+1})

async def settle_rps(game, player_ids, choices):
    beats = {"rock":"scissors", "scissors":"paper", "paper":"rock"}
    scores = {uid:0 for uid in player_ids}
    for uid, choice in choices.items():
        for other, other_choice in choices.items():
            if uid != other and beats.get(choice) == other_choice: scores[uid] += 1
    best = max(scores.values()) if scores else 0
    winners = [uid for uid, score in scores.items() if score == best and best > 0]
    await db.patch("vg_games", {"id":f"eq.{game['id']}"}, {"status":"finished", "finished_at":datetime.now(timezone.utc).isoformat()})
    lines=[]
    for uid in player_ids:
        win = uid in winners
        pts = 10 if win else (3 if scores.get(uid,0)==best else 1)
        await db.insert("vg_game_results", {"game_id":game["id"], "telegram_id":uid, "result":"win" if win else "participation", "points":pts})
        await add_points(uid, pts, win=win)
        lines.append(f"<a href='tg://user?id={uid}'>O‘yinchi</a>: {scores.get(uid,0)} ochko")
    summary = "🤝 Durang!" if not winners else f"🏆 G‘olib(lar): {', '.join(str(x) for x in winners)}"
    await bot.send_message(game["chat_id"], "✊ <b>Tosh, qaychi, qog‘oz yakuni</b>\n"+summary+"\n"+"\n".join(lines))

async def settle_vote_game(game, player_ids, eliminated):
    key=game["game_key"]
    roles={}
    rows=await db.get("vg_game_players", {"select":"telegram_id,private_role", "game_id":f"eq.{game['id']}"})
    roles={int(r["telegram_id"]):r.get("private_role") for r in rows}
    if key == "impostor":
        impostor = next((uid for uid,role in roles.items() if role=="impostor"), None)
        success = eliminated == impostor
        headline = "🎉 Impostor topildi!" if success else "🕵️ Impostor qutulib qoldi!"
    else:
        success = roles.get(eliminated)=="mafia"
        headline = "🌞 Mafia aniqlandi!" if success else "🌙 Mafia hali yashirin!"
    votes=await db.get("vg_settings", {"select":"key,value", "key":f"like.vote:{game['id']}:*"})
    vote_map={int(row["key"].split(":")[-1]):int(row.get("value",{}).get("target",0)) for row in votes}
    await db.patch("vg_games", {"id":f"eq.{game['id']}"}, {"status":"finished", "finished_at":datetime.now(timezone.utc).isoformat()})
    for uid in player_ids:
        if key == "impostor":
            win=(roles.get(uid)=="impostor" and not success) or (roles.get(uid)!="impostor" and success and vote_map.get(uid)==eliminated)
        else:
            win=(roles.get(uid)=="mafia" and not success) or (roles.get(uid)!="mafia" and success and vote_map.get(uid)==eliminated)
        pts=10 if win else 2
        await db.insert("vg_game_results", {"game_id":game["id"],"telegram_id":uid,"result":"win" if win else "participation","points":pts})
        await add_points(uid,pts,win=win,loss=not win)
    role_name="Impostor" if key=="impostor" else "Mafia"
    await bot.send_message(game["chat_id"], f"{headline}\nOvozdan chiqarilgan: <a href='tg://user?id={eliminated}'>o‘yinchi</a>.\nYashirin rol: <b>{role_name if success else 'aniqlanmadi'}</b>.")

async def handle_group_game_message(message):
    if message.text and message.text.startswith("/guess"):
        await handle_guess(message); return
    rows=await db.get("vg_games", {"select":"*", "chat_id":f"eq.{message.chat.id}", "status":"eq.active", "order":"created_at.desc", "limit":"1"})
    if not rows: return
    game=rows[0]; key=game["game_key"]
    players=await db.get("vg_game_players", {"select":"telegram_id", "game_id":f"eq.{game['id']}"})
    ids=[int(x["telegram_id"]) for x in players]
    if message.from_user.id not in ids: return
    state=game.get("state") or {}
    text=(message.text or "").strip().lower()
    if key == "draw_guess" and message.photo and message.from_user.id == game["host_telegram_id"]:
        await message.answer("🎨 Rasm qabul qilindi. Endi javoblarni yozing!")
        return
    if key in ("quick_answer","emoji_guess","draw_guess","taboo"):
        answer_list=state.get("answers",[]) or ([state.get("word","").lower()] if state.get("word") else [])
        if text in [str(x).lower() for x in answer_list] and text:
            await finish_winner(message.chat.id, game, message.from_user.id, "✅ To‘g‘ri javob!"); return
    elif key == "word_chain":
        word=text.replace(" ","")
        used=state.get("used",[]); last=(state.get("last_word") or "")[-1:]
        if not word.isalpha() or len(word)<2: return
        if word in used:
            await message.reply("Bu so‘z avval ishlatilgan."); return
        if last and word[0] != last:
            await message.reply(f"So‘z {last.upper()} harfidan boshlanishi kerak."); return
        state["last_word"]=word; used.append(word); state["used"]=used[-100:]; state["turn"]=state.get("turn",0)+1
        await db.patch("vg_games", {"id":f"eq.{game['id']}"}, {"state":state})
        await add_score_only(message.from_user.id,1)
        await message.reply(f"✅ Qabul qilindi! Keyingi harf: <b>{word[-1].upper()}</b>")
    elif key == "two_truths":
        # The host posts the three statements; other players can vote via numbered buttons.
        if message.from_user.id == game["host_telegram_id"] and message.text and len(message.text.splitlines()) >= 3 and "lie_index" in state:
            state["statements"]=message.text.splitlines()[:3]
            state["author"]=message.from_user.id
            await db.patch("vg_games", {"id":f"eq.{game['id']}"}, {"state":state})
            kb=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=f"{i+1}-gap yolg‘on", callback_data=f"truth:{game['id']}:{i}")] for i in range(3)])
            await message.answer("Qaysi gap yolg‘on?", reply_markup=kb)
    elif key == "taboo" and message.from_user.id == game["host_telegram_id"]:
        forbidden=[x.lower() for x in state.get("forbidden",[])]
        if any(x in text for x in forbidden):
            await message.reply("⛔ Taqiqlangan so‘z ishlatildi!")

@dp.callback_query(F.data.startswith("truthset:"))
async def truth_set(call: CallbackQuery):
    _, game_id, idx=call.data.split(":")
    rows=await db.get("vg_games", {"select":"*", "id":f"eq.{game_id}", "limit":"1"})
    if not rows or rows[0]["status"]!="active" or rows[0]["host_telegram_id"]!=call.from_user.id:
        await call.answer("Bu tanlov faqat tashkilotchiga tegishli.",show_alert=True); return
    state=rows[0].get("state") or {}; state["lie_index"]=int(idx)
    await db.patch("vg_games", {"id":f"eq.{game_id}"}, {"state":state})
    await call.answer("Yolg‘on gap saqlandi.")
    await call.message.answer("Endi guruhga 3 ta gapni har birini alohida qatorda yuboring.")

@dp.callback_query(F.data.startswith("truth:"))
async def truth_vote(call: CallbackQuery):
    _, game_id, idx=call.data.split(":")
    rows=await db.get("vg_games", {"select":"*", "id":f"eq.{game_id}", "limit":"1"})
    if not rows or rows[0]["status"]!="active": await call.answer("Raund faol emas.",show_alert=True); return
    game=rows[0]; state=game.get("state") or {}
    if call.message.chat.id != game["chat_id"]:
        await call.answer("Bu ovoz boshqa guruh uchun.",show_alert=True); return
    if not state.get("statements") or call.from_user.id==state.get("author"):
        await call.answer("Bu ovoz siz uchun mavjud emas.",show_alert=True); return
    players=await db.get("vg_game_players", {"select":"telegram_id", "game_id":f"eq.{game_id}"})
    ids=[int(x["telegram_id"]) for x in players]
    if call.from_user.id not in ids: await call.answer("Siz o‘yinchi emassiz.",show_alert=True); return
    await db.insert("vg_settings", {"key":f"truthvote:{game_id}:{call.from_user.id}","value":{"choice":int(idx)}},upsert=True)
    await call.answer("Javob saqlandi.")
    all_votes=await db.get("vg_settings", {"select":"key,value", "key":f"like.truthvote:{game_id}:*"})
    eligible=[x for x in ids if x!=state.get("author")]
    if len(all_votes)>=len(eligible) and eligible:
        counts={}
        for row in all_votes:
            choice=row.get("value",{}).get("choice")
            if choice is not None: counts[int(choice)]=counts.get(int(choice),0)+1
        lie=state.get("lie_index")
        winners=[int(row["key"].split(":")[-1]) for row in all_votes if row.get("value",{}).get("choice")==lie]
        await db.patch("vg_games", {"id":f"eq.{game_id}"}, {"status":"finished", "finished_at":datetime.now(timezone.utc).isoformat()})
        for uid in eligible:
            win=uid in winners; pts=5 if win else 1
            await db.insert("vg_game_results", {"game_id":game_id,"telegram_id":uid,"result":"win" if win else "participation","points":pts})
            await add_points(uid,pts,win=win)
        await bot.send_message(game["chat_id"], f"🤥 Yolg‘on gap: <b>{lie+1}</b>. To‘g‘ri topganlar: {len(winners)}.")

async def handle_guess(message):
    try:
        guess = int(message.text.split(maxsplit=1)[1])
    except Exception:
        return
    if not 1 <= guess <= 50:
        return
    games = await db.get("vg_games", {"select":"*","chat_id":f"eq.{message.chat.id}","status":"eq.active","game_key":"eq.secret_number","order":"created_at.desc","limit":"1"})
    if not games:
        return
    game = games[0]
    participants=await db.get("vg_game_players", {"select":"telegram_id", "game_id":f"eq.{game['id']}"})
    if message.from_user.id not in [int(x["telegram_id"]) for x in participants]:
        await message.reply("Bu raundda qatnashish uchun avval o‘yinga qo‘shiling."); return
    number = game.get("state",{}).get("number")
    if guess == number:
        await finish_winner(message.chat.id, game, message.from_user.id, "🔢 To‘g‘ri topildi!")
    else:
        await message.reply("⬆️ Kattaroq!" if guess < number else "⬇️ Kichikroq!")

async def finish_winner(chat_id, game, winner_id, headline):
    current=await db.get("vg_games", {"select":"status", "id":f"eq.{game['id']}", "limit":"1"})
    if not current or current[0]["status"] != "active": return
    await db.patch("vg_games", {"id":f"eq.{game['id']}"}, {"status":"finished", "finished_at":datetime.now(timezone.utc).isoformat()})
    players=await db.get("vg_game_players", {"select":"telegram_id", "game_id":f"eq.{game['id']}"})
    for p in players:
        uid=int(p["telegram_id"]); win=uid==winner_id; pts=10 if win else 2
        await db.insert("vg_game_results", {"game_id":game["id"],"telegram_id":uid,"result":"win" if win else "participation","points":pts})
        await add_points(uid,pts,win=win,loss=not win)
    await bot.send_message(chat_id, f"{headline}\n🏆 G‘olib: <a href='tg://user?id={winner_id}'>o‘yinchi</a> — +10 ochko!")

async def proactive_worker():
    while True:
        try:
            now = datetime.now(TZ)
            allowed = (now.weekday() >= 5 and 14 <= now.hour <= 21) or (now.weekday() in (1,3) and 19 <= now.hour <= 21)
            if allowed:
                groups = await db.get("vg_groups", {"select":"*","enabled":"eq.true","proactive_enabled":"eq.true","limit":"500"})
                for group in groups:
                    last = group.get("last_proactive_at")
                    if last:
                        try:
                            last_dt = datetime.fromisoformat(last.replace("Z","+00:00"))
                            if datetime.now(timezone.utc) - last_dt < timedelta(days=3):
                                continue
                        except Exception:
                            pass
                    count = await active_players(group["chat_id"], 60)
                    if count >= group.get("min_active_players",3):
                        prompt = random.choice([
                            "🎮 Guruhda faollik bor! Kichik o‘yin boshlaymizmi?",
                            "🕵️ Kim guruhdagi eng yaxshi detektiv? Impostor sinab ko‘ramizmi?",
                            "⚡ 2 daqiqalik bellashuvga tayyormisiz? /play buyrug‘ini yuboring!",
                            "😂 Zerikmadingizmi? Do‘stlar bilan bir o‘yin vaqti!"
                        ])
                        try:
                            await bot.send_message(group["chat_id"], prompt, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🎮 O‘yin tanlash", callback_data="menu:games")]]))
                            await db.patch("vg_groups", {"chat_id":f"eq.{group['chat_id']}"}, {"last_proactive_at":datetime.now(timezone.utc).isoformat()})
                        except Exception:
                            log.info("Proactive message failed for %s", group["chat_id"])
            await asyncio.sleep(900)
        except Exception:
            log.exception("proactive_worker error")
            await asyncio.sleep(60)

async def broadcast_worker():
    while True:
        try:
            rows = await db.get("vg_broadcasts", {"select":"*","status":"eq.queued","order":"created_at.asc","limit":"1"})
            if rows:
                item = rows[0]
                await db.patch("vg_broadcasts", {"id":f"eq.{item['id']}"}, {"status":"sending"})
                users = await db.get("vg_users", {"select":"telegram_id","private_started":"eq.true","limit":"10000"})
                groups = await db.get("vg_groups", {"select":"chat_id","enabled":"eq.true","limit":"10000"})
                targets = [u["telegram_id"] for u in users] + [g["chat_id"] for g in groups]
                sent = failed = 0
                for target in targets:
                    try:
                        await bot.send_message(target, html.escape(item["message"]))
                        sent += 1
                    except Exception:
                        failed += 1
                    await asyncio.sleep(0.05)
                await db.patch("vg_broadcasts", {"id":f"eq.{item['id']}"}, {
                    "status":"sent" if failed == 0 else "failed",
                    "sent_count":sent, "failed_count":failed,
                    "sent_at":datetime.now(timezone.utc).isoformat()
                })
            await asyncio.sleep(10)
        except Exception:
            log.exception("broadcast_worker error")
            await asyncio.sleep(30)

async def run_polling():
    await bot.delete_webhook(drop_pending_updates=True)
    tasks = [asyncio.create_task(proactive_worker()), asyncio.create_task(broadcast_worker())]
    try:
        await dp.start_polling(bot)
    finally:
        for task in tasks:
            task.cancel()
        await db.close()
        await bot.session.close()

def run_webhook():
    app = web.Application()
    SimpleRequestHandler(dispatcher=dp, bot=bot, secret_token=WEBHOOK_SECRET).register(app, path=WEBHOOK_PATH)
    setup_application(app, dp, bot=bot)

    async def health(_request):
        return web.json_response({"status":"ok", "service":"versuz-game-bot"})

    async def on_startup(_app):
        webhook_url = f"{WEBHOOK_BASE_URL}{WEBHOOK_PATH}"
        await bot.set_webhook(webhook_url, secret_token=WEBHOOK_SECRET, allowed_updates=dp.resolve_used_update_types())
        _app["background_tasks"] = [asyncio.create_task(proactive_worker()), asyncio.create_task(broadcast_worker())]
        log.info("Webhook enabled: %s", webhook_url)

    async def on_cleanup(_app):
        for task in _app.get("background_tasks", []):
            task.cancel()
        await db.close()
        await bot.session.close()

    app.router.add_get("/health", health)
    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    web.run_app(app, host="0.0.0.0", port=PORT)

if __name__ == "__main__":
    if WEBHOOK_BASE_URL:
        run_webhook()
    else:
        asyncio.run(run_polling())
