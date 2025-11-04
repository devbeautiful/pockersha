import logging
import sqlite3
import re
import os
from dotenv import load_dotenv
from urllib.parse import quote_plus 
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, ReplyKeyboardRemove
import telegram 
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

# Установка логирования
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)
logger = logging.getLogger(__name__)

# --- КОНФИГУРАЦИЯ ---
load_dotenv()  # Загружаем .env файл

TOKEN = os.getenv("BOT_TOKEN")
print("BOT_TOKEN:", TOKEN)
DB_NAME = "dating_bot.db"

# Определяем этапы диалога (FSM)
# UPDATED: Добавлен AWAIT_GENDER и AWAIT_SEARCH_GENDER
PROFILE_SETUP, AWAIT_GENDER, AWAIT_SEARCH_GENDER, AWAIT_BIO, AWAIT_PHOTO, SWIPING = range(6) 
# Расширяем этапы
AWAIT_NEW_NAME, AWAIT_NEW_AGE, AWAIT_LOCATION = range(6, 9) 

# Константы для инлайн-кнопок
DELETE_PROFILE_CALLBACK = "delete_profile_prompt" 
CONFIRM_DELETE_CALLBACK = "confirm_delete_action" 
CHANGE_BIO_CALLBACK = "change_bio_data"
CHANGE_NAME_CALLBACK = "change_name_data"   
CHANGE_AGE_CALLBACK = "change_age_data"    
CHANGE_PHOTO_CALLBACK = "change_photo_data"  
CHANGE_LOCATION_CALLBACK = "change_location_data" 
# NEW: Константа для смены пола поиска
CHANGE_SEARCH_GENDER_CALLBACK = "change_search_gender_data" 
SKIP_BIO_CALLBACK = "skip_bio_registration"
BACK_TO_PROFILE_CALLBACK = "back_to_profile" 
VIEW_PROFILE_PATTERN = "view_profile_" 
SUPPORT_HANDLE = "t.me/@xqzov"
SHOW_PENDING_LIKES_CALLBACK = "show_likes" 

# NEW: Константы для пола
MALE = "male"
FEMALE = "female"
EMOJI_MALE = "👨"
EMOJI_FEMALE = "👩"
GENDER_MALE_CALLBACK = "select_gender_male"
GENDER_FEMALE_CALLBACK = "select_gender_female"

# NEW: Константы для поиска по полу
SEARCH_MALE = "male"
SEARCH_FEMALE = "female"
SEARCH_ALL = "all"
EMOJI_SEARCH_MALE = "👨"
EMOJI_SEARCH_FEMALE = "👩"
EMOJI_SEARCH_ALL = "👨‍👩‍"
SEARCH_GENDER_MALE_CALLBACK = "search_gender_male"
SEARCH_GENDER_FEMALE_CALLBACK = "search_gender_female"
SEARCH_GENDER_ALL_CALLBACK = "search_gender_all"

# NEW: Константы для обработки лайков
LIKE_ACCEPT_CALLBACK = "like_accept" 
LIKE_REJECT_CALLBACK = "like_reject" 
SUPPORT_BUTTON_TEXT = "Поддержка 🆘" 

# --- ГЕОЛОКАЦИЯ: MOCK ФУНКЦИЯ ---

def get_city_name_from_coords(lat: float, lon: float) -> str:
    """
    *** MOCK ФУНКЦИЯ ***
    """
    
    # Покровск (пример пользователя: 61.44, 129.03)
    if 61.4 < lat < 61.5 and 129.0 < lon < 129.1:
        return "Покровск"
    # Имитация для крупных городов
    elif 55.0 < lat < 57.0 and 37.0 < lon < 38.0:
        return "Москва"
    elif 59.0 < lat < 61.0 and 30.0 < lon < 31.0:
        return "Санкт-Петербург"
    elif 34.0 < lat < 35.0 and -119.0 < lon < -117.0:
        return "Лос-Анджелес"
    elif 48.0 < lat < 49.0 and 2.0 < lon < 3.0:
        return "Париж"
    else:
        # Общий ответ для других мест. Используем нейтральное имя.
        return "Ближайший крупный город"

# --- КЛАВИАТУРЫ ---

def get_main_keyboard(user_id: int):
    """Возвращает постоянную клавиатуру для режима свайпов с отображением числа лайков."""
    
    pending_likes_count = get_pending_likes_count(user_id)
    
    # Отображаем количество новых лайков в кнопке
    likes_button_text = f"❤️‍🔥 Лайки ({pending_likes_count})" if pending_likes_count > 0 else "❤️ Лайки"
    
    keyboard = [
        ["🔎 Лента", likes_button_text],
        ["👤 Профиль"],
        [SUPPORT_BUTTON_TEXT]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True, one_time_keyboard=False)

async def support_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Обрабатывает нажатие кнопки 'Поддержка', отправляя сообщение с инлайн-кнопкой-ссылкой."""
    
    message_text = (
        "Если у вас возникли вопросы, проблемы или предложения по работе бота, "
        "вы можете связаться с нашей командой поддержки.\n\n"
        "Нажмите на кнопку ниже, чтобы перейти в чат с оператором."
    )

    support_handle_url = SUPPORT_HANDLE if SUPPORT_HANDLE.startswith('http') else f"https://{SUPPORT_HANDLE}"
    
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("Связаться с поддержкой", url=support_handle_url)]
    ])

    await update.message.reply_text(
        message_text,
        reply_markup=keyboard
    )
    return SWIPING

def get_profile_inline_keyboard(search_gender: str = None):
    """Возвращает инлайн-клавиатуру с кнопками изменения и удаления анкеты. (UPDATED)"""
    
    # NEW: Динамический текст для кнопки поиска
    if search_gender == SEARCH_MALE:
        search_gender_text = f"🔎 Ищу: {EMOJI_SEARCH_MALE} Мужчин"
    elif search_gender == SEARCH_FEMALE:
        search_gender_text = f"🔎 Ищу: {EMOJI_SEARCH_FEMALE} Женщин"
    elif search_gender == SEARCH_ALL:
        search_gender_text = f"🔎 Ищу: {EMOJI_SEARCH_ALL} Всех"
    else:
        search_gender_text = "🔎 Ищу: (Не указано)"
        
    keyboard = [
        [
            InlineKeyboardButton("👤 Имя", callback_data=CHANGE_NAME_CALLBACK),
            InlineKeyboardButton("👦🏻 Возраст", callback_data=CHANGE_AGE_CALLBACK),
            InlineKeyboardButton("🌏", callback_data=CHANGE_LOCATION_CALLBACK), 
        ],
        [
            InlineKeyboardButton("📝 Описание", callback_data=CHANGE_BIO_CALLBACK),
        ],
        # NEW: Кнопка добавлена между Описанием и Фото (на новой строке)
        [
            InlineKeyboardButton(search_gender_text, callback_data=CHANGE_SEARCH_GENDER_CALLBACK)
        ],
        [
            InlineKeyboardButton("📷 Фото", callback_data=CHANGE_PHOTO_CALLBACK)
        ],
        [
            InlineKeyboardButton("🗑️ Удалить анкету", callback_data=DELETE_PROFILE_CALLBACK)
        ]
    ]
    return InlineKeyboardMarkup(keyboard)

def get_gender_keyboard() -> InlineKeyboardMarkup:
    """Клавиатура для выбора пола при регистрации. (NEW)"""
    keyboard = [
        [
            InlineKeyboardButton(f"{EMOJI_MALE} Мужской", callback_data=GENDER_MALE_CALLBACK),
            InlineKeyboardButton(f"{EMOJI_FEMALE} Женский", callback_data=GENDER_FEMALE_CALLBACK),
        ],
    ]
    return InlineKeyboardMarkup(keyboard)

def get_search_gender_keyboard(is_editing: bool = False) -> InlineKeyboardMarkup:
    """Клавиатура для выбора пола для поиска. (NEW)"""
    keyboard = [
        [
            InlineKeyboardButton(f"{EMOJI_SEARCH_MALE} Мужчин", callback_data=SEARCH_GENDER_MALE_CALLBACK),
            InlineKeyboardButton(f"{EMOJI_SEARCH_FEMALE} Женщин", callback_data=SEARCH_GENDER_FEMALE_CALLBACK),
            InlineKeyboardButton(f"{EMOJI_SEARCH_ALL} Всех", callback_data=SEARCH_GENDER_ALL_CALLBACK),
        ],
    ]
    if is_editing:
        keyboard.append([InlineKeyboardButton("↩️ Назад", callback_data=BACK_TO_PROFILE_CALLBACK)])
    return InlineKeyboardMarkup(keyboard)

def get_back_inline_keyboard():
    """Возвращает клавиатуру только с кнопкой 'Назад'."""
    keyboard = [[InlineKeyboardButton("↩️ Назад", callback_data=BACK_TO_PROFILE_CALLBACK)]]
    return InlineKeyboardMarkup(keyboard)

def get_confirm_delete_keyboard():
    """Клавиатура для подтверждения удаления."""
    keyboard = [
        [InlineKeyboardButton("✅ Да, удалить", callback_data=CONFIRM_DELETE_CALLBACK)],
        [InlineKeyboardButton("↩️ Назад", callback_data=BACK_TO_PROFILE_CALLBACK)]
    ]
    return InlineKeyboardMarkup(keyboard)

def get_request_location_keyboard():
    """Клавиатура для запроса геолокации."""
    keyboard = [
        [
            telegram.KeyboardButton("📍 Отправить геолокацию", request_location=True)
        ]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True, one_time_keyboard=True) 

def get_view_button_keyboard(swiper_id: int):
    """Возвращает инлайн-клавиатуру с кнопкой 'Посмотреть анкету'."""
    keyboard = [
        [
            InlineKeyboardButton("✨ Посмотреть анкету", callback_data=f"{VIEW_PROFILE_PATTERN}{swiper_id}")
        ]
    ]
    return InlineKeyboardMarkup(keyboard)


# --- РАБОТА С БАЗОЙ ДАННЫХ (SQLite) ---

def init_db():
    """Создание таблиц базы данных и проверка наличия всех необходимых колонок. (UPDATED)"""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    # 1. Создание основной таблицы (если она не существует) с актуальной схемой
    # Добавлено поле 'gender' и 'search_gender'
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY,
            name TEXT,
            age INTEGER,
            gender TEXT, 
            search_gender TEXT, 
            bio TEXT,
            photo_id TEXT,
            username TEXT, 
            latitude REAL,      
            longitude REAL,     
            city_name TEXT,     
            state INTEGER DEFAULT 0
        )
    """)
    
    # 2. Проверка и добавление недостающих колонок
    def add_column_if_not_exists(column_name, column_type, table_name="users"):
        try:
            cursor.execute(f"SELECT {column_name} FROM {table_name} LIMIT 1")
        except sqlite3.OperationalError:
            logger.warning(f"Колонка '{column_name}' отсутствует. Добавляем ее в таблицу {table_name}.")
            cursor.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_type}")

    add_column_if_not_exists('photo_id', 'TEXT')
    add_column_if_not_exists('latitude', 'REAL')
    add_column_if_not_exists('longitude', 'REAL')
    add_column_if_not_exists('city_name', 'TEXT')
    add_column_if_not_exists('username', 'TEXT')
    # NEW: Добавляем колонку 'gender'
    add_column_if_not_exists('gender', 'TEXT')
    # NEW: Добавляем колонку 'search_gender'
    add_column_if_not_exists('search_gender', 'TEXT')
    
    # 3. Создание таблицы лайков 
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS likes (
            swiper_id INTEGER,
            target_id INTEGER,
            viewed_by_target INTEGER DEFAULT 0, 
            PRIMARY KEY (swiper_id, target_id)
        )
    """)
    add_column_if_not_exists('viewed_by_target', 'INTEGER DEFAULT 0', table_name="likes")

    conn.commit()
    conn.close()

def get_db_connection():
    """Получить соединение с базой данных."""
    return sqlite3.connect(DB_NAME)

def get_user_profile(user_id):
    """Получить профиль пользователя, включая данные геолокации и пола. (UPDATED)"""
    conn = get_db_connection()
    cursor = conn.cursor()
    # Добавлен 'gender' и 'search_gender' в выборку
    cursor.execute(
        "SELECT name, age, gender, bio, photo_id, username, state, latitude, longitude, city_name, search_gender FROM users WHERE id = ?", 
        (user_id,)
    )
    data = cursor.fetchone()
    conn.close()
    if data:
        # Добавлен 'gender' и 'search_gender'
        return {
            'name': data[0], 'age': data[1], 'gender': data[2], 'bio': data[3], 
            'photo_id': data[4], 'username': data[5], 'state': data[6],
            'latitude': data[7], 'longitude': data[8], 'city_name': data[9],
            'search_gender': data[10] # NEW
        }
    return None

def update_user_state(user_id, state):
    """Обновить состояние FSM пользователя в БД."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET state = ? WHERE id = ?", (state, user_id))
    conn.commit()
    conn.close()

def delete_user_profile_from_db(user_id):
    """Удаляет профиль пользователя, его лайки из БД."""
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM users WHERE id = ?", (user_id,))
        cursor.execute("DELETE FROM likes WHERE swiper_id = ? OR target_id = ?", (user_id, user_id))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"Ошибка при удалении профиля {user_id}: {e}")
        return False
    finally:
        conn.close()
        
def save_swipe(swiper_id, target_id, is_like: bool):
    """Сохраняет лайк или дизлайк в базу данных."""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    if is_like:
        cursor.execute("INSERT OR IGNORE INTO likes (swiper_id, target_id) VALUES (?, ?)", (swiper_id, target_id))
    else:
        cursor.execute("INSERT OR IGNORE INTO likes (swiper_id, target_id, viewed_by_target) VALUES (?, ?, 2)", (swiper_id, target_id))

    conn.commit()
    conn.close()

def check_for_reciprocal_like(user_a_id, user_b_id):
    """Проверяет, лайкнул ли B пользователя A."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT 1 FROM likes WHERE swiper_id = ? AND target_id = ? LIMIT 1", 
        (user_b_id, user_a_id)
    )
    b_likes_a = cursor.fetchone() is not None
    conn.close()
    return b_likes_a

def get_pending_likes_count(user_id):
    """Считает количество пользователей, которые лайкнули user_id, но чей лайк еще не был обработан (viewed_by_target = 0)."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT COUNT(*) FROM likes WHERE target_id = ? AND viewed_by_target = 0", 
        (user_id,)
    )
    count = cursor.fetchone()[0]
    conn.close()
    return count

def get_next_pending_like_id(user_id):
    """Возвращает ID следующего пользователя, который лайкнул user_id, но чей лайк не обработан."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT swiper_id FROM likes WHERE target_id = ? AND viewed_by_target = 0 LIMIT 1", 
        (user_id,)
    )
    data = cursor.fetchone()
    conn.close()
    return data[0] if data else None

def set_like_status(swiper_id, target_id, status: int):
    """Устанавливает статус лайка (viewed_by_target)."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE likes SET viewed_by_target = ? WHERE swiper_id = ? AND target_id = ?",
        (status, swiper_id, target_id)
    )
    conn.commit()
    conn.close()


# --- ФУНКЦИИ БОТА (ХЭНДЛЕРЫ) ---

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Обрабатывает /start и инициализирует регистрацию/свайпы. (UPDATED)"""
    user_id = update.effective_user.id
    profile = get_user_profile(user_id)
    
    username = update.effective_user.username
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Создаем или обновляем запись пользователя
    cursor.execute(
        "INSERT OR IGNORE INTO users (id, username, state) VALUES (?, ?, ?)",
        (user_id, username, PROFILE_SETUP)
    )
    cursor.execute("UPDATE users SET username = ? WHERE id = ?", (username, user_id))
    conn.commit()
    conn.close()

    # Проверка, полностью ли заполнен профиль (NEW: Добавлена проверка search_gender)
    if profile and profile.get('name') and profile.get('gender') and profile.get('search_gender') and profile.get('latitude') is not None:
        await update.message.reply_text(f"С возвращением, {profile['name']}! Сейчас подберем тебе кого-нибудь...",
                                        reply_markup=get_main_keyboard(user_id))
        update_user_state(user_id, SWIPING)
        return await show_next_profile(update, context)
    else:
        # Начинаем или продолжаем регистрацию
        await update.message.reply_text(
            "👋 Привет! Я *Покерша*. Для начала, пожалуйста, напиши *свое имя и возраст* \n(например: 'Покерша, 18').",
            reply_markup=ReplyKeyboardRemove(),
            parse_mode='Markdown'
        )
        update_user_state(user_id, PROFILE_SETUP)
        return PROFILE_SETUP


async def save_profile_data(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Сохранение имени и возраста, переход к выбору пола. (UPDATED)"""
    text = update.message.text
    user_id = update.effective_user.id
    username = update.effective_user.username
    
    try:
        match = re.search(r"(.+?)[,\s]+\s*(\d{1,3})\s*$", text)
        if not match:
            raise ValueError("Неправильный формат")
            
        name = match.group(1).strip()
        age = int(match.group(2))
        
        if age < 14 or age > 99:
             await update.message.reply_text(
                "❌ Возраст должен быть от 14 до 99 лет. Пожалуйста, введи *имя, возраст* (например: 'Артем, 30')."
            )
             return PROFILE_SETUP
        
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Обновляем имя, возраст и устанавливаем state для выбора пола
        cursor.execute(
            "UPDATE users SET name = ?, age = ?, username = ?, state = ? WHERE id = ?",
            (name, age, username, AWAIT_GENDER, user_id)
        )
        conn.commit()
        conn.close()
        
        # NEW: Запрос пола
        await context.bot.send_message(
            chat_id=user_id,
            text="✅ Имя и возраст сохранены. Теперь выберите ваш пол:",
            reply_markup=get_gender_keyboard()
        )
        return AWAIT_GENDER
    except ValueError:
        await update.message.reply_text(
            "Неправильный формат. Пожалуйста, введи *имя, возраст* (например: 'Артем, 30')."
        )
        return PROFILE_SETUP


async def save_gender(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Сохраняет пол, переход к выбору пола для поиска. (UPDATED)"""
    query = update.callback_query
    await query.answer()
    
    user_id = query.from_user.id
    gender_choice = query.data
    
    if gender_choice == GENDER_MALE_CALLBACK:
        gender = MALE
    elif gender_choice == GENDER_FEMALE_CALLBACK:
        gender = FEMALE
    else:
        # Не должно случиться
        await query.edit_message_text("Неверный выбор. Пожалуйста, попробуйте еще раз.", reply_markup=get_gender_keyboard())
        return AWAIT_GENDER
        
    conn = get_db_connection()
    cursor = conn.cursor()
    # Обновляем пол и устанавливаем state для выбора пола поиска (AWAIT_SEARCH_GENDER)
    cursor.execute("UPDATE users SET gender = ?, state = ? WHERE id = ?", (gender, AWAIT_SEARCH_GENDER, user_id))
    conn.commit()
    conn.close()
    
    await query.edit_message_text(
        f"✅ Пол ({EMOJI_MALE if gender == MALE else EMOJI_FEMALE}) сохранен.\n\n"
        "🔎 **Кого вы ищете?**",
        parse_mode='Markdown',
        reply_markup=get_search_gender_keyboard(is_editing=False)
    )
    return AWAIT_SEARCH_GENDER

async def save_search_gender(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Сохраняет пол для поиска, переход к вводу описания или профилю. (NEW)"""
    query = update.callback_query
    await query.answer()
    
    user_id = query.from_user.id
    choice = query.data
    
    search_gender = None
    search_gender_emoji = ""
    
    if choice == SEARCH_GENDER_MALE_CALLBACK:
        search_gender = SEARCH_MALE
        search_gender_emoji = EMOJI_SEARCH_MALE
    elif choice == SEARCH_GENDER_FEMALE_CALLBACK:
        search_gender = SEARCH_FEMALE
        search_gender_emoji = EMOJI_SEARCH_FEMALE
    elif choice == SEARCH_GENDER_ALL_CALLBACK:
        search_gender = SEARCH_ALL
        search_gender_emoji = EMOJI_SEARCH_ALL
    elif choice == BACK_TO_PROFILE_CALLBACK:
        # Это сработает только в режиме редактирования
        return await back_to_profile_callback(update, context)
    else:
        # Неверный выбор, не должно случиться
        await query.edit_message_text("Неверный выбор. Пожалуйста, попробуйте еще раз.")
        return AWAIT_SEARCH_GENDER
        
    # --- ЛОГИКА ИСПРАВЛЕНА ЗДЕСЬ ---
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    is_editing = context.user_data.pop('editing_profile', False)
    
    if is_editing:
        # Режим редактирования
        cursor.execute("UPDATE users SET search_gender = ?, state = ? WHERE id = ?", (search_gender, SWIPING, user_id))
        conn.commit()
        conn.close()
        
        await query.edit_message_text(f"✅ Предпочтения поиска обновлены: {search_gender_emoji}", reply_markup=None)
        
        # Отправляем сообщение с основной клавиатурой
        await context.bot.send_message(
            chat_id=user_id,
            text="Возвращаемся в профиль...",
            reply_markup=get_main_keyboard(user_id)
        )
        return await show_profile(update, context)
    else:
        # Первичная регистрация (ЗДЕСЬ БЫЛ ОРИГИНАЛЬНЫЙ БАГ)
        cursor.execute("UPDATE users SET search_gender = ?, state = ? WHERE id = ?", (search_gender, AWAIT_BIO, user_id))
        conn.commit()
        conn.close()
    
        # NEW: Клавиатура для пропуска
        skip_keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("⏭️ Пропустить", callback_data=SKIP_BIO_CALLBACK)]
        ])

        await query.edit_message_text(
            f"✅ Вы ищете: {search_gender_emoji}\n\n"
            "📝 Теперь напиши *описание* для своей анкеты (например, твои интересы или цели).",
            parse_mode='Markdown',
            reply_markup=skip_keyboard # <-- Вот правильное место
        )
        return AWAIT_BIO
        
    conn = get_db_connection()
    cursor = conn.cursor()
    
    is_editing = context.user_data.pop('editing_profile', False)
    
    if is_editing:
        # Режим редактирования
        cursor.execute("UPDATE users SET search_gender = ?, state = ? WHERE id = ?", (search_gender, SWIPING, user_id))
        conn.commit()
        conn.close()
        
        await query.edit_message_text(f"✅ Предпочтения поиска обновлены: {search_gender_emoji}", reply_markup=None)
        
        # Отправляем сообщение с основной клавиатурой
        await context.bot.send_message(
            chat_id=user_id,
            text="Возвращаемся в профиль...",
            reply_markup=get_main_keyboard(user_id)
        )
        return await show_profile(update, context)
    else:
        # Первичная регистрация
        cursor.execute("UPDATE users SET search_gender = ?, state = ? WHERE id = ?", (search_gender, AWAIT_BIO, user_id))
        conn.commit()
        conn.close()
    
        await query.edit_message_text(
            f"✅ Вы ищете: {search_gender_emoji}\n\n"
            "📝 Теперь напиши *описание* для своей анкеты (например, твои интересы или цели).",
            parse_mode='Markdown'
        )
        return AWAIT_BIO


async def save_bio(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Сохранение описания анкеты, переход к запросу геолокации/профилю."""
    user_id = update.effective_user.id
    bio = update.message.text.strip()
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    is_editing = context.user_data.pop('editing_profile', False)
    
    if is_editing:
        # Режим редактирования
        cursor.execute("UPDATE users SET bio = ?, state = ? WHERE id = ?", (bio, SWIPING, user_id)) 
        conn.commit()
        conn.close()
        await update.message.reply_text("✅ Описание обновлено!", reply_markup=get_main_keyboard(user_id))
        return await show_profile(update, context) 
    else:
        # Первичная регистрация: сохраняем, переходим к запросу геолокации
        cursor.execute("UPDATE users SET bio = ?, state = ? WHERE id = ?", (bio, AWAIT_LOCATION, user_id)) 
        conn.commit()
        conn.close()
        
        await update.message.reply_text(
            f"✅ Описание сохранено!\n\n"
            f"**Обязательный шаг:** Теперь, пожалуйста, отправь свою *актуальную геолокацию* "
            f"с помощью кнопки ниже. Это необходимо для поиска людей рядом.",
            parse_mode='Markdown',
            reply_markup=get_request_location_keyboard()
        )
        return AWAIT_LOCATION

async def skip_bio_registration(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Обрабатывает пропуск ввода описания при регистрации. (NEW)"""
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Сохраняем пустое описание (или NULL) и переходим к геолокации
    cursor.execute("UPDATE users SET bio = ?, state = ? WHERE id = ?", (None, AWAIT_LOCATION, user_id)) 
    conn.commit()
    conn.close()
    
    # Редактируем сообщение, убирая кнопку "Пропустить"
    await query.edit_message_text(
        f"✅ Описание пропущено.\n\n"
        f"**Обязательный шаг:** Теперь, пожалуйста, отправь свою *актуальную геолокацию* "
        f"с помощью кнопки ниже. Это необходимо для поиска людей рядом.",
        parse_mode='Markdown',
        reply_markup=None 
    )
    
    # Отправляем отдельным сообщением Reply-клавиатуру для запроса геолокации
    await context.bot.send_message(
        chat_id=user_id,
        text="Нажми кнопку '📍 Отправить геолокацию', чтобы продолжить:",
        reply_markup=get_request_location_keyboard()
    )
    
    return AWAIT_LOCATION

async def await_location(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Ожидает геолокацию от пользователя, сохраняет ее и переходит к фото."""
    user_id = update.effective_user.id
    
    if not update.message.location:
        await update.message.reply_text(
            "❌ Это не геолокация. Пожалуйста, отправьте свое местоположение с помощью кнопки **'📍 Отправить геолокацию'**.",
            parse_mode='Markdown',
            reply_markup=get_request_location_keyboard()
        )
        return AWAIT_LOCATION

    location = update.message.location
    lat = location.latitude
    lon = location.longitude
    
    city_name = get_city_name_from_coords(lat, lon) 
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    is_editing = context.user_data.pop('editing_profile', False)

    update_query = "UPDATE users SET latitude = ?, longitude = ?, city_name = ?, state = ? WHERE id = ?"
    
    if is_editing:
        # Режим редактирования
        cursor.execute(update_query, (lat, lon, city_name, SWIPING, user_id))
        conn.commit()
        conn.close()
        await update.message.reply_text(
            f"✅ Местоположение обновлено!\nГород: *{city_name}*", 
            parse_mode='Markdown',
            reply_markup=get_main_keyboard(user_id)
        )
        return await show_profile(update, context)
    else:
        # Первичная регистрация
        cursor.execute(update_query, (lat, lon, city_name, AWAIT_PHOTO, user_id))
        conn.commit()
        conn.close()

        # --- ИСПРАВЛЕН ТЕКСТ НИЖЕ ---
        await update.message.reply_text(
            f"✅ Местоположение сохранено!\nГород: *{city_name}*\n\n"
            f"Теперь можешь загрузить *фотографию* для своего профиля ",
            parse_mode='Markdown',
            reply_markup=ReplyKeyboardRemove()
        )
        return AWAIT_PHOTO

async def save_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Сохранение фотографии профиля."""
    user_id = update.effective_user.id
    photo_id = update.message.photo[-1].file_id 
    
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET photo_id = ?, state = ? WHERE id = ?", (photo_id, SWIPING, user_id))
    conn.commit()
    conn.close()
    
    is_editing = context.user_data.pop('editing_profile', False)
    
    if is_editing:
        await update.message.reply_text("✅ Фотография профиля обновлена!", reply_markup=get_main_keyboard(user_id))
        return await show_profile(update, context)
    else:
        await update.message.reply_text("✅ Фото сохранено! Начинаем свайпы.", reply_markup=get_main_keyboard(user_id))
        return await show_next_profile(update, context)


async def skip_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Пропуск добавления фото (для регистрации) или удаление фото (для редактирования)."""
    user_id = update.effective_user.id
    
    is_editing = context.user_data.pop('editing_profile', False)
    
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET photo_id = ?, state = ? WHERE id = ?", (None, SWIPING, user_id))
    conn.commit()
    conn.close()
    
    if is_editing:
        await update.message.reply_text("✅ Фотография удалена из анкеты!", reply_markup=get_main_keyboard(user_id))
        return await show_profile(update, context)
    else:
        await update.message.reply_text("Окей, начинаем охоту!", reply_markup=get_main_keyboard(user_id))
        return await show_next_profile(update, context)


async def show_profile(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Показывает текущий профиль пользователя с кнопками управления. (UPDATED)"""
    user_id = update.effective_user.id
    profile = get_user_profile(user_id)
    
    query = getattr(update, 'callback_query', None)
    
    # Проверка обязательных полей (NEW: Добавлена проверка search_gender)
    if not profile or not profile.get('name') or profile.get('gender') is None or profile.get('search_gender') is None or profile.get('latitude') is None:
        text = "Сначала заполните свой профиль, используя /start."
        if query:
            await query.answer("Сначала заполните свой профиль.")
            await context.bot.send_message(user_id, text, reply_markup=ReplyKeyboardRemove())
        else:
             await update.message.reply_text(text, reply_markup=ReplyKeyboardRemove())
        update_user_state(user_id, PROFILE_SETUP)
        return PROFILE_SETUP

    # --- ФОРМАТ ВЫВОДА ДЛЯ СОБСТВЕННОГО ПРОФИЛЯ ---
    city_name = profile.get('city_name', 'Не указан')
    
    # NEW: Определяем смайлик пола
    gender_emoji = EMOJI_MALE if profile['gender'] == MALE else EMOJI_FEMALE
    
    # Форматирование заголовка: Имя, Возраст, Смайлик пола, Город
    header_line = f"🔥 {gender_emoji} **{profile['name']}, {profile['age']}**\n🌏 {city_name}\n"

    location_details = ""
    if profile.get('latitude') is not None:
        location_details = (
            f"Координаты: {profile['latitude']:.4f}, {profile['longitude']:.4f}"
        )
    else:
         location_details = "❌ Местоположение не указано"

    # Формируем текст описания, только если он есть
    bio_text = ""
    if profile.get('bio'): # Проверяем, что bio не None и не пустое
        bio_text = f"_{profile['bio']}_\n\n"

    profile_text = (
        f"{header_line}\n"
        f"{bio_text}" # Вставляем описание или пустую строку
        f"Логин: @{profile['username'] if profile['username'] else '❌ Нет публичного логина'}\n"
    )
    # --- КОНЕЦ ФОРМАТИРОВАНИЯ ---
    
    # NEW: Передаем search_gender для корректного отображения кнопки
    profile_keyboard = get_profile_inline_keyboard(profile.get('search_gender'))
    
    if query:
        try:
            await query.answer()
            # Пытаемся редактировать, если это был callback
            if query.message.photo:
                 await query.edit_message_caption(caption="Загружаю ваш профиль...", reply_markup=None)
            else:
                await query.edit_message_text(text="Загружаю ваш профиль...", reply_markup=None)
        except Exception:
             # Если не получилось (например, сообщение слишком старое или это /back), просто продолжаем
             pass 

    # Отправка профиля
    if profile['photo_id'] and isinstance(profile['photo_id'], str) and len(profile['photo_id']) > 5:
        await context.bot.send_photo(
            chat_id=user_id,
            photo=profile['photo_id'],
            caption=profile_text,
            parse_mode='Markdown',
            reply_markup=profile_keyboard
        )
    else:
        await context.bot.send_message(
            chat_id=user_id, 
            text=profile_text, 
            parse_mode='Markdown',
            reply_markup=profile_keyboard
        )
            
    update_user_state(user_id, SWIPING)
    return SWIPING

# ... [Остальные хендлеры редактирования (change_location_callback, change_name_callback, save_new_name и т.д.) остаются без изменений] ...

async def change_location_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Обрабатывает 'Изменить местоположение'."""
    query = update.callback_query
    user_id = query.from_user.id
    
    await query.answer("Переход к изменению местоположения...")
    context.user_data['editing_profile'] = True
    update_user_state(user_id, AWAIT_LOCATION)
    
    back_keyboard = get_back_inline_keyboard() 
    location_keyboard = get_request_location_keyboard()
    
    # Удаляем инлайн-кнопки
    try:
        if query.message.photo:
            await query.edit_message_caption(caption="Ожидаю новое местоположение...", reply_markup=None)
        else:
            await query.edit_message_text(text="Ожидаю новое местоположение...", reply_markup=None)
    except Exception:
        pass
        
    await context.bot.send_message(
        chat_id=user_id,
        text="📍 **Отправьте новое местоположение.**\nНажмите кнопку ниже или используйте значок скрепки. "
             "Для отмены нажмите /back.",
        reply_markup=location_keyboard,
        parse_mode='Markdown'
    )
    # Отправляем сообщение с кнопкой Назад, чтобы ее можно было нажать
    await context.bot.send_message(
        chat_id=user_id,
        text="Нажмите 'Назад', чтобы отменить изменение:",
        reply_markup=back_keyboard
    )
    
    return AWAIT_LOCATION

async def change_name_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Обрабатывает 'Изменить имя'."""
    query = update.callback_query
    user_id = query.from_user.id
    await query.answer("Переход к изменению имени...")
    context.user_data['editing_profile'] = True
    update_user_state(user_id, AWAIT_NEW_NAME)
    back_keyboard = get_back_inline_keyboard() 
    
    try:
        caption_or_text = "✍️ Введите новое имя для вашей анкеты:"
        if query.message.photo:
            await query.edit_message_caption(caption=caption_or_text, reply_markup=back_keyboard)
        else:
            await query.edit_message_text(text=caption_or_text, reply_markup=back_keyboard)
    except telegram.error.BadRequest:
        await context.bot.send_message(
            chat_id=user_id,
            text="✍️ Введите новое имя для вашей анкеты:",
            reply_markup=back_keyboard 
        )
    return AWAIT_NEW_NAME

async def save_new_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Сохранение нового имени."""
    user_id = update.effective_user.id
    new_name = update.message.text.strip()
    context.user_data.pop('editing_profile', None)

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET name = ?, state = ? WHERE id = ?", (new_name, SWIPING, user_id))
    conn.commit()
    conn.close()
    
    await update.message.reply_text("✅ Имя обновлено!", reply_markup=get_main_keyboard(user_id))
    await show_profile(update, context) 
    return SWIPING


async def change_age_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Обрабатывает 'Изменить возраст'."""
    query = update.callback_query
    user_id = query.from_user.id
    
    await query.answer("Переход к изменению возраста...")
    context.user_data['editing_profile'] = True
    update_user_state(user_id, AWAIT_NEW_AGE)
    
    back_keyboard = get_back_inline_keyboard()
    caption_or_text = "👦🏻 Введите новый возраст (только число):"
    
    try:
        if query.message.photo:
            await query.edit_message_caption(
                caption=caption_or_text,
                reply_markup=back_keyboard 
            )
        else:
            await query.edit_message_text(
                text=caption_or_text,
                reply_markup=back_keyboard 
            )
    except Exception:
        await context.bot.send_message(
            chat_id=user_id,
            text=caption_or_text,
            reply_markup=back_keyboard 
        )
    
    return AWAIT_NEW_AGE

async def save_new_age(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Сохранение нового возраста."""
    user_id = update.effective_user.id
    text = update.message.text.strip()
    
    context.user_data.pop('editing_profile', None)
    
    try:
        new_age = int(text)
        if new_age <= 0 or new_age > 120:
            raise ValueError("Некорректный возраст")

        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET age = ?, state = ? WHERE id = ?", (new_age, SWIPING, user_id))
        conn.commit()
        conn.close()
        
        await update.message.reply_text("✅ Возраст обновлен!", reply_markup=get_main_keyboard(user_id))
        await show_profile(update, context)
        return SWIPING
        
    except ValueError:
        await update.message.reply_text("❌ Пожалуйста, введите корректный возраст в виде числа.", reply_markup=get_main_keyboard(user_id))
        update_user_state(user_id, SWIPING) 
        return SWIPING


async def change_bio_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Обрабатывает 'Изменить описание'."""
    query = update.callback_query
    user_id = query.from_user.id
    
    await query.answer("Переход к изменению описания...")
    context.user_data['editing_profile'] = True
    update_user_state(user_id, AWAIT_BIO)
    
    back_keyboard = get_back_inline_keyboard()
    caption_or_text = "✍️ Введите новое описание для своей анкеты:"
    
    try:
        if query.message.photo:
            await query.edit_message_caption(
                caption=caption_or_text,
                reply_markup=back_keyboard 
            )
        else:
            await query.edit_message_text(
                text=caption_or_text,
                reply_markup=back_keyboard 
            )
    except Exception:
        await context.bot.send_message(
            chat_id=user_id,
            text=caption_or_text,
            reply_markup=back_keyboard 
        )
    
    return AWAIT_BIO


async def change_photo_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Обрабатывает 'Изменить фото'."""
    query = update.callback_query
    user_id = query.from_user.id
    
    await query.answer("Переход к изменению фото...")
    context.user_data['editing_profile'] = True
    update_user_state(user_id, AWAIT_PHOTO)
    
    back_keyboard = get_back_inline_keyboard()
    
    # --- ИСПРАВЛЕН ТЕКСТ НИЖЕ ---
    caption_or_text = ("📷 Отправьте новое фото для вашей анкеты.")
    
    try:
        if query.message.photo:
            await query.edit_message_caption(
                caption=caption_or_text,
                reply_markup=back_keyboard 
            )
        else:
            await query.edit_message_text(
                text=caption_or_text,
                reply_markup=back_keyboard 
            )
    except Exception:
        await context.bot.send_message(
            chat_id=user_id,
            text=caption_or_text,
            reply_markup=back_keyboard 
        )
    
    return AWAIT_PHOTO

async def change_search_gender_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Обрабатывает 'Ищу (пол)'. (NEW)"""
    query = update.callback_query
    user_id = query.from_user.id
    
    await query.answer("Изменение пола для поиска...")
    context.user_data['editing_profile'] = True
    update_user_state(user_id, AWAIT_SEARCH_GENDER)
    
    keyboard = get_search_gender_keyboard(is_editing=True)
    caption_or_text = "🔎 **Кого вы ищете?**"
    
    try:
        if query.message.photo:
            await query.edit_message_caption(
                caption=caption_or_text,
                reply_markup=keyboard,
                parse_mode='Markdown'
            )
        else:
            await query.edit_message_text(
                text=caption_or_text,
                reply_markup=keyboard,
                parse_mode='Markdown'
            )
    except Exception:
        await context.bot.send_message(
            chat_id=user_id,
            text=caption_or_text,
            reply_markup=keyboard,
            parse_mode='Markdown'
        )
    
    return AWAIT_SEARCH_GENDER


async def back_to_profile_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Обрабатывает нажатие 'Назад' и возвращает к просмотру профиля. Может быть вызван по кнопке или /back."""
    user_id = update.effective_user.id
    
    context.user_data.pop('editing_profile', None) 
    context.user_data.pop('current_view', None) 
    context.user_data.pop('current_pending_like', None) 
    
    update_user_state(user_id, SWIPING)

    if update.callback_query:
        query = update.callback_query
        await query.answer("Возвращаемся в профиль...")
        
        try:
            if query.message.photo:
                await query.edit_message_caption(
                    caption="↩️ Отменено. Загружаю ваш профиль...",
                    reply_markup=None
                )
            else:
                await query.edit_message_text(
                    text="↩️ Отменено. Загружаю ваш профиль...",
                    reply_markup=None
                )
        except Exception:
            await context.bot.send_message(
                chat_id=user_id,
                text="↩️ Отменено. Загружаю ваш профиль...",
                reply_markup=get_main_keyboard(user_id)
            )
    else: 
        await update.message.reply_text("↩️ Отменено. Загружаю ваш профиль...", reply_markup=get_main_keyboard(user_id))
    
    return await show_profile(update, context)


async def delete_profile_prompt(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Запрашивает подтверждение удаления анкеты."""
    query = update.callback_query
    await query.answer("Подтверждение удаления...")
    
    confirmation_text = "⚠️ **Вы уверены, что хотите удалить свою анкету?** Это действие нельзя отменить."
    
    try:
        if query.message.photo:
            await query.edit_message_caption(
                caption=confirmation_text,
                reply_markup=get_confirm_delete_keyboard(),
                parse_mode='Markdown'
            )
        else:
            await query.edit_message_text(
                text=confirmation_text,
                reply_markup=get_confirm_delete_keyboard(),
                parse_mode='Markdown'
            )
    except Exception:
        await context.bot.send_message(
            chat_id=query.from_user.id,
            text=confirmation_text,
            reply_markup=get_confirm_delete_keyboard(),
            parse_mode='Markdown'
        )
    return SWIPING 

async def confirm_delete_profile(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Обрабатывает фактическое удаление после подтверждения."""
    query = update.callback_query
    user_id = query.from_user.id
    
    await query.answer("Удаление профиля...")

    if delete_user_profile_from_db(user_id):
        confirmation_text = "✅ **Анкета успешно удалена из базы данных.** Нажмите /start, чтобы создать новую."
        
        try:
            if query.message.photo:
                 await query.edit_message_caption(
                    caption=confirmation_text,
                    reply_markup=None, 
                    parse_mode='Markdown'
                )
            else:
                await query.edit_message_text(
                    text=confirmation_text,
                    reply_markup=None, 
                    parse_mode='Markdown'
                )
        except Exception:
             await context.bot.send_message(
                chat_id=user_id,
                text=confirmation_text,
                parse_mode='Markdown'
            )
        
        update_user_state(user_id, PROFILE_SETUP)
        
        await context.bot.send_message(
            chat_id=user_id,
            text="Вы вышли из режима свайпов. Отправьте /start для начала регистрации.",
            reply_markup=ReplyKeyboardRemove()
        )
        return PROFILE_SETUP
        
    else:
        await query.edit_message_text(
            text="❌ **Ошибка при удалении анкеты.** Попробуйте позже.",
            parse_mode='Markdown'
        )
        return SWIPING
        
# --- Логика свайпов (Main Swipe Screen) ---

async def get_next_match_id(swiper_id):
    """Находит следующего кандидата, на основе предпочтений swiper_id. (UPDATED)"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # 1. Получаем предпочтения swiper_id
    cursor.execute("SELECT search_gender FROM users WHERE id = ? LIMIT 1", (swiper_id,))
    user_prefs = cursor.fetchone()
    
    if not user_prefs or not user_prefs[0]:
        # Если предпочтения не установлены (старый юзер?), ищем всех
        search_gender_pref = SEARCH_ALL
    else:
        search_gender_pref = user_prefs[0]

    # 2. Составляем SQL запрос
    base_query = """
        SELECT id FROM users 
        WHERE id != ? 
          AND id NOT IN (SELECT target_id FROM likes WHERE swiper_id = ?)
          AND photo_id IS NOT NULL 
          AND city_name IS NOT NULL
    """
    params = [swiper_id, swiper_id]
    
    # Добавляем фильтр по полу
    if search_gender_pref == SEARCH_MALE:
        base_query += " AND gender = ? "
        params.append(SEARCH_MALE)
    elif search_gender_pref == SEARCH_FEMALE:
        base_query += " AND gender = ? "
        params.append(SEARCH_FEMALE)
    # Если SEARCH_ALL, то дополнительный фильтр не нужен
    
    base_query += " ORDER BY RANDOM() LIMIT 1"
    
    cursor.execute(base_query, tuple(params))
    
    next_id = cursor.fetchone()
    conn.close()
    return next_id[0] if next_id else None


async def show_next_profile(update: Update, context: ContextTypes.DEFAULT_TYPE, query=None) -> int:
    """Показывает следующий доступный профиль. (UPDATED)"""
    current_user_id = update.effective_user.id
    
    context.user_data.pop('current_pending_like', None)
    
    next_match_id = await get_next_match_id(current_user_id)
    
    if not next_match_id:
        text = "🤷‍♀️ Кажется, ты посмотрел(а) всех доступных пользователей! Попробуй позже."
        if query:
            try:
                if query.message.photo:
                    await query.edit_message_caption(caption=text, reply_markup=None)
                else:
                    await query.edit_message_text(text=text, reply_markup=None)
            except:
                 await context.bot.send_message(current_user_id, text, reply_markup=get_main_keyboard(current_user_id))
        elif update.message:
            await update.message.reply_text(text, reply_markup=get_main_keyboard(current_user_id))
        return SWIPING
    
    profile = get_user_profile(next_match_id)
    context.user_data['current_view'] = next_match_id
    
    # --- ФОРМАТ ВЫВОДА ДЛЯ СВАЙПА ---
    city_name = profile.get('city_name', 'Не указан')

    # NEW: Определяем смайлик пола для анкеты
    gender_emoji = EMOJI_MALE if profile['gender'] == MALE else EMOJI_FEMALE

    # Вставляем смайлик пола рядом с 🔥
    header_line = f"🔥 {gender_emoji} **{profile['name']}, {profile['age']}**\n🌏 {city_name}"

    profile_text = (
        f"{header_line}\n"
        f"_{profile['bio']}_"
    )
    # --- КОНЕЦ ФОРМАТИРОВАНИЯ ---
    
    keyboard = [
        [
            InlineKeyboardButton("🤮", callback_data="swipe_no"),
            InlineKeyboardButton("❤️ ", callback_data="swipe_yes"),
        ]
    ]
    reply_markup_inline = InlineKeyboardMarkup(keyboard)
    
    if query:
        try:
            await query.delete_message()
        except Exception:
            pass 
    
    if profile['photo_id']:
        await context.bot.send_photo(
            chat_id=current_user_id,
            photo=profile['photo_id'],
            caption=profile_text,
            parse_mode='Markdown',
            reply_markup=reply_markup_inline
        )
    else:
        await context.bot.send_message(
            chat_id=current_user_id,
            text=f"***[Профиль без фото]***\n\n{profile_text}",
            parse_mode='Markdown',
            reply_markup=reply_markup_inline
        )

    return SWIPING

async def swipe_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Обрабатывает лайк (swipe_yes) или дизлайк (swipe_no)."""
    query = update.callback_query
    await query.answer()
    
    swiper_id = query.from_user.id
    target_id = context.user_data.get('current_view')
    
    if not target_id:
        try:
            await query.delete_message()
        except Exception:
            pass 
        await context.bot.send_message(swiper_id, "❌ Ошибка: не удалось найти просматриваемую анкету. Нажмите 'Лента' еще раз.", reply_markup=get_main_keyboard(swiper_id))
        return SWIPING

    swipe_action = query.data.split('_')[1]
    is_like = (swipe_action == 'yes')
    
    # 1. Сохраняем действие
    save_swipe(swiper_id, target_id, is_like) 
    
    # 2. Проверяем мэтч, если это был лайк
    if is_like:
        if check_for_reciprocal_like(swiper_id, target_id):
            
            # МЭТЧ - лайк взаимный!
            target_profile = get_user_profile(target_id)
            target_username = target_profile.get('username', 'пользователем')
            target_name = target_profile.get('name', 'Пользователь')
            
            set_like_status(target_id, swiper_id, 1) # B liked A, и A только что лайкнул B (match)
            
            # Уведомление свайперу (А)
            await context.bot.send_message(
                swiper_id,
                f"🎉 **МЭТЧ!** Вы понравились друг другу!\n"
                f"Теперь вы можете написать @{target_username} ({target_name}).",
                parse_mode='Markdown'
            )
            
            # Уведомление целевому пользователю (Б)
            swiper_profile = get_user_profile(swiper_id) # NEW: Get swiper profile for username
            swiper_username = swiper_profile.get('username', 'пользователем')
            swiper_name = swiper_profile.get('name', 'Пользователь')

            await context.bot.send_message(
                target_id,
                f"🎉 **МЭТЧ!** Вы понравились @{swiper_username} ({swiper_name})!\n"
                f"Вы можете написать @{swiper_username}.",
                parse_mode='Markdown'
            )
        
        else:
            # --- NEW: УВЕДОМЛЕНИЕ О ЛАЙКЕ (НЕ МЭТЧ) ---
            try:
                # Cоздаем клавиатуру для уведомления
                notification_keyboard = InlineKeyboardMarkup([
                    [InlineKeyboardButton("👀 Посмотреть, кто лайкнул", callback_data=SHOW_PENDING_LIKES_CALLBACK)]
                ])
                
                # Отправляем уведомление target_id (тому, кого лайкнули)
                await context.bot.send_message(
                    chat_id=target_id,
                    text="❤️ **Новый лайк!**\n\nКто-то проявил к вам симпатию. Нажмите кнопку, чтобы посмотреть.",
                    reply_markup=notification_keyboard,
                    parse_mode='Markdown'
                )
            except Exception as e:
                # Если бот заблокирован у target_id, просто логгируем ошибку и продолжаем
                logger.warning(f"Не удалось отправить уведомление о лайке пользователю {target_id}: {e}")
            # --- КОНЕЦ НОВОГО БЛОКА ---
        
    # 3. Показываем следующий профиль
    await show_next_profile(update, context, query=query)
    return SWIPING


# --- Логика просмотра и обработки лайков ---

async def show_pending_likes(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Показывает первого пользователя, который лайкнул текущего пользователя, или сообщает об отсутствии лайков."""
    user_id = update.effective_user.id
    
    pending_like_id = get_next_pending_like_id(user_id)
    
    if not pending_like_id:
        text = "У вас пока нет новых лайков. Нажмите '🔎 Лента' или попробуйте позже."
        if update.message:
            await update.message.reply_text(text, parse_mode='Markdown', reply_markup=get_main_keyboard(user_id))
        return SWIPING
    
    profile = get_user_profile(pending_like_id)
    
    # 3. Форматируем сообщение
    city_name = profile.get('city_name', 'Не указан')
    
    # NEW: Определяем смайлик пола
    gender_emoji = EMOJI_MALE if profile['gender'] == MALE else EMOJI_FEMALE

    username_line = f"**@{profile['username']}**" if profile.get('username') else "\n❌ Нет публичного логина\n"
    # Вставляем смайлик пола рядом с 🔥
    header_line = f"❤️ {gender_emoji} **{profile['name']}, {profile['age']}**\n🌏 {city_name} {username_line}"

    profile_text = (
        f"**ВАМ ПОСТАВИЛИ ЛАЙК!**\n\n"
        f"{header_line}\n"
        f"_{profile['bio']}_"
    )
    
    # 4. Клавиатура "Принять" / "Отклонить"
    keyboard = [
        [
            InlineKeyboardButton("🤮", callback_data=f"{LIKE_REJECT_CALLBACK}_{pending_like_id}"),
            InlineKeyboardButton("✅", callback_data=f"{LIKE_ACCEPT_CALLBACK}_{pending_like_id}"),
        ]
    ]
    reply_markup_inline = InlineKeyboardMarkup(keyboard)

    # 5. Отправка профиля
    if update.message:
        await update.message.reply_text("Загружаю анкету, которая вам понравилась...", reply_markup=get_main_keyboard(user_id))

    if profile['photo_id']:
        await context.bot.send_photo(
            chat_id=user_id,
            photo=profile['photo_id'],
            caption=profile_text,
            parse_mode='Markdown',
            reply_markup=reply_markup_inline
        )
    else:
        await context.bot.send_message(
            chat_id=user_id,
            text=f"***[Профиль без фото]***\n\n{profile_text}",
            parse_mode='Markdown',
            reply_markup=reply_markup_inline
        )

    return SWIPING

async def show_pending_likes_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """(NEW) Обрабатывает нажатие кнопки 'Посмотреть кто лайкнул' из уведомления."""
    query = update.callback_query
    await query.answer("Загружаю лайки...")
    
    user_id = query.from_user.id
    
    # Удаляем сообщение с кнопкой "Посмотреть", чтобы оно не висело
    try:
        await query.delete_message()
    except Exception as e:
        logger.info(f"Не удалось удалить сообщение-уведомление о лайке: {e}")

    pending_like_id = get_next_pending_like_id(user_id)
    
    if not pending_like_id:
        text = "🤍 **Лайки**\n\nУ вас пока нет новых лайков. Нажмите '🔎 Лента' или попробуйте позже."
        await context.bot.send_message(user_id, text, parse_mode='Markdown', reply_markup=get_main_keyboard(user_id))
        return SWIPING
    
    profile = get_user_profile(pending_like_id)
    
    # 3. Форматируем сообщение
    city_name = profile.get('city_name', 'Не указан')
    
    # NEW: Определяем смайлик пола
    gender_emoji = EMOJI_MALE if profile['gender'] == MALE else EMOJI_FEMALE

    username_line = f"**@{profile['username']}**" if profile.get('username') else "\n❌ Нет публичного логина\n"
    # Вставляем смайлик пола рядом с 🔥
    header_line = f"❤️ {gender_emoji} **{profile['name']}, {profile['age']}**\n🌏 {city_name}\n"

    profile_text = (
        f"**ВАМ ПОСТАВИЛИ ЛАЙК!**\n\n"
        f"{header_line}\n"
        f"_{profile['bio']}_"
    )
    
    # 4. Клавиатура "Принять" / "Отклонить"
    keyboard = [
        [
            InlineKeyboardButton("🤮", callback_data=f"{LIKE_REJECT_CALLBACK}_{pending_like_id}"),
            InlineKeyboardButton("✅", callback_data=f"{LIKE_ACCEPT_CALLBACK}_{pending_like_id}"),
        ]
    ]
    reply_markup_inline = InlineKeyboardMarkup(keyboard)

    # 5. Отправка профиля
    if profile['photo_id']:
        await context.bot.send_photo(
            chat_id=user_id,
            photo=profile['photo_id'],
            caption=profile_text,
            parse_mode='Markdown',
            reply_markup=reply_markup_inline
        )
    else:
        await context.bot.send_message(
            chat_id=user_id,
            text=f"***[Профиль без фото]***\n\n{profile_text}",
            parse_mode='Markdown',
            reply_markup=reply_markup_inline
        )

    return SWIPING

async def process_like_action(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Обрабатывает нажатие 'Принять' или 'Отклонить' в режиме просмотра лайков."""
    query = update.callback_query
    await query.answer()
    
    target_id = query.from_user.id 
    data = query.data.split('_')
    action = data[1] 
    swiper_id = int(data[2]) 
    
    if action == 'reject':
        set_like_status(swiper_id, target_id, 2) 
        
        try:
            if query.message.photo:
                await query.edit_message_caption(caption="❌ Анкета отклонена. Загружаю следующий лайк...", reply_markup=None)
            else:
                await query.edit_message_text(text="❌ Анкета отклонена. Загружаю следующий лайк...", reply_markup=None)
        except Exception:
            await context.bot.send_message(target_id, "❌ Анкета отклонена. Загружаю следующий лайк...", reply_markup=get_main_keyboard(target_id))
        
        return await show_pending_likes(update, context)
        
    elif action == 'accept':
        set_like_status(swiper_id, target_id, 1) 
        
        save_swipe(target_id, swiper_id, True)
        
        swiper_profile = get_user_profile(swiper_id) 
        target_profile = get_user_profile(target_id) 
        
        swiper_username = swiper_profile.get('username', 'пользователем')
        swiper_name = swiper_profile.get('name', 'Пользователь')
        
        target_username = target_profile.get('username', 'пользователем')
        target_name = target_profile.get('name', 'Пользователь')

        match_text = (
            f"🎉 **МЭТЧ!** Вы понравились друг другу!\n"
            f"Теперь вы можете написать @{swiper_username} ({swiper_name})."
        )
        
        try:
            if query.message.photo:
                await query.edit_message_caption(caption=match_text, reply_markup=None, parse_mode='Markdown')
            else:
                await query.edit_message_text(text=match_text, reply_markup=None, parse_mode='Markdown')
        except Exception:
            await context.bot.send_message(target_id, match_text, parse_mode='Markdown', reply_markup=get_main_keyboard(target_id))
        
        await context.bot.send_message(
            swiper_id,
            f"🎉 **МЭТЧ!** Вы понравились @{target_username} ({target_name})!\n"
            f"Вы можете написать @{target_username}.",
            parse_mode='Markdown'
        )
        
        await context.bot.send_message(target_id, "Загружаю следующий лайк...", reply_markup=get_main_keyboard(target_id))
        return await show_pending_likes(update, context)
        
    return SWIPING


async def handle_text_messages(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Хендлер для обработки текстовых сообщений, не являющихся командами/ответами ConversationHandler."""
    text = update.message.text
    user_id = update.effective_user.id
    
    if text == "👤 Профиль":
        return await show_profile(update, context)
    
    if text == "🔎 Лента":
        return await show_next_profile(update, context)
        
    if text.startswith("❤️ Лайки") or text.startswith("🤍 Лайки"):
        return await show_pending_likes(update, context)
    
    # NEW: Обновляем клавиатуру, если пользователь ввел текст, чтобы обновить счетчик лайков
    await update.message.reply_text("Используйте кнопки '🔎 Лента', '👤 Профиль' или '❤️ Лайки'.", 
                                    reply_markup=get_main_keyboard(user_id)) 
    return SWIPING

# --- Главная функция ---

def main() -> None:
    """Инициализация базы данных и запуск бота. (UPDATED)"""
    
    init_db()

    application = Application.builder().token(TOKEN).build()
    
    application.add_handler(CommandHandler("profile", show_profile))
    
    # 2. ConversationHandler (FSM) для регистрации и редактирования
    conv_handler = ConversationHandler(
        entry_points=[CommandHandler("start", start)],
        states={
            PROFILE_SETUP: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, save_profile_data),
            ],
            # NEW: Добавлен этап AWAIT_GENDER
            AWAIT_GENDER: [
                CallbackQueryHandler(save_gender, pattern=f"^{GENDER_MALE_CALLBACK}$"),
                CallbackQueryHandler(save_gender, pattern=f"^{GENDER_FEMALE_CALLBACK}$"),
            ],
            # NEW: Добавлен этап AWAIT_SEARCH_GENDER
            AWAIT_SEARCH_GENDER: [
                CallbackQueryHandler(save_search_gender, pattern=f"^{SEARCH_GENDER_MALE_CALLBACK}$"),
                CallbackQueryHandler(save_search_gender, pattern=f"^{SEARCH_GENDER_FEMALE_CALLBACK}$"),
                CallbackQueryHandler(save_search_gender, pattern=f"^{SEARCH_GENDER_ALL_CALLBACK}$"),
                CallbackQueryHandler(back_to_profile_callback, pattern=f"^{BACK_TO_PROFILE_CALLBACK}$"), # Для режима редактирования
            ],
            AWAIT_BIO: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, save_bio),
                CallbackQueryHandler(skip_bio_registration, pattern=f"^{SKIP_BIO_CALLBACK}$"), # <-- ДОБАВЬ ЭТУ СТРОКУ
                CallbackQueryHandler(back_to_profile_callback, pattern=f"^{BACK_TO_PROFILE_CALLBACK}$"),
            ],
            AWAIT_LOCATION: [
                MessageHandler(filters.LOCATION, await_location),
                CallbackQueryHandler(back_to_profile_callback, pattern=f"^{BACK_TO_PROFILE_CALLBACK}$"),
            ],
            AWAIT_PHOTO: [
                MessageHandler(filters.PHOTO, save_photo),
                CommandHandler("skip_photo", skip_photo),
                CallbackQueryHandler(back_to_profile_callback, pattern=f"^{BACK_TO_PROFILE_CALLBACK}$"),
            ],
            AWAIT_NEW_NAME: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, save_new_name),
                CallbackQueryHandler(back_to_profile_callback, pattern=f"^{BACK_TO_PROFILE_CALLBACK}$"),
            ],
            AWAIT_NEW_AGE: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, save_new_age),
                CallbackQueryHandler(back_to_profile_callback, pattern=f"^{BACK_TO_PROFILE_CALLBACK}$"),
            ],
            SWIPING: [
                # ... [остальные хендлеры SWIPING] ...
                CallbackQueryHandler(delete_profile_prompt, pattern=f"^{DELETE_PROFILE_CALLBACK}$"),
                CallbackQueryHandler(confirm_delete_profile, pattern=f"^{CONFIRM_DELETE_CALLBACK}$"),
                CallbackQueryHandler(back_to_profile_callback, pattern=f"^{BACK_TO_PROFILE_CALLBACK}$"),
                
                CallbackQueryHandler(change_name_callback, pattern=f"^{CHANGE_NAME_CALLBACK}$"),
                CallbackQueryHandler(change_age_callback, pattern=f"^{CHANGE_AGE_CALLBACK}$"),
                CallbackQueryHandler(change_bio_callback, pattern=f"^{CHANGE_BIO_CALLBACK}$"),
                CallbackQueryHandler(change_photo_callback, pattern=f"^{CHANGE_PHOTO_CALLBACK}$"),
                # ...
                CallbackQueryHandler(change_location_callback, pattern=f"^{CHANGE_LOCATION_CALLBACK}$"),
                # NEW: Хендлер для смены пола поиска
                CallbackQueryHandler(change_search_gender_callback, pattern=f"^{CHANGE_SEARCH_GENDER_CALLBACK}$"),
                
                CallbackQueryHandler(show_pending_likes_callback, pattern=f"^{SHOW_PENDING_LIKES_CALLBACK}$"), # <-- ДОБАВЬ ЭТУ СТРОКУ
                
                MessageHandler(filters.Regex(f"^{SUPPORT_BUTTON_TEXT}$"), support_command),
                # ...
                
                CallbackQueryHandler(swipe_handler, pattern="^swipe_"),
                
                CallbackQueryHandler(process_like_action, pattern=f"^{LIKE_ACCEPT_CALLBACK}_.*$"),
                CallbackQueryHandler(process_like_action, pattern=f"^{LIKE_REJECT_CALLBACK}_.*$"),
                
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text_messages),
            ],
        },
        fallbacks=[
            CommandHandler("start", start),
            CommandHandler("back", back_to_profile_callback),
        ],
    )

    application.add_handler(conv_handler)
    
    application.add_handler(CommandHandler("back", back_to_profile_callback))
    application.add_handler(CommandHandler("profile", show_profile)) # Добавим /profile на всякий случай

    print("Бот запущен. Нажмите Ctrl+C для остановки.")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
