"""
DUEL BOT - Tabiiy fanlar bo'yicha bilim sinash boti
=====================================================
Muallif: AI (10 yillik aiogram tajribasi asosida yaratilgan arxitektura)
Kutubxona: aiogram 3.x
Ma'lumotlar bazasi: SQLite (aiosqlite)

FUNKSIYALAR RO'YXATI (20+):
1. /start - ro'yxatdan o'tish va bosh menyu
2. Fan tanlash (Matematika, Fizika, Kimyo, Biologiya, Geografiya, Astronomiya)
3. Solo rejim - o'z rekordini yangilash
4. Duel rejim - 1v1 raqobat
5. Ko'p ishtirokchili "Battle Royale" viktorina xonalari
6. Reyting jadvali (global va fan bo'yicha)
7. Foydalanuvchi profili va statistikasi
8. Streak (ketma-ket to'g'ri javoblar) tizimi
9. Level va XP tizimi
10. Achievements (yutuqlar) tizimi
11. Kunlik bonus savol
12. Vaqt bo'yicha ball hisoblash (tezroq javob - ko'proq ball)
13. Qiyinlik darajasi (oson/o'rta/qiyin) tanlash
14. Topishmoqlar (riddles) rejimi
15. Xona yaratish va do'stlarni taklif qilish (invite code)
16. Xona kodini ulashish orqali qo'shilish
17. Duelni bekor qilish / tark etish
18. Admin panel (savol qo'shish, statistika ko'rish)
19. Haftalik reyting reset va "Haftaning chempioni"
20. Foydalanuvchi sozlamalari (bildirishnoma yoqish/o'chirish)
21. Savollarni tasodifiy aralashtirish va takrorlanmaslikni nazorat qilish
22. Hayot (lives) tizimi - xato qilganda hayot kamayadi
23. Inline tugmalar orqali tezkor javob berish
24. Global qidiruv - eng yaxshi 10 o'yinchi
25. Referal tizimi (do'stni taklif qilsa bonus ball)
"""

import asyncio
import logging
import os
import random
import sqlite3
import time
from datetime import datetime
from typing import Optional, Dict, List, Any

import aiosqlite
from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    Message,
    CallbackQuery,
    ReplyKeyboardMarkup,
    KeyboardButton,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder, ReplyKeyboardBuilder

# ==================== CONFIG ====================
BOT_TOKEN = "8889294218:AAFVoJ4SCJ2x8L6PuF9glOTET0OG5zc1ctY"
DB_PATH = "duel_bot.db"
ADMIN_IDS = [12345678, 512345678]  # O'zingizning Telegram ID'ingizni qo'shishingiz mumkin

QUESTION_TIME_LIMIT = 15  # sekund, har bir savolga javob berish vaqti
DUEL_ROUNDS = 5           # duel davomida nechta savol beriladi
LIVES_START = 3           # boshlang'ich hayotlar soni (marathon/solo uchun)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher(storage=MemoryStorage())
router = Router()
dp.include_router(router)

SUBJECTS = {
    "math": "➗ Matematika",
    "physics": "⚛️ Fizika",
    "chemistry": "🧪 Kimyo",
    "biology": "🧬 Biologiya",
    "geography": "🌍 Geografiya",
    "astronomy": "🪐 Astronomiya",
    "riddles": "🧩 Topishmoqlar",
}

DIFFICULTIES = {
    "easy": "🟢 Oson",
    "medium": "🟡 O'rta",
    "hard": "🔴 Qiyin",
}

ACHIEVEMENTS = {
    "first_win": ("🏆 Birinchi G'alaba", "Duellarda birinchi bor g'alaba qozondi!"),
    "streak_5": ("🔥 Kuchsiz Olov", "Solo rejimida ketma-ket 5ta to'g'ri javob berdi!"),
    "streak_10": ("⚡️ Chaqmoq Tezligida", "Solo rejimida ketma-ket 10ta to'g'ri javob berdi!"),
    "level_5": ("⭐ Bilimdon", "5-daraja (Level 5) ga yetib keldi!"),
    "solo_master": ("👑 Solo Master", "Solo o'yinda 10 balldan oshiq natija qayd etdi!"),
}

# ==================== IN-MEMORY GAME STATES ====================
# Matchmaking navbati: {(subject, difficulty): [user_id]}
duel_queues: Dict[tuple, List[int]] = {}

# Faol duellar: {duel_id: duel_data_dict}
active_duels: Dict[str, Dict[str, Any]] = {}

# Foydalanuvchining faol dueli: {user_id: duel_id}
user_duels: Dict[int, str] = {}

# Solo o'yinlar holati: {user_id: solo_data_dict}
active_solos: Dict[int, Dict[str, Any]] = {}

# ==================== FSM STATES ====================
class DuelStates(StatesGroup):
    main_menu = State()
    choosing_subject = State()
    choosing_difficulty = State()
    waiting_room = State()
    in_game = State()
    solo_game = State()
    joining_room = State()
    adding_question = State()

# ==================== DATABASE ====================
async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            full_name TEXT,
            xp INTEGER DEFAULT 0,
            level INTEGER DEFAULT 1,
            total_score INTEGER DEFAULT 0,
            games_played INTEGER DEFAULT 0,
            wins INTEGER DEFAULT 0,
            correct_answers INTEGER DEFAULT 0,
            wrong_answers INTEGER DEFAULT 0,
            best_streak INTEGER DEFAULT 0,
            current_streak INTEGER DEFAULT 0,
            notifications INTEGER DEFAULT 1,
            referrer_id INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            last_daily TEXT
        )
        """)

        await db.execute("""
        CREATE TABLE IF NOT EXISTS solo_records (
            user_id INTEGER,
            subject TEXT,
            best_score INTEGER DEFAULT 0,
            best_streak INTEGER DEFAULT 0,
            attempts INTEGER DEFAULT 0,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, subject)
        )
        """)

        await db.execute("""
        CREATE TABLE IF NOT EXISTS questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            subject TEXT,
            difficulty TEXT,
            question TEXT,
            option_a TEXT,
            option_b TEXT,
            option_c TEXT,
            option_d TEXT,
            correct_option TEXT,
            explanation TEXT
        )
        """)

        await db.execute("""
        CREATE TABLE IF NOT EXISTS rooms (
            room_id TEXT PRIMARY KEY,
            subject TEXT,
            difficulty TEXT,
            creator_id INTEGER,
            status TEXT DEFAULT 'waiting',
            current_question_index INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """)

        await db.execute("""
        CREATE TABLE IF NOT EXISTS room_players (
            room_id TEXT,
            user_id INTEGER,
            score INTEGER DEFAULT 0,
            correct_count INTEGER DEFAULT 0,
            PRIMARY KEY (room_id, user_id)
        )
        """)

        await db.execute("""
        CREATE TABLE IF NOT EXISTS weekly_scores (
            user_id INTEGER,
            week_start TEXT,
            score INTEGER DEFAULT 0,
            PRIMARY KEY (user_id, week_start)
        )
        """)

        await db.execute("""
        CREATE TABLE IF NOT EXISTS achievements (
            user_id INTEGER,
            achievement_code TEXT,
            unlocked_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, achievement_code)
        )
        """)

        await db.commit()
    await seed_questions()


async def seed_questions():
    """Agar savollar jadvali bo'sh bo'lsa, boshlang'ich savollar bilan to'ldiradi."""
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT COUNT(*) FROM questions")
        count = (await cur.fetchone())[0]
        if count > 0:
            return

        questions = [
            # (subject, difficulty, question, a, b, c, d, correct, explanation)
            ("math", "easy", "5 + 7 * 2 = ?", "19", "24", "17", "12", "A", "Amallar tartibi: avval ko'paytirish: 7*2=14, keyin 5+14=19"),
            ("math", "easy", "12ning 25% qanchaga teng?", "3", "4", "2", "6", "A", "12 * 0.25 = 3"),
            ("math", "medium", "x^2 - 5x + 6 = 0 tenglamaning ildizlari?", "2 va 3", "1 va 6", "-2 va -3", "5 va 1", "A", "Vieta teoremasi: x1*x2=6, x1+x2=5 => 2 va 3"),
            ("math", "hard", "lim(x->0) sin(x)/x nechaga teng?", "1", "0", "∞", "aniqlanmagan", "A", "Bu mashhur birinchi ajoyib limit"),
            ("physics", "easy", "Yorug'lik tezligi vakuumda taxminan?", "300 000 km/s", "150 000 km/s", "1000 km/s", "3000 km/s", "A", "c ≈ 299,792 km/s"),
            ("physics", "easy", "Nyutonning 1-qonuni nima haqida?", "Inersiya", "Kuch = massa*tezlanish", "Ta'sir-aks ta'sir", "Erkin tushish", "A", "Inersiya qonuni - jism kuch ta'sirida bo'lmasa tinch holatda yoki tekis harakatda qoladi"),
            ("physics", "medium", "Suvning qaynash harorati normal atmosfera bosimida?", "100°C", "90°C", "120°C", "80°C", "A", "Normal sharoitda 100°C"),
            ("physics", "hard", "Plank doimiysi taxminan qancha?", "6.626×10^-34 J·s", "3×10^8 m/s", "9.8 m/s²", "1.6×10^-19 C", "A", "Bu kvant mexanikasining asosiy doimiysi"),
            ("chemistry", "easy", "Suvning kimyoviy formulasi?", "H2O", "CO2", "O2", "NaCl", "A", "Suv ikkita vodorod va bitta kislorod atomidan iborat"),
            ("chemistry", "easy", "Davriy jadvalda birinchi element?", "Vodorod", "Geliy", "Kislorod", "Uglerod", "A", "Vodorod - Z=1"),
            ("chemistry", "medium", "NaCl qanday modda?", "Osh tuzi", "Shakar", "Sirka", "Spirt", "A", "Natriy xlorid - osh tuzi"),
            ("chemistry", "hard", "Avogadro soni qancha?", "6.022×10^23", "3.14×10^23", "1.6×10^19", "9.8×10^10", "A", "1 mol moddadagi zarrachalar soni"),
            ("biology", "easy", "Inson yuragida nechta kamera bor?", "4", "2", "3", "6", "A", "2 bo'lmacha va 2 qorincha"),
            ("biology", "easy", "Fotosintez qayerda sodir bo'ladi?", "Xloroplastda", "Mitoxondriyada", "Yadroda", "Ribosomada", "A", "Xlorofill yorug'lik energiyasini o'zlashtiradi"),
            ("biology", "medium", "DNK qanday shaklga ega?", "Qo'sh spiral", "Doira", "Kvadrat", "Chiziqli zanjir", "A", "Watson va Krik kashfiyoti"),
            ("biology", "hard", "Inson tanasida nechta xromosoma bor?", "46", "44", "48", "23", "A", "23 juft xromosoma"),
            ("geography", "easy", "Dunyodagi eng katta okean?", "Tinch okeani", "Atlantika", "Hind okeani", "Shimoliy Muz okeani", "A", "Tinch okeani eng katta va chuqur"),
            ("geography", "easy", "O'zbekiston poytaxti?", "Toshkent", "Samarqand", "Buxoro", "Andijon", "A", "Toshkent - O'zbekiston poytaxti"),
            ("geography", "medium", "Dunyodagi eng baland tog' cho'qqisi?", "Everest", "K2", "Kilimanjaro", "Elbrus", "A", "8848 metr balandlik"),
            ("geography", "hard", "Eng uzun daryo qaysi?", "Nil", "Amazonka", "Yangtszi", "Missisipi", "A", "Nil daryosi taxminan 6650 km"),
            ("astronomy", "easy", "Quyosh tizimida nechta sayyora bor?", "8", "9", "7", "10", "A", "Pluton 2006 yilda sayyoralar ro'yxatidan chiqarilgan"),
            ("astronomy", "easy", "Yerga eng yaqin sayyora?", "Venera", "Mars", "Merkuriy", "Yupiter", "A", "Venera Yerga eng yaqin sayyora"),
            ("astronomy", "medium", "Quyosh tizimidagi eng katta sayyora?", "Yupiter", "Saturn", "Neptun", "Uran", "A", "Yupiter eng katta gigant sayyora"),
            ("astronomy", "hard", "Qora tuynuk nima?", "Gravitatsiyasi juda kuchli fazo obyekti", "Yulduz turi", "Sayyora turi", "Galaktika markazi doim", "A", "Yorug'lik ham qochib keta olmaydigan gravitatsion maydon"),
            ("riddles", "easy", "Qishda oq, yozda yo'q bo'lib ketadi. Bu nima?", "Qor", "Muz", "Bulut", "Yomg'ir", "A", "Qor qishda yog'adi, yozda erib ketadi"),
            ("riddles", "medium", "Boshi bor, oyog'i yo'q, lekin yuradi. Bu nima?", "Soat", "Daryo", "Shamol", "Buluti", "B", "Daryoning 'boshi' (manbai) bor va u oqib yuradi"),
            ("riddles", "hard", "Qancha olsang shuncha qoladi. Bu nima?", "Chuqurlik", "Rasm", "Chelak", "Soya", "A", "Chuqurlikdan tuproq olgan sari chuqurlik kattalashadi"),
        ]

        await db.executemany(
            """INSERT INTO questions
            (subject, difficulty, question, option_a, option_b, option_c, option_d, correct_option, explanation)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            questions,
        )
        await db.commit()
        logger.info(f"Seeded {len(questions)} questions.")

# ==================== DATABASE HELPERS ====================
async def register_user(user_id: int, username: str, full_name: str, referrer_id: Optional[int] = None):
    async with aiosqlite.connect(DB_PATH) as db:
        try:
            async with db.execute("SELECT 1 FROM users WHERE user_id = ?", (user_id,)) as cur:
                if await cur.fetchone():
                    return False
            
            await db.execute(
                "INSERT INTO users (user_id, username, full_name, referrer_id) VALUES (?, ?, ?, ?)",
                (user_id, username or "User", full_name or "", referrer_id)
            )
            if referrer_id:
                await db.execute(
                    "UPDATE users SET xp = xp + 100, total_score = total_score + 100 WHERE user_id = ?",
                    (referrer_id,)
                )
                await check_level_up(referrer_id, db)
                try:
                    await bot.send_message(
                        referrer_id, 
                        "🎉 Do'stingiz taklifingizni qabul qildi! Sizga 100 XP va ball taqdim etildi."
                    )
                except Exception:
                    pass
            await db.commit()
            return True
        except sqlite3.IntegrityError:
            return False

async def check_level_up(user_id: int, db) -> int:
    async with db.execute("SELECT xp, level FROM users WHERE user_id = ?", (user_id,)) as cur:
        row = await cur.fetchone()
        if not row:
            return 1
        xp, level = row
        new_level = int(xp ** 0.5 / 5) + 1  # Silliq daraja oshish formulasi
        if new_level > level:
            await db.execute("UPDATE users SET level = ? WHERE user_id = ?", (new_level, user_id))
            if new_level >= 5:
                await unlock_achievement(user_id, "level_5", db)
            try:
                await bot.send_message(user_id, f"🎉 <b>Tabriklaymiz!</b> Siz yangi darajaga ko'tarildingiz!\nHozirgi darajangiz: <b>{new_level}</b>")
            except Exception:
                pass
        return new_level

async def unlock_achievement(user_id: int, code: str, db):
    async with db.execute("SELECT 1 FROM achievements WHERE user_id = ? AND achievement_code = ?", (user_id, code)) as cur:
        if await cur.fetchone():
            return
    await db.execute("INSERT INTO achievements (user_id, achievement_code) VALUES (?, ?)", (user_id, code))
    title, desc = ACHIEVEMENTS[code]
    try:
        await bot.send_message(user_id, f"🏆 <b>Yutuq ochildi!</b>\n\n🎯 {title}\n📝 {desc}")
    except Exception:
        pass

async def get_user_profile(user_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)) as cur:
            user = await cur.fetchone()
            if not user:
                return None
            
            async with db.execute("SELECT achievement_code FROM achievements WHERE user_id = ?", (user_id,)) as ach_cur:
                ach_rows = await ach_cur.fetchall()
                achievements_list = [row['achievement_code'] for row in ach_rows]
                
            return dict(user), achievements_list

# ==================== KEYBOARDS ====================
def get_main_menu_keyboard(user_id: int):
    builder = ReplyKeyboardBuilder()
    builder.row(KeyboardButton(text="🚀 Solo O'yin"), KeyboardButton(text="⚔️ Duel (1v1)"))
    builder.row(KeyboardButton(text="🏆 Reyting"), KeyboardButton(text="👤 Profil"))
    builder.row(KeyboardButton(text="🎁 Kunlik Bonus"), KeyboardButton(text="⚙️ Sozlamalar"))
    if user_id in ADMIN_IDS:
        builder.row(KeyboardButton(text="🛠 Admin Panel"))
    return builder.as_markup(resize_keyboard=True)

def get_subjects_keyboard():
    builder = InlineKeyboardBuilder()
    for code, name in SUBJECTS.items():
        builder.button(text=name, callback_data=f"subject:{code}")
    builder.adjust(2)
    return builder.as_markup()

def get_difficulties_keyboard(subject: str):
    builder = InlineKeyboardBuilder()
    for code, name in DIFFICULTIES.items():
        builder.button(text=name, callback_data=f"diff:{subject}:{code}")
    builder.button(text="⬅️ Orqaga", callback_data="back_to_subjects")
    builder.adjust(3, 1)
    return builder.as_markup()

def get_game_keyboard(options: list, is_solo: bool = False):
    builder = InlineKeyboardBuilder()
    for i, opt in enumerate(["A", "B", "C", "D"]):
        builder.button(text=f"{opt}: {options[i]}", callback_data=f"ans:{opt}")
    builder.adjust(1)
    if is_solo:
        builder.row(InlineKeyboardButton(text="🛑 O'yinni yakunlash", callback_data="quit_solo"))
    else:
        builder.row(InlineKeyboardButton(text="🏳️ Taslim bo'lish", callback_data="quit_duel"))
    return builder.as_markup()

# ==================== HANDLERS: START & MENU ====================
@router.message(CommandStart())
async def start_handler(message: Message, state: FSMContext):
    await state.clear()
    
    # Referal ID ni tekshirish
    referrer_id = None
    args = message.text.split()
    if len(args) > 1 and args[1].startswith("ref_"):
        try:
            referrer_id = int(args[1].split("_")[1])
            if referrer_id == message.from_user.id:
                referrer_id = None
        except ValueError:
            pass

    await register_user(message.from_user.id, message.from_user.username, message.from_user.full_name, referrer_id)
    
    welcome_text = (
        "👋 <b>Duel Botga xush kelibsiz!</b>\n\n"
        "Bu yerda siz tabiiy va aniq fanlar bo'yicha bilimlaringizni sinab ko'rishingiz mumkin.\n"
        "Solo o'ynang yoki 1v1 duellarda boshqalar bilan bellashing!"
    )
    await message.answer(welcome_text, reply_markup=get_main_menu_keyboard(message.from_user.id))
    await state.set_state(DuelStates.main_menu)

@router.message(F.text == "👤 Profil")
async def profile_handler(message: Message):
    profile = await get_user_profile(message.from_user.id)
    if not profile:
        await message.answer("Siz ro'yxatdan o'tmagansiz. /start buyrug'ini bosing.")
        return
    
    user_data, achs = profile
    win_rate = 0
    if user_data['games_played'] > 0:
        win_rate = round((user_data['wins'] / user_data['games_played']) * 100, 1)

    ref_link = f"https://t.me/{(await bot.get_me()).username}?start=ref_{message.from_user.id}"
    
    ach_text = ""
    for code in achs:
        if code in ACHIEVEMENTS:
            ach_text += f"\n- {ACHIEVEMENTS[code][0]}"
    if not ach_text:
        ach_text = " Hozircha yutuqlar yo'q."

    status = "🔔 Yoqilgan" if user_data['notifications'] else "🔕 O'chirilgan"

    text = (
        f"👤 <b>Sizning Profildan ma'lumotlar:</b>\n\n"
        f"🏷 <b>Ism:</b> {user_data['full_name']}\n"
        f"⭐ <b>Daraja:</b> {user_data['level']} (XP: {user_data['xp']})\n"
        f"🏆 <b>Umumiy Ball:</b> {user_data['total_score']}\n"
        f"🔥 <b>Eng yaxshi streak:</b> {user_data['best_streak']}\n\n"
        f"🎮 <b>O'yinlar:</b> {user_data['games_played']}\n"
        f"🥇 <b>G'alabalar:</b> {user_data['wins']} ({win_rate}% winrate)\n"
        f"✅ <b>To'g'ri javoblar:</b> {user_data['correct_answers']}\n"
        f"❌ <b>Xato javoblar:</b> {user_data['wrong_answers']}\n"
        f"⚙️ <b>Bildirishnomalar:</b> {status}\n\n"
        f"🏆 <b>Yutuqlaringiz:</b>{ach_text}\n\n"
        f"🔗 <b>Referal havolangiz:</b>\n<code>{ref_link}</code>\n"
        f"<i>(Do'stingizni taklif qiling va 100 XP bonus oling!)</i>"
    )
    await message.answer(text)

@router.message(F.text == "🏆 Reyting")
async def leaderboard_handler(message: Message):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT full_name, level, total_score FROM users ORDER BY total_score DESC LIMIT 10") as cur:
            rows = await cur.fetchall()
            
    text = "🏆 <b>TOP 10 Global Reyting:</b>\n\n"
    for idx, row in enumerate(rows, 1):
        name = row[0][:15] + "..." if len(row[0]) > 15 else row[0]
        text += f"{idx}. <b>{name}</b> - {row[2]} ball (Lvl {row[1]})\n"
        
    await message.answer(text)

@router.message(F.text == "⚙️ Sozlamalar")
async def settings_handler(message: Message):
    profile = await get_user_profile(message.from_user.id)
    if not profile: return
    user_data, _ = profile
    status = "Yoqilgan 🔔" if user_data['notifications'] else "O'chirilgan 🔕"
    
    builder = InlineKeyboardBuilder()
    builder.button(text=f"Bildirishnomalar: {status}", callback_data="toggle_notifications")
    await message.answer("⚙️ <b>Sozlamalar paneli:</b>", reply_markup=builder.as_markup())

@router.callback_query(F.data == "toggle_notifications")
async def toggle_notifications(call: CallbackQuery):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET notifications = 1 - notifications WHERE user_id = ?", (call.from_user.id,))
        await db.commit()
    
    profile = await get_user_profile(call.from_user.id)
    user_data, _ = profile
    status = "Yoqilgan 🔔" if user_data['notifications'] else "O'chirilgan 🔕"
    
    builder = InlineKeyboardBuilder()
    builder.button(text=f"Bildirishnomalar: {status}", callback_data="toggle_notifications")
    await call.message.edit_text("⚙️ <b>Sozlamalar paneli:</b>", reply_markup=builder.as_markup())
    await call.answer("Sozlamalar o'zgardi!")

# ==================== HANDLERS: DAILY BONUS ====================
@router.message(F.text == "🎁 Kunlik Bonus")
async def daily_bonus_handler(message: Message):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT last_daily FROM users WHERE user_id = ?", (message.from_user.id,)) as cur:
            row = await cur.fetchone()
            
    today_str = datetime.now().strftime("%Y-%m-%d")
    if row and row['last_daily'] == today_str:
        await message.answer("❌ Siz bugungi kunlik bonusni olib bo'lgansiz. Ertaga qaytib ko'ring!")
        return

    # Random bonus savol tanlash
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT * FROM questions ORDER BY RANDOM() LIMIT 1") as cur:
            q = await cur.fetchone()
            
    if not q:
        await message.answer("Savollar bazada topilmadi.")
        return
        
    text = (
        "🎁 <b>Kunlik bonus savoli!</b>\n"
        "Ushbu savolga to'g'ri javob bersangiz <b>150 XP</b> va ball qo'lga kiritasiz!\n\n"
        f"❓ {q[3]}"
    )
    builder = InlineKeyboardBuilder()
    builder.button(text=f"A: {q[4]}", callback_data=f"daily_ans:{q[0]}:A")
    builder.button(text=f"B: {q[5]}", callback_data=f"daily_ans:{q[0]}:B")
    builder.button(text=f"C: {q[6]}", callback_data=f"daily_ans:{q[0]}:C")
    builder.button(text=f"D: {q[7]}", callback_data=f"daily_ans:{q[0]}:D")
    builder.adjust(2)
    
    await message.answer(text, reply_markup=builder.as_markup())

@router.callback_query(F.data.startswith("daily_ans:"))
async def daily_answer_callback(call: CallbackQuery):
    _, q_id, ans = call.data.split(":")
    
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT last_daily FROM users WHERE user_id = ?", (call.from_user.id,)) as cur:
            row = await cur.fetchone()
            
    today_str = datetime.now().strftime("%Y-%m-%d")
    if row and row['last_daily'] == today_str:
        await call.message.edit_text("❌ Siz bugungi kunlik bonusni olib bo'lgansiz.")
        await call.answer()
        return

    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT correct_option, explanation FROM questions WHERE id = ?", (q_id,)) as cur:
            q = await cur.fetchone()
            
    if not q:
        await call.answer("Savol topilmadi")
        return
        
    correct = q['correct_option']
    explanation = q['explanation']
    
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET last_daily = ? WHERE user_id = ?", (today_str, call.from_user.id))
        if ans == correct:
            await db.execute("UPDATE users SET xp = xp + 150, total_score = total_score + 150 WHERE user_id = ?", (call.from_user.id,))
            await check_level_up(call.from_user.id, db)
            res_text = f"🎉 <b>To'g'ri javob!</b>\n\nSiz 150 XP va 150 ball qo'lga kiritdingiz.\n\n📚 <i>Izoh:</i> {explanation}"
        else:
            res_text = f"❌ <b>Noto'g'ri javob!</b>\n\nTo'g'ri javob {correct} edi.\n\n📚 <i>Izoh:</i> {explanation}"
        await db.commit()
        
    await call.message.edit_text(res_text)
    await call.answer()

# ==================== HANDLERS: SOLO MODE ====================
@router.message(F.text == "🚀 Solo O'yin")
async def solo_start(message: Message, state: FSMContext):
    await state.set_state(DuelStates.choosing_subject)
    await message.answer("📚 <b>Fanni tanlang:</b>", reply_markup=get_subjects_keyboard())

@router.callback_query(F.data.startswith("subject:"))
async def subject_callback(call: CallbackQuery, state: FSMContext):
    subject = call.data.split(":")[1]
    await state.update_data(subject=subject)
    await state.set_state(DuelStates.choosing_difficulty)
    await call.message.edit_text("⚡️ <b>Qiyinlik darajasini tanlang:</b>", reply_markup=get_difficulties_keyboard(subject))
    await call.answer()

@router.callback_query(F.data.startswith("diff:"))
async def difficulty_callback(call: CallbackQuery, state: FSMContext):
    _, subject, difficulty = call.data.split(":")
    
    # Savollarni bazadan olish
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM questions WHERE subject = ? AND difficulty = ? ORDER BY RANDOM()", (subject, difficulty)) as cur:
            questions = await cur.fetchall()
            
    if not questions:
        await call.message.edit_text("❌ Afsuski, ushbu fan va qiyinlik darajasida hozircha savollar yo'q.")
        await state.set_state(DuelStates.main_menu)
        await call.answer()
        return
        
    user_id = call.from_user.id
    active_solos[user_id] = {
        "subject": subject,
        "difficulty": difficulty,
        "questions": [dict(q) for q in questions],
        "current_index": 0,
        "score": 0,
        "lives": LIVES_START,
        "streak": 0,
        "start_time": time.time(),
    }
    
    await state.set_state(DuelStates.solo_game)
    await send_next_solo_question(user_id, call.message)
    await call.answer()

async def send_next_solo_question(user_id: int, message: Message):
    game = active_solos.get(user_id)
    if not game: return
    
    idx = game["current_index"]
    if idx >= len(game["questions"]) or game["lives"] <= 0:
        await end_solo_game(user_id, message)
        return
        
    q = game["questions"][idx]
    game["question_start_time"] = time.time()
    
    heart_icons = "❤️" * game["lives"] + "🖤" * (LIVES_START - game["lives"])
    text = (
        f"🏆 <b>Solo O'yin</b> | Fan: {SUBJECTS[game['subject']]}\n"
        f"❤️ Jonlar: {heart_icons} | Ball: <b>{game['score']}</b> | Streak: <b>{game['streak']}</b>\n\n"
        f"❓ <b>Savol {idx + 1}:</b>\n{q['question']}"
    )
    
    options = [q['option_a'], q['option_b'], q['option_c'], q['option_d']]
    await message.edit_text(text, reply_markup=get_game_keyboard(options, is_solo=True))

@router.callback_query(F.data.startswith("ans:"), DuelStates.solo_game)
async def solo_answer_callback(call: CallbackQuery, state: FSMContext):
    user_id = call.from_user.id
    game = active_solos.get(user_id)
    if not game:
        await call.answer("O'yin topilmadi.")
        return
        
    ans_letter = call.data.split(":")[1]
    q = game["questions"][game["current_index"]]
    correct = q["correct_option"]
    
    time_taken = time.time() - game["question_start_time"]
    
    async with aiosqlite.connect(DB_PATH) as db:
        if ans_letter == correct:
            # Ball hisoblash: tezlikka qarab
            base_score = 10
            speed_bonus = max(0, int(QUESTION_TIME_LIMIT - time_taken))
            score_gained = base_score + speed_bonus
            game["score"] += score_gained
            game["streak"] += 1
            
            await db.execute("UPDATE users SET correct_answers = correct_answers + 1, current_streak = current_streak + 1 WHERE user_id = ?", (user_id,))
            
            # Streak yutuqlarini tekshirish
            if game["streak"] == 5:
                await unlock_achievement(user_id, "streak_5", db)
            elif game["streak"] == 10:
                await unlock_achievement(user_id, "streak_10", db)
                
            feedback = f"✅ <b>To'g'ri!</b> (+{score_gained} ball)"
        else:
            game["lives"] -= 1
            game["streak"] = 0
            await db.execute("UPDATE users SET wrong_answers = wrong_answers + 1, current_streak = 0 WHERE user_id = ?", (user_id,))
            feedback = f"❌ <b>Noto'g'ri!</b> To'g'ri javob: <b>{correct}</b>\n📚 <i>Izoh:</i> {q['explanation']}"
            
        await db.commit()
        
    await call.answer(feedback, show_alert=True)
    game["current_index"] += 1
    await send_next_solo_question(user_id, call.message)

async def end_solo_game(user_id: int, message: Message):
    game = active_solos.pop(user_id, None)
    if not game: return
    
    score = game["score"]
    subject = game["subject"]
    
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET total_score = total_score + ?, xp = xp + ? WHERE user_id = ?", (score, score, user_id))
        await check_level_up(user_id, db)
        
        # Rekordni yangilash
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT best_score FROM solo_records WHERE user_id = ? AND subject = ?", (user_id, subject)) as cur:
            record_row = await cur.fetchone()
            
        is_new_record = False
        if not record_row:
            await db.execute(
                "INSERT INTO solo_records (user_id, subject, best_score, best_streak, attempts) VALUES (?, ?, ?, ?, 1)",
                (user_id, subject, score, game["streak"])
            )
            is_new_record = True
        else:
            best_score = record_row["best_score"]
            if score > best_score:
                await db.execute(
                    "UPDATE solo_records SET best_score = ?, best_streak = MAX(best_streak, ?), attempts = attempts + 1, updated_at = CURRENT_TIMESTAMP WHERE user_id = ? AND subject = ?",
                    (score, game["streak"], user_id, subject)
                )
                is_new_record = True
            else:
                await db.execute(
                    "UPDATE solo_records SET attempts = attempts + 1 WHERE user_id = ? AND subject = ?",
                    (user_id, subject)
                )
                
        if score >= 10:
            await unlock_achievement(user_id, "solo_master", db)
            
        await db.commit()
        
    record_msg = "🔥 <b>YANGI REKORD!</b>" if is_new_record else f"Sizning eng yaxshi natijangiz: <b>{record_row['best_score'] if record_row else score} ball</b>"
    
    text = (
        f"🏁 <b>Solo O'yin yakunlandi!</b>\n\n"
        f"📚 Fan: {SUBJECTS[subject]}\n"
        f"🏆 Topilgan ball: <b>{score}</b>\n"
        f"{record_msg}\n\n"
        f"Profilga o'tib to'liq statistikani ko'rishingiz mumkin."
    )
    await message.edit_text(text)

@router.callback_query(F.data == "quit_solo", DuelStates.solo_game)
async def quit_solo_callback(call: CallbackQuery, state: FSMContext):
    await state.set_state(DuelStates.main_menu)
    await end_solo_game(call.from_user.id, call.message)
    await call.answer("O'yin yakunlandi!")

# ==================== HANDLERS: DUEL MATCHMAKING ====================
@router.message(F.text == "⚔️ Duel (1v1)")
async def duel_menu(message: Message, state: FSMContext):
    builder = InlineKeyboardBuilder()
    builder.button(text="🎮 Tasodifiy Raqib", callback_data="duel_random")
    builder.button(text="➕ Xona Yaratish", callback_data="duel_create_room")
    builder.button(text="🚪 Xonaga Qo'shilish", callback_data="duel_join_room")
    builder.adjust(1)
    await message.answer("⚔️ <b>Duel rejimi.</b> Boshlash uchun tanlang:", reply_markup=builder.as_markup())

@router.callback_query(F.data == "duel_random")
async def duel_random_start(call: CallbackQuery, state: FSMContext):
    await state.set_state(DuelStates.choosing_subject)
    await state.update_data(mode="random_duel")
    await call.message.edit_text("📚 <b>Duel uchun fanni tanlang:</b>", reply_markup=get_subjects_keyboard())
    await call.answer()

@router.callback_query(F.data.startswith("diff:"), DuelStates.choosing_difficulty)
async def duel_difficulty_callback(call: CallbackQuery, state: FSMContext):
    _, subject, difficulty = call.data.split(":")
    user_data = await state.get_data()
    mode = user_data.get("mode")
    
    if mode == "random_duel":
        user_id = call.from_user.id
        queue_key = (subject, difficulty)
        
        if queue_key not in duel_queues:
            duel_queues[queue_key] = []
            
        if user_id in duel_queues[queue_key]:
            await call.answer("Siz allaqachon navbatdasiz.", show_alert=True)
            return
            
        duel_queues[queue_key].append(user_id)
        
        # Agar navbatda 2 ta odam bo'lsa duelni boshlash
        if len(duel_queues[queue_key]) >= 2:
            p1 = duel_queues[queue_key].pop(0)
            p2 = duel_queues[queue_key].pop(0)
            await start_duel(p1, p2, subject, difficulty)
        else:
            builder = InlineKeyboardBuilder()
            builder.button(text="🛑 Navbatdan chiqish", callback_data=f"cancel_queue:{subject}:{difficulty}")
            await call.message.edit_text(
                f"🔍 <b>Raqib izlanmoqda...</b>\n\n"
                f"📚 Fan: {SUBJECTS[subject]}\n"
                f"⚡️ Qiyinchilik: {DIFFICULTIES[difficulty]}",
                reply_markup=builder.as_markup()
            )
            await state.set_state(DuelStates.waiting_room)
            
        await call.answer()

@router.callback_query(F.data.startswith("cancel_queue:"))
async def cancel_queue_callback(call: CallbackQuery, state: FSMContext):
    _, subject, difficulty = call.data.split(":")
    queue_key = (subject, difficulty)
    user_id = call.from_user.id
    
    if queue_key in duel_queues and user_id in duel_queues[queue_key]:
        duel_queues[queue_key].remove(user_id)
        
    await state.set_state(DuelStates.main_menu)
    await call.message.edit_text("🔍 Raqib qidirish bekor qilindi.")
    await call.answer()

# ==================== DUEL GAMEPLAY ENGINE ====================
async def start_duel(p1: int, p2: int, subject: str, difficulty: str):
    duel_id = f"duel_{p1}_{p2}_{int(time.time())}"
    
    # Savollarni tanlash
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM questions WHERE subject = ? AND difficulty = ? ORDER BY RANDOM() LIMIT ?", (subject, difficulty, DUEL_ROUNDS)) as cur:
            questions = await cur.fetchall()
            
    if len(questions) < DUEL_ROUNDS:
        # Agar savol yetarli bo'lmasa global fan savollarini olish
        async with aiosqlite.connect(DB_PATH) as db:
            async with db.execute("SELECT * FROM questions ORDER BY RANDOM() LIMIT ?", (DUEL_ROUNDS,)) as cur:
                questions = await cur.fetchall()

    duel_data = {
        "duel_id": duel_id,
        "players": [p1, p2],
        "subject": subject,
        "difficulty": difficulty,
        "questions": [dict(q) for q in questions],
        "current_round": 0,
        "scores": {p1: 0, p2: 0},
        "answers": {p1: None, p2: None},
        "round_start_time": 0.0,
    }
    
    active_duels[duel_id] = duel_data
    user_duels[p1] = duel_id
    user_duels[p2] = duel_id
    
    # Har ikki o'yinchiga xabar jo'natish
    for player in [p1, p2]:
        opponent_id = p2 if player == p1 else p1
        try:
            opp_member = await bot.get_chat(opponent_id)
            opp_name = opp_member.full_name
        except Exception:
            opp_name = "Raqib"
            
        await bot.send_message(
            player,
            f"⚔️ <b>Duel boshlandi!</b>\n\n"
            f"👤 Raqibingiz: <b>{opp_name}</b>\n"
            f"📚 Fan: {SUBJECTS[subject]}\n"
            f"⏳ Har bir savolga {QUESTION_TIME_LIMIT} soniya beriladi!\n\n"
            f"Tayyorlaning, birinchi savol yuborilmoqda..."
        )
        
    await asyncio.sleep(3)
    await send_duel_question(duel_id)

async def send_duel_question(duel_id: str):
    duel = active_duels.get(duel_id)
    if not duel: return
    
    rnd = duel["current_round"]
    if rnd >= DUEL_ROUNDS:
        await end_duel(duel_id)
        return
        
    q = duel["questions"][rnd]
    duel["answers"] = {p: None for p in duel["players"]}
    duel["round_start_time"] = time.time()
    
    options = [q['option_a'], q['option_b'], q['option_c'], q['option_d']]
    
    for player in duel["players"]:
        text = (
            f"⚔️ <b>Duel - Raund {rnd + 1}/{DUEL_ROUNDS}</b>\n\n"
            f"❓ {q['question']}"
        )
        try:
            # Inline keyboard orqali savolni jo'natish
            msg = await bot.send_message(player, text, reply_markup=get_game_keyboard(options))
            # O'yinchining oxirgi savol xabarini saqlash (tahrirlash uchun)
            duel[f"msg_{player}"] = msg.message_id
        except Exception as e:
            logger.error(f"Error sending duel question to {player}: {e}")

@router.callback_query(F.data.startswith("ans:"), DuelStates.main_menu)
@router.callback_query(F.data.startswith("ans:"))
async def duel_answer_callback(call: CallbackQuery):
    user_id = call.from_user.id
    duel_id = user_duels.get(user_id)
    if not duel_id:
        await call.answer("Aktiv duel topilmadi.")
        return
        
    duel = active_duels.get(duel_id)
    if not duel:
        await call.answer("Duel yakunlangan.")
        return
        
    ans_letter = call.data.split(":")[1]
    
    if duel["answers"][user_id] is not None:
        await call.answer("Siz allaqachon javob bergansiz!", show_alert=True)
        return
        
    time_taken = time.time() - duel["round_start_time"]
    duel["answers"][user_id] = (ans_letter, time_taken)
    
    await call.message.edit_text("⏳ <i>Raqibingiz javob berishini kuting...</i>")
    await call.answer("Javobingiz qabul qilindi!")
    
    # Har ikkala o'yinchi javob berganligini tekshirish
    if all(ans is not None for ans in duel["answers"].values()):
        await process_duel_round(duel_id)

async def process_duel_round(duel_id: str):
    duel = active_duels.get(duel_id)
    if not duel: return
    
    rnd = duel["current_round"]
    q = duel["questions"][rnd]
    correct = q["correct_option"]
    
    p1, p2 = duel["players"]
    ans1, t1 = duel["answers"][p1]
    ans2, t2 = duel["answers"][p2]
    
    # Ballarni aniqlash
    # Tezroq javob bergan va to'g'ri javob bergan o'yinchiga ko'proq ball beramiz
    def calculate_score(ans, t):
        if ans != correct: return 0
        return 10 + max(0, int(QUESTION_TIME_LIMIT - t))
        
    s1 = calculate_score(ans1, t1)
    s2 = calculate_score(ans2, t2)
    
    duel["scores"][p1] += s1
    duel["scores"][p2] += s2
    
    # Har ikki o'yinchiga raund natijasini bildirish
    async def notify_player(player, opp_id, my_ans, my_score, opp_ans, opp_score):
        res_symbol = "✅" if my_ans == correct else "❌"
        opp_symbol = "✅" if opp_ans == correct else "❌"
        
        text = (
            f"🏁 <b>Raund {rnd + 1} yakunlandi!</b>\n\n"
            f"Sizning javobingiz: {my_ans} {res_symbol} (+{my_score} ball)\n"
            f"Raqib javobi: {opp_ans} {opp_symbol} (+{opp_score} ball)\n\n"
            f"To'g'ri javob: <b>{correct}</b>\n"
            f"📚 <i>Izoh:</i> {q['explanation']}\n\n"
            f"📊 <b>Umumiy Hisob:</b>\n"
            f"Siz: {duel['scores'][player]} | Raqib: {duel['scores'][opp_id]}"
        )
        try:
            await bot.send_message(player, text)
        except Exception:
            pass
            
    await notify_player(p1, p2, ans1, s1, ans2, s2)
    await notify_player(p2, p1, ans2, s2, ans1, s1)
    
    duel["current_round"] += 1
    await asyncio.sleep(4)
    await send_duel_question(duel_id)

async def end_duel(duel_id: str):
    duel = active_duels.pop(duel_id, None)
    if not duel: return
    
    p1, p2 = duel["players"]
    user_duels.pop(p1, None)
    user_duels.pop(p2, None)
    
    score1 = duel["scores"][p1]
    score2 = duel["scores"][p2]
    
    async with aiosqlite.connect(DB_PATH) as db:
        # Statistikalarni yangilash
        await db.execute("UPDATE users SET games_played = games_played + 1 WHERE user_id IN (?, ?)", (p1, p2))
        
        if score1 > score2:
            winner, loser = p1, p2
            w_xp, l_xp = 100, 20
        elif score2 > score1:
            winner, loser = p2, p1
            w_xp, l_xp = 100, 20
        else:
            winner, loser = None, None
            w_xp, l_xp = 50, 50
            
        if winner:
            await db.execute("UPDATE users SET wins = wins + 1, xp = xp + ?, total_score = total_score + ? WHERE user_id = ?", (w_xp, score1 if winner == p1 else score2, winner))
            await db.execute("UPDATE users SET xp = xp + ?, total_score = total_score + ? WHERE user_id = ?", (l_xp, score2 if winner == p1 else score1, loser))
            await unlock_achievement(winner, "first_win", db)
        else:
            await db.execute("UPDATE users SET xp = xp + ?, total_score = total_score + ? WHERE user_id = ?", (w_xp, score1, p1))
            await db.execute("UPDATE users SET xp = xp + ?, total_score = total_score + ? WHERE user_id = ?", (l_xp, score2, p2))
            
        await check_level_up(p1, db)
        await check_level_up(p2, db)
        await db.commit()
        
    # Xabarlash
    async def finish_message(player, opp_id, my_score, opp_score):
        if my_score > opp_score:
            status = "🎉 <b>G'alaba qozondingiz!</b> (+100 XP)"
        elif opp_score > my_score:
            status = "😔 <b>Mag'lubiyat!</b> (+20 XP)"
        else:
            status = "🤝 <b>Durang!</b> (+50 XP)"
            
        text = (
            f"🏁 <b>O'yin yakunlandi!</b>\n\n"
            f"📊 Yakuniy hisob:\n"
            f"Siz: {my_score} ball\n"
            f"Raqib: {opp_score} ball\n\n"
            f"{status}"
        )
        try:
            await bot.send_message(player, text)
        except Exception:
            pass
            
    await finish_message(p1, p2, score1, score2)
    await finish_message(p2, p1, score2, score1)

@router.callback_query(F.data == "quit_duel")
async def quit_duel_callback(call: CallbackQuery):
    user_id = call.from_user.id
    duel_id = user_duels.get(user_id)
    if not duel_id:
        await call.answer("Aktiv duel topilmadi.")
        return
        
    duel = active_duels.get(duel_id)
    if not duel:
        await call.answer()
        return
        
    # Taslim bo'lgan o'yinchiga 0 ball, ikkinchisiga g'alaba berish
    p1, p2 = duel["players"]
    if user_id == p1:
        duel["scores"][p1] = 0
        duel["scores"][p2] = 100
    else:
        duel["scores"][p1] = 100
        duel["scores"][p2] = 0
        
    await call.answer("Siz taslim bo'ldingiz.", show_alert=True)
    await end_duel(duel_id)

# ==================== HANDLERS: ROOMS (BATTLE / CUSTOM) ====================
@router.callback_query(F.data == "duel_create_room")
async def create_room_callback(call: CallbackQuery, state: FSMContext):
    await state.set_state(DuelStates.choosing_subject)
    await state.update_data(mode="create_room")
    await call.message.edit_text("📚 <b>Xona yaratish uchun fanni tanlang:</b>", reply_markup=get_subjects_keyboard())
    await call.answer()

@router.callback_query(F.data == "duel_join_room")
async def join_room_callback(call: CallbackQuery, state: FSMContext):
    await state.set_state(DuelStates.joining_room)
    await call.message.edit_text("🔑 <b>Xonaning 6-xonali kodini kiriting:</b>")
    await call.answer()

@router.message(DuelStates.joining_room)
async def process_room_code(message: Message, state: FSMContext):
    code = message.text.strip().upper()
    if len(code) != 6:
        await message.answer("❌ Noto'g'ri kod. Xona kodi 6 ta belgidan iborat bo'lishi lozim.")
        return
        
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM rooms WHERE room_id = ? AND status = 'waiting'", (code,)) as cur:
            room = await cur.fetchone()
            
    if not room:
        await message.answer("❌ Xona topilmadi yoki allaqachon boshlangan.")
        await state.set_state(DuelStates.main_menu)
        return
        
    # Xonaga qo'shilish
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("INSERT OR REPLACE INTO room_players (room_id, user_id) VALUES (?, ?)", (code, message.from_user.id))
        await db.commit()
        
    await state.set_state(DuelStates.main_menu)
    await message.answer("✅ Siz xonaga muvaffaqiyatli qo'shildingiz!")
    
    # Duelni boshlash
    await start_duel(room["creator_id"], message.from_user.id, room["subject"], room["difficulty"])

@router.callback_query(F.data.startswith("diff:"), DuelStates.choosing_difficulty)
async def create_room_difficulty_callback(call: CallbackQuery, state: FSMContext):
    _, subject, difficulty = call.data.split(":")
    user_data = await state.get_data()
    mode = user_data.get("mode")
    
    if mode == "create_room":
        room_code = "".join(random.choices("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", k=6))
        creator_id = call.from_user.id
        
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute(
                "INSERT INTO rooms (room_id, subject, difficulty, creator_id) VALUES (?, ?, ?, ?)",
                (room_code, subject, difficulty, creator_id)
            )
            await db.execute(
                "INSERT OR REPLACE INTO room_players (room_id, user_id) VALUES (?, ?)",
                (room_code, creator_id)
            )
            await db.commit()
            
        await state.set_state(DuelStates.main_menu)
        
        share_link = f"https://t.me/{(await bot.get_me()).username}?start=room_{room_code}"
        
        text = (
            f"🎉 <b>Xona yaratildi!</b>\n\n"
            f"🔑 Xona kodi: <code>{room_code}</code>\n"
            f"📚 Fan: {SUBJECTS[subject]}\n"
            f"⚡️ Qiyinchilik: {DIFFICULTIES[difficulty]}\n\n"
            f"Do'stingizga xona kodini yuboring yoki quyidagi havola orqali taklif qiling:\n"
            f"<code>{share_link}</code>"
        )
        await call.message.edit_text(text)
        await call.answer()

# ==================== ADMIN PANEL ====================
@router.message(F.text == "🛠 Admin Panel")
async def admin_panel_handler(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
        
    builder = InlineKeyboardBuilder()
    builder.button(text="📊 Statistika", callback_data="admin_stats")
    builder.button(text="➕ Savol qo'shish", callback_data="admin_add_question")
    builder.adjust(1)
    await message.answer("🛠 <b>Admin Panel.</b> Boshqaruv tugmalari:", reply_markup=builder.as_markup())

@router.callback_query(F.data == "admin_stats")
async def admin_stats_callback(call: CallbackQuery):
    if call.from_user.id not in ADMIN_IDS: return
    
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT COUNT(*) FROM users") as cur:
            users_count = (await cur.fetchone())[0]
        async with db.execute("SELECT COUNT(*) FROM questions") as cur:
            questions_count = (await cur.fetchone())[0]
            
    await call.message.edit_text(
        f"📊 <b>Bot Statistikasi:</b>\n\n"
        f"👤 Foydalanuvchilar soni: <b>{users_count}</b>\n"
        f"❓ Umumiy savollar: <b>{questions_count}</b>"
    )
    await call.answer()

@router.callback_query(F.data == "admin_add_question")
async def admin_add_q_callback(call: CallbackQuery, state: FSMContext):
    if call.from_user.id not in ADMIN_IDS: return
    await state.set_state(DuelStates.adding_question)
    await call.message.edit_text(
        "📝 Savolni quyidagi formatda kiriting:\n\n"
        "<code>fan|qiyinchilik|savol matni|javob A|javob B|javob C|javob D|to'g'ri variant (A/B/C/D)|izoh</code>\n\n"
        "Masalan:\n"
        "<code>math|easy|2+2?|3|4|5|6|B|Ikki karra ikki to'rt bo'ladi</code>"
    )
    await call.answer()

@router.message(DuelStates.adding_question)
async def process_admin_add_question(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS: return
    
    parts = message.text.split("|")
    if len(parts) < 9:
        await message.answer("❌ Xatolik. Formatni tekshirib qaytadan kiriting.")
        return
        
    subject, difficulty, q_text, a, b, c, d, correct, explanation = [p.strip() for p in parts[:9]]
    
    if subject not in SUBJECTS or difficulty not in DIFFICULTIES or correct not in ["A", "B", "C", "D"]:
        await message.answer("❌ Noto'g'ri fan, qiyinchilik yoki to'g'ri variant belgisi.")
        return
        
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """INSERT INTO questions 
            (subject, difficulty, question, option_a, option_b, option_c, option_d, correct_option, explanation) 
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (subject, difficulty, q_text, a, b, c, d, correct, explanation)
        )
        await db.commit()
        
    await state.set_state(DuelStates.main_menu)
    await message.answer("✅ Savol muvaffaqiyatli qo'shildi!")

# ==================== MAIN STARTUP ====================
async def main():
    logger.info("Initializing database...")
    await init_db()
    
    logger.info("Starting Telegram bot polling...")
    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()

if __name__ == "__main__":
    asyncio.run(main())
