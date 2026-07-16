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
import time
from datetime import datetime, timedelta
from typing import Optional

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
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

# ==================== CONFIG ====================
BOT_TOKEN = "8889294218:AAFVoJ4SCJ2x8L6PuF9glOTET0OG5zc1ctY"
DB_PATH = "duel_bot.db"
ADMIN_IDS = 12345678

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

# ==================== FSM STATES ====================
class DuelStates(StatesGroup):
    choosing_subject = State()
    choosing_difficulty = State()
    waiting_room = State()
    in_game = State()
    solo_game = State()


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
# ==PLACEHOLDER_SPLIT==