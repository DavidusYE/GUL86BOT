import logging
import json
import os
import asyncio
import re
from datetime import datetime
from io import BytesIO
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder
import aiohttp
import pandas as pd

# Для генерации картинок с формулами
import matplotlib

matplotlib.use('Agg')  # Для работы без GUI
import matplotlib.pyplot as plt
from matplotlib import font_manager
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import requests
import urllib.parse

# Настройка
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Твои ключи
BOT_TOKEN = "8377670447:AAEIl_ewD2Jhr8F4Ju-L86s4c4oEqCZU660"
YANDEX_API_KEY = "AQVN3GHkweqdpy90Z27ajVDGqc4JMKLV_UOexjhY"
YANDEX_FOLDER_ID = "b1gtqthfdmp51addj0bg"

# Админы (добавь сюда свои ID)
ADMINS = [5580423149, 1163016807]  # Замени на свой ID телеграм

# Файлы
USER_DATA_FILE = 'user_data.json'
NOTIFICATIONS_FILE = 'notifications.json'
SHEETS_CONFIG_FILE = 'sheets_config.json'

# Инициализация бота
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# Для пользователей
user_classes = {}
neural_mode = {}
user_states = {}
user_notifications = {}
schedule_cache = {}
last_update_time = None
sheets_config = {}


# ========== ФУНКЦИИ ДЛЯ СОЗДАНИЯ ФОРМУЛ ==========

def setup_matplotlib_for_formulas():
    """Настраивает matplotlib для работы с формулами"""
    try:
        # ВАЖНО: отключаем LaTeX полностью
        plt.rcParams['text.usetex'] = False

        # Настраиваем mathtext (встроенный рендерер формул)
        plt.rcParams.update({
            'mathtext.fontset': 'cm',  # Computer Modern шрифт
            'mathtext.rm': 'serif',
            'mathtext.it': 'serif:italic',
            'mathtext.bf': 'serif:bold',
            'font.family': 'serif',
            'font.serif': ['Times New Roman', 'DejaVu Serif', 'Computer Modern'],
            'axes.unicode_minus': True,
        })

        print("✅ Matplotlib настроен для формул (используется mathtext)")
        return True
    except Exception as e:
        print(f"⚠️ Не удалось настроить matplotlib: {e}")
        return False


def create_formula_image(formula: str) -> BytesIO:
    """Создает изображение с математической формулой"""
    try:
        # Очищаем формулу
        formula = formula.strip()

        # Убираем окружающие $
        if formula.startswith('$') and formula.endswith('$'):
            formula = formula[1:-1]
        elif formula.startswith('$$') and formula.endswith('$$'):
            formula = formula[2:-2]

        # Проверяем, что формула не пустая
        if not formula:
            return create_error_image("Пустая формула")

        print(f"📐 Создаю изображение для формулы: {formula}")

        # Настройки для mathtext
        plt.rcParams.update({
            'text.usetex': False,  # НЕ используем LaTeX
            'mathtext.fontset': 'cm',
            'font.family': 'serif',
            'axes.unicode_minus': True,
        })

        # Определяем размер изображения
        formula_length = len(formula)
        if formula_length < 15:
            figsize = (6, 2)
            fontsize = 28
        elif formula_length < 30:
            figsize = (8, 2.5)
            fontsize = 24
        elif formula_length < 50:
            figsize = (10, 3)
            fontsize = 20
        else:
            figsize = (12, 3.5)
            fontsize = 18

        # Создаем фигуру
        fig, ax = plt.subplots(figsize=figsize, facecolor='white')
        ax.axis('off')

        # Рисуем формулу (mathtext автоматически обрабатывает $...$)
        ax.text(0.5, 0.5, f"${formula}$",
                fontsize=fontsize,
                ha='center',
                va='center',
                transform=ax.transAxes)

        # Сохраняем в буфер
        buf = BytesIO()
        plt.savefig(buf,
                    format='png',
                    bbox_inches='tight',
                    pad_inches=0.3,
                    facecolor='white',
                    edgecolor='none',
                    dpi=150)
        plt.close(fig)

        # Проверяем результат
        buf.seek(0)
        buffer_size = buf.getbuffer().nbytes

        if buffer_size < 100:
            print(f"⚠️ Изображение слишком маленькое: {buffer_size} байт")
            # Пробуем альтернативный метод
            return create_formula_fallback(formula)

        print(f"✅ Изображение создано успешно: {buffer_size} байт")
        return buf

    except Exception as e:
        print(f"❌ Ошибка создания изображения формулой: {e}")
        return create_formula_fallback(formula)


def create_formula_fallback(formula: str) -> BytesIO:
    """Запасной метод создания изображения формулы"""
    try:
        # Упрощаем формулу для mathtext
        formula = formula.replace('\\', '')

        # Простой способ с matplotlib
        plt.rcParams['text.usetex'] = False

        fig, ax = plt.subplots(figsize=(10, 3), facecolor='white')
        ax.axis('off')

        # Пробуем без сложного форматирования
        ax.text(0.5, 0.5, formula,
                fontsize=24,
                ha='center',
                va='center',
                fontfamily='monospace')

        buf = BytesIO()
        plt.savefig(buf, format='png', bbox_inches='tight', facecolor='white', dpi=100)
        plt.close(fig)

        buf.seek(0)
        if buf.getbuffer().nbytes > 100:
            return buf
        else:
            raise Exception("Пустое изображение")

    except:
        # Используем PIL как последний вариант
        try:
            img = Image.new('RGB', (600, 100), color='white')
            d = ImageDraw.Draw(img)

            # Пробуем найти шрифт
            font_paths = [
                'arial.ttf',
                'C:/Windows/Fonts/arial.ttf',
                '/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf',
            ]

            font = None
            for path in font_paths:
                try:
                    font = ImageFont.truetype(path, 24)
                    break
                except:
                    continue

            if font is None:
                font = ImageFont.load_default()

            # Рисуем текст
            text = f"Formula: {formula[:50]}"
            d.text((300, 50), text, fill='black', font=font, anchor='mm')

            buf = BytesIO()
            img.save(buf, format='PNG')
            buf.seek(0)
            return buf

        except Exception as e:
            print(f"❌ Все методы не сработали: {e}")
            return create_error_image(f"Формула: {formula[:30]}")


def create_error_image(message: str) -> BytesIO:
    """Создает изображение с сообщением об ошибке"""
    try:
        fig, ax = plt.subplots(figsize=(8, 2), facecolor='white')
        ax.axis('off')

        ax.text(0.5, 0.6, "📐 Математическая формула",
                fontsize=20, ha='center', va='center', color='blue')
        ax.text(0.5, 0.3, message,
                fontsize=14, ha='center', va='center', color='red')

        buf = BytesIO()
        plt.savefig(buf, format='png', bbox_inches='tight', facecolor='white', dpi=100)
        plt.close(fig)
        buf.seek(0)
        return buf
    except:
        return BytesIO()


def extract_latex_formulas(text: str):
    """Извлекает LaTeX формулы из текста"""
    formulas_double = re.findall(r'\$\$(.*?)\$\$', text, re.DOTALL)
    formulas_single = re.findall(r'\$(.*?)\$', text)

    all_formulas = formulas_double + formulas_single

    cleaned_formulas = []
    for formula in all_formulas:
        formula_clean = formula.strip()
        if formula_clean and len(formula_clean) > 1:
            cleaned_formulas.append(formula_clean)

    return list(set(cleaned_formulas))


def clean_text_from_formulas(text: str) -> str:
    """Убирает формулы из текста, оставляя только текст"""
    text = re.sub(r'\$\$(.*?)\$\$', '[формула]', text, flags=re.DOTALL)
    text = re.sub(r'\$(.*?)\$', '[формула]', text)
    return text


# ========== ОСНОВНЫЕ ФУНКЦИИ БОТА ==========

# Загрузка конфигурации листов
def load_sheets_config():
    """Загружает конфигурацию листов Google Sheets"""
    global sheets_config
    try:
        if not os.path.exists(SHEETS_CONFIG_FILE):
            # Создаем пример конфигурации
            example_config = {
                "sheets": {
                    "5А": "https://docs.google.com/spreadsheets/d/1dJr7mgFtbND2IV75SCxJsbB4KnIuGKRm0zfF6hLWX_E/edit?gid=1210692045#gid=1210692045"
                }
            }
            with open(SHEETS_CONFIG_FILE, 'w', encoding='utf-8') as f:
                json.dump(example_config, f, ensure_ascii=False, indent=2)
            print(f"📝 Создан пример конфигурационного файла: {SHEETS_CONFIG_FILE}")
            sheets_config = example_config
            return example_config

        with open(SHEETS_CONFIG_FILE, 'r', encoding='utf-8') as f:
            config = json.load(f)
            sheets_config = config
            print(f"✅ Конфигурация листов загружена: {len(config.get('sheets', {}))} классов")
            return config

    except Exception as e:
        print(f"❌ Ошибка загрузки конфигурации листов: {e}")
        return {"sheets": {}}


# Преобразование ссылки в URL для экспорта CSV
def convert_to_csv_url(url):
    """Преобразует ссылку на Google Sheets в URL для экспорта CSV"""
    try:
        # Извлекаем ID документа и gid
        match = re.search(r'/d/([a-zA-Z0-9_-]+)', url)
        if not match:
            return None

        doc_id = match.group(1)

        # Ищем gid
        gid_match = re.search(r'[?&]gid=(\d+)', url)
        gid = gid_match.group(1) if gid_match else '0'

        # Создаем URL для экспорта CSV
        csv_url = f"https://docs.google.com/spreadsheets/d/{doc_id}/export?format=csv&gid={gid}"
        return csv_url

    except Exception as e:
        print(f"❌ Ошибка преобразования ссылки: {e}")
        return None


# Проверка админа
def is_admin(user_id):
    return user_id in ADMINS


# Загрузка данных пользователей
def load_user_data():
    try:
        if not os.path.exists(USER_DATA_FILE):
            return {}

        with open(USER_DATA_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except:
        return {}


def save_user_data(data):
    with open(USER_DATA_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# Загрузка уведомлений
def load_notifications():
    try:
        if not os.path.exists(NOTIFICATIONS_FILE):
            return {}

        with open(NOTIFICATIONS_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except:
        return {}


def save_notifications(data):
    with open(NOTIFICATIONS_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# 📊 ФУНКЦИЯ ЗАГРУЗКИ ИЗ GOOGLE SHEETS
def load_schedule_from_google(force_refresh=False):
    """Загружает расписание из Google Sheets с нескольких листов"""
    global schedule_cache, last_update_time

    if not force_refresh and schedule_cache and last_update_time:
        time_diff = (datetime.now() - last_update_time).total_seconds()
        if time_diff < 300:
            return schedule_cache

    try:
        print("🔄 Загружаю расписание из Google Sheets...")

        # Загружаем конфигурацию листов
        config = load_sheets_config()
        sheets = config.get('sheets', {})

        if not sheets:
            print("❌ Нет конфигурации листов в sheets_config.json")
            return schedule_cache if schedule_cache else {}

        schedule = {}
        total_processed_lessons = 0

        # Загружаем расписание для каждого класса
        for class_name, sheet_url in sheets.items():
            try:
                print(f"📥 Загружаю расписание для класса {class_name}...")

                # Преобразуем ссылку в URL для CSV
                csv_url = convert_to_csv_url(sheet_url)
                if not csv_url:
                    print(f"❌ Не удалось преобразовать ссылку для класса {class_name}")
                    continue

                # Загружаем CSV
                df = pd.read_csv(csv_url)
                print(f"   ✅ Данные загружены: {len(df)} строк, {len(df.columns)} столбцов")

                # Определяем столбцы
                columns = {}
                for i, col in enumerate(df.columns):
                    col_str = str(col).strip().lower()

                    if any(word in col_str for word in ['день', 'дн']):
                        columns['day'] = i
                    elif any(word in col_str for word in ['урок', 'номер', '№', 'no']):
                        columns['lesson'] = i
                    elif any(word in col_str for word in ['предмет', 'занятие', 'дисциплина']):
                        columns['subject'] = i
                    elif any(word in col_str for word in ['учитель', 'преподаватель', 'teacher']):
                        columns['teacher'] = i
                    elif any(word in col_str for word in ['кабинет', 'аудитор', 'комната', 'room', 'класс']):
                        columns['classroom'] = i

                print(f"   📊 Найдены столбцы: {columns}")

                # Если не нашли нужные столбцы, пропускаем
                if 'day' not in columns or 'subject' not in columns:
                    print(f"   ⚠️ Не найдены обязательные столбцы для класса {class_name}")
                    continue

                # Обрабатываем данные
                class_schedule = {}
                processed_lessons = 0

                for index, row in df.iterrows():
                    try:
                        # Получаем день недели
                        day_cell = row.iloc[columns['day']] if 'day' in columns else None
                        if pd.isna(day_cell):
                            continue

                        day = str(day_cell).strip().lower()

                        # Преобразуем сокращения
                        day_mapping = {
                            'пн': 'понедельник',
                            'вт': 'вторник',
                            'ср': 'среда',
                            'чт': 'четверг',
                            'пт': 'пятница',
                            'сб': 'суббота',
                            'вс': 'воскресенье'
                        }

                        if day in day_mapping:
                            day = day_mapping[day]

                        # Проверяем, что это день недели
                        valid_days = ['понедельник', 'вторник', 'среда', 'четверг', 'пятница', 'суббота', 'воскресенье']
                        if day not in valid_days:
                            continue

                        # Получаем номер урока
                        lesson_num = 0
                        is_remote = False
                        if 'lesson' in columns:
                            lesson_cell = row.iloc[columns['lesson']]
                            if pd.notna(lesson_cell):
                                try:
                                    lesson_num = int(float(lesson_cell))
                                except (ValueError, TypeError):
                                    lesson_text = str(lesson_cell).lower()
                                    if any(word in lesson_text for word in ['дистант', 'дист', 'remote', 'онлайн']):
                                        lesson_num = 99
                                        is_remote = True
                                    else:
                                        continue

                        # Получаем предмет
                        subject = "Не указан"
                        if 'subject' in columns:
                            subject_cell = row.iloc[columns['subject']]
                            if pd.notna(subject_cell):
                                subject = str(subject_cell).strip()

                        # Получаем учителя
                        teacher = "—"
                        if 'teacher' in columns:
                            teacher_cell = row.iloc[columns['teacher']]
                            if pd.notna(teacher_cell):
                                teacher = str(teacher_cell).strip()

                        # Получаем кабинет
                        classroom = "—"
                        if 'classroom' in columns:
                            classroom_cell = row.iloc[columns['classroom']]
                            if pd.notna(classroom_cell):
                                classroom = str(classroom_cell).strip()

                        # Добавляем урок в расписание
                        if day not in class_schedule:
                            class_schedule[day] = []

                        lesson_data = {
                            'lesson_number': lesson_num,
                            'subject': subject,
                            'teacher': teacher,
                            'classroom': classroom,
                            'is_remote': is_remote
                        }

                        class_schedule[day].append(lesson_data)
                        processed_lessons += 1

                    except Exception as e:
                        print(f"   ⚠️ Ошибка обработки строки {index}: {e}")
                        continue

                # Сортируем уроки по номеру
                for day in class_schedule:
                    class_schedule[day].sort(key=lambda x: (
                        0 if x['is_remote'] else 1,
                        x['lesson_number'] if not x['is_remote'] else 99
                    ))

                schedule[class_name] = class_schedule
                total_processed_lessons += processed_lessons

                print(f"   ✅ Обработано уроков: {processed_lessons}")

            except Exception as e:
                print(f"❌ Ошибка загрузки для класса {class_name}: {e}")
                continue

        schedule_cache = schedule
        last_update_time = datetime.now()

        print(f"\n✅ Расписание загружено:")
        print(f"   📊 Классов: {len(schedule)}")
        print(f"   📚 Всего уроков: {total_processed_lessons}")

        for class_name, days in schedule.items():
            days_count = len(days)
            lessons_count = sum(len(lessons) for lessons in days.values())
            print(f"   🎒 {class_name}: {days_count} дней, {lessons_count} уроков")

        return schedule

    except Exception as e:
        print(f"❌ Общая ошибка загрузки из Google Sheets: {e}")
        import traceback
        traceback.print_exc()
        return schedule_cache if schedule_cache else {}


def load_schedule(force_refresh=False):
    return load_schedule_from_google(force_refresh)


# 📅 Получить расписание на сегодня
def get_today_schedule():
    schedule = load_schedule()
    today = datetime.now()

    days = ['понедельник', 'вторник', 'среда', 'четверг', 'пятница', 'суббота', 'воскресенье']
    today_day = days[today.weekday()]

    result = {}
    for class_name, days_schedule in schedule.items():
        if today_day in days_schedule:
            result[class_name] = days_schedule[today_day]

    return result, today_day


# 🤖 ФУНКЦИЯ ДЛЯ РАБОТЫ С YANDEXGPT
async def ask_ai_with_formulas(question: str):
    """Спросить у нейросети и обработать формулы"""
    try:
        url = "https://llm.api.cloud.yandex.net/foundationModels/v1/completion"
        headers = {
            "Authorization": f"Bearer {YANDEX_API_KEY}",
            "Content-Type": "application/json"
        }

        prompt = f"""Ты помощник для школьников по математике и другим предметам.
        Если в ответе есть математические формулы, оформляй их в LaTeX:
        - Простые формулы: $формула$
        - Сложные формулы: $$формула$$

        Примеры:
        - Квадратное уравнение: $ax^2 + bx + c = 0$
        - Формула дискриминанта: $D = b^2 - 4ac$
        - Теорема Пифагора: $a^2 + b^2 = c^2$

        Вопрос: {question}"""

        data = {
            "modelUri": f"gpt://{YANDEX_FOLDER_ID}/yandexgpt-lite/latest",
            "completionOptions": {
                "stream": False,
                "temperature": 0.7,
                "maxTokens": 2500
            },
            "messages": [
                {
                    "role": "user",
                    "text": prompt
                }
            ]
        }

        async with aiohttp.ClientSession() as session:
            async with session.post(url, headers=headers, json=data) as response:
                if response.status == 200:
                    result = await response.json()
                    full_answer = result['result']['alternatives'][0]['message']['text']

                    formulas = extract_latex_formulas(full_answer)
                    clean_text = clean_text_from_formulas(full_answer)

                    if formulas:
                        clean_text = clean_text.replace('[формула]', '📐 [смотри формулу ниже]')

                    return {
                        'text': clean_text,
                        'formulas': formulas,
                        'original': full_answer
                    }
                else:
                    return {
                        'text': "Не могу ответить сейчас, попробуйте позже.",
                        'formulas': [],
                        'original': ''
                    }

    except Exception as e:
        logger.error(f"Ошибка запроса к нейросети: {e}")
        return {
            'text': "Произошла ошибка при обращении к нейросети.",
            'formulas': [],
            'original': ''
        }


async def ask_ai_simple(question: str):
    """Спросить у нейросети (обычный режим)"""
    try:
        url = "https://llm.api.cloud.yandex.net/foundationModels/v1/completion"
        headers = {
            "Authorization": f"Bearer {YANDEX_API_KEY}",
            "Content-Type": "application/json"
        }

        data = {
            "modelUri": f"gpt://{YANDEX_FOLDER_ID}/yandexgpt-lite/latest",
            "completionOptions": {
                "stream": False,
                "temperature": 0.6,
                "maxTokens": 2000
            },
            "messages": [
                {
                    "role": "user",
                    "text": question
                }
            ]
        }

        async with aiohttp.ClientSession() as session:
            async with session.post(url, headers=headers, json=data) as response:
                if response.status == 200:
                    result = await response.json()
                    return result['result']['alternatives'][0]['message']['text']
                else:
                    return "Не могу ответить сейчас, попробуйте позже."

    except Exception as e:
        logger.error(f"Ошибка запроса к нейросети: {e}")
        return "Произошла ошибка при обращении к нейросети."


# ========== КЛАВИАТУРЫ ==========

def get_main_menu(user_id=None):
    """Главное меню"""
    keyboard = InlineKeyboardBuilder()
    keyboard.button(text="📅 Расписание на сегодня", callback_data="today_schedule")
    keyboard.button(text="📚 Расписание", callback_data="view_any_schedule")
    keyboard.button(text="🧮 Задать вопрос с формулами", callback_data="ask_ai_math")
    keyboard.button(text="🤖 Обычный вопрос", callback_data="ask_ai")
    keyboard.button(text="⏰ Звонки", callback_data="bells")
    keyboard.button(text="🔔 Настройка уведомлений", callback_data="setup_notifications")
    keyboard.button(text="🔄 Обновить расписание", callback_data="update_schedule")

    if user_id and is_admin(user_id):
        keyboard.button(text="👑 Управление", callback_data="admin_panel")

    keyboard.button(text="ℹ️ Помощь", callback_data="help")
    keyboard.adjust(2)
    return keyboard.as_markup()


def get_classes_keyboard(action="view"):
    """Выбор класса для просмотра расписания"""
    schedule = load_schedule()
    keyboard = InlineKeyboardBuilder()

    # Получаем список классов и сортируем их
    classes = list(schedule.keys())

    # Сортируем классы: сначала цифры, потом буквы
    def class_sort_key(cls):
        # Извлекаем номер и букву класса (например, "8М" -> номер=8, буква="М")
        match = re.match(r'(\d+)([А-Яа-яA-Za-z]*)', cls)
        if match:
            number = int(match.group(1))
            letter = match.group(2) if match.group(2) else ''
            return (number, letter)
        return (0, cls)

    sorted_classes = sorted(classes, key=class_sort_key)

    for class_name in sorted_classes:
        if action == "view":
            callback_data = f"view_class_{class_name}"
        elif action == "select":
            callback_data = f"select_class_{class_name}"
        elif action == "notify":
            callback_data = f"notify_class_{class_name}"
        else:
            callback_data = f"class_{class_name}"

        keyboard.button(text=f"🎒 {class_name}", callback_data=callback_data)

    keyboard.button(text="🔙 Назад", callback_data="main_menu")
    keyboard.adjust(3)
    return keyboard.as_markup()


def get_days_keyboard(class_name, action="view"):
    """Выбор дня недели"""
    schedule = load_schedule()
    keyboard = InlineKeyboardBuilder()

    if class_name in schedule:
        days_order = ['понедельник', 'вторник', 'среда', 'четверг', 'пятница', 'суббота']
        sorted_days = [day for day in days_order if day in schedule[class_name]]

        for day in sorted_days:
            if action == "view":
                callback_data = f"view_day_{class_name}_{day}"
            else:
                callback_data = f"day_{class_name}_{day}"

            # Красивые названия дней
            day_display = {
                'понедельник': 'Понедельник',
                'вторник': 'Вторник',
                'среда': 'Среда',
                'четверг': 'Четверг',
                'пятница': 'Пятница',
                'суббота': 'Суббота'
            }.get(day, day.capitalize())

            keyboard.button(text=day_display, callback_data=callback_data)

    if action == "view":
        keyboard.button(text="🔙 Выбрать другой класс", callback_data="view_any_schedule")
    else:
        keyboard.button(text="🔙 Выбрать другой класс", callback_data="choose_class")

    keyboard.adjust(2)
    return keyboard.as_markup()


def get_notifications_keyboard(user_id):
    """Клавиатура для настройки уведомлений"""
    notifications = load_notifications()
    user_notif = notifications.get(str(user_id), {})

    keyboard = InlineKeyboardBuilder()

    if user_notif.get('enabled', False):
        current_class = user_notif.get('class', 'не выбран')
        keyboard.button(text=f"✅ Уведомления включены ({current_class})", callback_data="notify_toggle")
        keyboard.button(text="🔄 Сменить класс", callback_data="notify_change_class")
    else:
        keyboard.button(text="🔔 Включить уведомления", callback_data="notify_enable")

    keyboard.button(text="📋 Посмотреть мой класс", callback_data="notify_view_class")
    keyboard.button(text="🔙 Главное меню", callback_data="main_menu")
    keyboard.adjust(1)
    return keyboard.as_markup()


def get_admin_keyboard():
    keyboard = InlineKeyboardBuilder()
    keyboard.button(text="📊 Статистика", callback_data="admin_stats")
    keyboard.button(text="📤 Рассылка", callback_data="admin_broadcast")
    keyboard.button(text="👥 Список подписок", callback_data="admin_subscriptions")
    keyboard.button(text="📝 Инфо о расписании", callback_data="admin_schedule_info")
    keyboard.button(text="🔄 Обновить конфигурацию листов", callback_data="admin_update_sheets_config")
    keyboard.button(text="👥 Добавить админа", callback_data="admin_add_admin")
    keyboard.button(text="🔙 Главное меню", callback_data="main_menu")
    keyboard.adjust(2)
    return keyboard.as_markup()


def get_back_to_main():
    keyboard = InlineKeyboardBuilder()
    keyboard.button(text="🔙 Главное меню", callback_data="main_menu")
    return keyboard.as_markup()


def get_ai_keyboard():
    keyboard = InlineKeyboardBuilder()
    keyboard.button(text="❌ Выйти из режима", callback_data="exit_ai")
    keyboard.button(text="🔙 Главное меню", callback_data="main_menu")
    keyboard.adjust(2)
    return keyboard.as_markup()


# ========== ОБРАБОТЧИКИ КОМАНД ==========

@dp.message(Command("start"))
async def start_command(message: Message):
    user_id = message.from_user.id
    user_name = message.from_user.first_name

    user_data = load_user_data()
    if str(user_id) in user_data:
        user_class = user_data[str(user_id)].get('class')
        if user_class:
            user_classes[user_id] = user_class

    welcome_text = f"👋 Привет, {user_name}!\n\n"

    if is_admin(user_id):
        welcome_text += "👑 Ты администратор бота.\n"

    # Проверяем уведомления
    notifications = load_notifications()
    if str(user_id) in notifications and notifications[str(user_id)].get('enabled', False):
        notify_class = notifications[str(user_id)].get('class', 'неизвестный')
        welcome_text += f"🔔 Уведомления включены для {notify_class} класса\n"

    # Загружаем конфигурацию листов
    config = load_sheets_config()
    classes_count = len(config.get('sheets', {}))
    welcome_text += f"\n📊 Настроено классов: {classes_count}\n"

    welcome_text += "\n✨ *Новое:* Теперь формулы отображаются как картинки!\n\nВыбери, что нужно:"

    await message.answer(welcome_text, parse_mode="Markdown", reply_markup=get_main_menu(user_id))


@dp.message(Command("update"))
async def update_command(message: Message):
    """Команда для обновления расписания"""
    await message.answer("🔄 Загружаю свежее расписание...")

    schedule = load_schedule(force_refresh=True)

    if schedule:
        classes_count = len(schedule)
        total_lessons = sum(len(day) for class_schedule in schedule.values() for day in class_schedule.values())

        classes_list = "\n".join([f"🎒 {cls}" for cls in sorted(schedule.keys())])

        await message.answer(
            f"✅ Расписание обновлено!\n\n"
            f"📊 Классов: {classes_count}\n"
            f"📚 Уроков всего: {total_lessons}\n\n"
            f"Доступные классы:\n{classes_list}",
            reply_markup=get_main_menu(message.from_user.id)
        )
    else:
        await message.answer(
            "❌ Не удалось загрузить расписание.\n"
            "Проверь конфигурацию листов в sheets_config.json",
            reply_markup=get_main_menu(message.from_user.id)
        )


# ========== ОБРАБОТЧИКИ КНОПОК ==========

@dp.callback_query(F.data == "main_menu")
async def main_menu_callback(callback: types.CallbackQuery):
    """Обработчик кнопки 'Главное меню'"""
    user_id = callback.from_user.id

    # Очищаем состояние пользователя, если было
    if user_id in neural_mode:
        del neural_mode[user_id]

    if user_id in user_states:
        del user_states[user_id]

    welcome_text = "🏠 *Главное меню*\n\nВыберите нужный раздел:"

    try:
        await callback.message.edit_text(
            welcome_text,
            parse_mode="Markdown",
            reply_markup=get_main_menu(user_id)
        )
    except Exception as e:
        # Если не удалось отредактировать сообщение (например, устаревшее),
        # отправляем новое сообщение
        await callback.message.answer(
            welcome_text,
            parse_mode="Markdown",
            reply_markup=get_main_menu(user_id)
        )
        try:
            await callback.message.delete()
        except:
            pass

    await callback.answer()


@dp.callback_query(F.data == "today_schedule")
async def today_schedule_callback(callback: types.CallbackQuery):
    """Расписание на сегодня"""
    schedule, today_day = get_today_schedule()

    # Красивое название сегодняшнего дня
    day_display = {
        'понедельник': 'Понедельник',
        'вторник': 'Вторник',
        'среда': 'Среда',
        'четверг': 'Четверг',
        'пятница': 'Пятница',
        'суббота': 'Суббота',
        'воскресенье': 'Воскресенье'
    }.get(today_day, today_day.capitalize())

    if not schedule:
        await callback.message.edit_text(
            f"📭 На сегодня ({day_display}) уроков нет.",
            reply_markup=get_back_to_main()
        )
        await callback.answer()
        return

    text = f"📅 *Расписание на сегодня ({day_display}):*\n\n"

    for class_name, lessons in schedule.items():
        text += f"🎒 *{class_name}:*\n"
        if not lessons:
            text += "   📭 Уроков нет\n\n"
        else:
            for lesson in lessons:
                lesson_num = lesson['lesson_number']
                subject = lesson['subject']
                teacher = lesson.get('teacher', '—')
                room = lesson.get('classroom', '—')

                remote_emoji = "📱 " if lesson.get('is_remote', False) else ""

                text += f"{remote_emoji}{lesson_num}. {subject}\n"
                if teacher != "—":
                    text += f"   👨‍🏫 {teacher}\n"
                if room != "—":
                    text += f"   🏫 {room}\n"
                text += "\n"
        text += "\n"

    await callback.message.edit_text(text, parse_mode="Markdown", reply_markup=get_back_to_main())
    await callback.answer()


@dp.callback_query(F.data == "view_any_schedule")
async def view_any_schedule_callback(callback: types.CallbackQuery):
    """Просмотр расписания"""
    schedule = load_schedule()

    if not schedule:
        await callback.message.edit_text(
            "❌ Расписание не загружено. Нажмите '🔄 Обновить расписание'",
            reply_markup=get_back_to_main()
        )
        await callback.answer()
        return

    await callback.message.edit_text(
        "📚 *Расписание*\n\n"
        "Выберите класс, чтобы посмотреть его расписание:",
        parse_mode="Markdown",
        reply_markup=get_classes_keyboard(action="view")
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("view_class_"))
async def view_class_callback(callback: types.CallbackQuery):
    """Выбор класса для просмотра"""
    class_name = callback.data.replace("view_class_", "")
    schedule = load_schedule()

    if class_name not in schedule:
        await callback.message.edit_text(
            f"❌ Класс {class_name} не найден в расписании.",
            reply_markup=get_back_to_main()
        )
        await callback.answer()
        return

    await callback.message.edit_text(
        f"🎒 Класс: *{class_name}*\n\n"
        f"Выберите день недели:",
        parse_mode="Markdown",
        reply_markup=get_days_keyboard(class_name, action="view")
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("view_day_"))
async def view_day_callback(callback: types.CallbackQuery):
    """Просмотр расписания на выбранный день"""
    data_parts = callback.data.replace("view_day_", "").split("_")
    class_name = data_parts[0]
    day = "_".join(data_parts[1:])

    schedule = load_schedule()

    if class_name not in schedule or day not in schedule[class_name]:
        await callback.message.edit_text(
            f"❌ Расписание для класса {class_name} на {day} не найдено.",
            reply_markup=get_back_to_main()
        )
        await callback.answer()
        return

    lessons = schedule[class_name][day]

    # Красивое название дня
    day_display = {
        'понедельник': 'Понедельник',
        'вторник': 'Вторник',
        'среда': 'Среда',
        'четверг': 'Четверг',
        'пятница': 'Пятница',
        'суббота': 'Суббота'
    }.get(day, day.capitalize())

    text = f"📚 *Расписание класса {class_name}*\n"
    text += f"📅 *{day_display}*\n\n"

    if not lessons:
        text += "📭 Уроков нет\n"
    else:
        for lesson in lessons:
            lesson_num = lesson['lesson_number']
            subject = lesson['subject']
            teacher = lesson.get('teacher', '—')
            room = lesson.get('classroom', '—')

            remote_emoji = "📱 " if lesson.get('is_remote', False) else ""

            text += f"{remote_emoji}{lesson_num}. *{subject}*\n"
            if teacher != "—":
                text += f"   👨‍🏫 {teacher}\n"
            if room != "—":
                text += f"   🏫 {room}\n"
            text += "\n"

    keyboard = InlineKeyboardBuilder()
    keyboard.button(text="📅 Выбрать другой день", callback_data=f"view_class_{class_name}")
    keyboard.button(text="🎒 Выбрать другой класс", callback_data="view_any_schedule")
    keyboard.button(text="🔙 Главное меню", callback_data="main_menu")
    keyboard.adjust(1)

    await callback.message.edit_text(text, parse_mode="Markdown", reply_markup=keyboard.as_markup())
    await callback.answer()


@dp.callback_query(F.data == "ask_ai_math")
async def ask_ai_math_callback(callback: types.CallbackQuery):
    """Задать вопрос с формулами"""
    user_id = callback.from_user.id
    neural_mode[user_id] = {'math_mode': True}

    await callback.message.edit_text(
        "🧮 *Режим вопросов с формулами*\n\n"
        "Задайте любой вопрос по математике, физике или другим предметам.\n"
        "Формулы будут отображаться как картинки.\n\n"
        "Примеры вопросов:\n"
        "• Как решить квадратное уравнение?\n"
        "• Что такое теорема Пифагора?\n"
        "• Как вычислить производную?\n\n"
        "*Задайте ваш вопрос:*",
        parse_mode="Markdown",
        reply_markup=get_ai_keyboard()
    )
    await callback.answer()


@dp.callback_query(F.data == "ask_ai")
async def ask_ai_callback(callback: types.CallbackQuery):
    """Обычный вопрос"""
    user_id = callback.from_user.id
    neural_mode[user_id] = {'math_mode': False}

    await callback.message.edit_text(
        "🤖 *Обычный режим вопросов*\n\n"
        "Задайте любой вопрос по школьным предметам или другим темам.\n\n"
        "*Задайте ваш вопрос:*",
        parse_mode="Markdown",
        reply_markup=get_ai_keyboard()
    )
    await callback.answer()


@dp.callback_query(F.data == "bells")
async def bells_callback(callback: types.CallbackQuery):
    """Звонки"""
    bells_schedule = """
⏰ *Расписание звонков:*

1 урок: 8:30 - 9:15
2 урок: 9:25 - 10:10
3 урок: 10:30 - 11:15
4 урок: 11:35 - 12:20
5 урок: 12:40 - 13:25
6 урок: 13:35 - 14:20
7 урок: 14:30 - 15:15

📅 *Продолжительность уроков:* 45 минут
⏳ *Перемены:* 10-20 минут
🍽 *Большая перемена* (после 3 урока): 20 минут
"""

    await callback.message.edit_text(
        bells_schedule,
        parse_mode="Markdown",
        reply_markup=get_back_to_main()
    )
    await callback.answer()


@dp.callback_query(F.data == "setup_notifications")
async def setup_notifications_callback(callback: types.CallbackQuery):
    """Настройка уведомлений"""
    user_id = callback.from_user.id

    notifications = load_notifications()
    user_notif = notifications.get(str(user_id), {})

    if user_notif.get('enabled', False):
        current_class = user_notif.get('class', 'не выбран')
        text = f"🔔 *Настройка уведомлений*\n\nТекущие настройки:\n✅ Уведомления включены\n🎒 Класс: {current_class}\n\nВы будете получать расписание каждый день в 7:00 утра."
    else:
        text = "🔔 *Настройка уведомлений*\n\nВключите уведомления, чтобы получать расписание каждый день в 7:00 утра."

    await callback.message.edit_text(text, parse_mode="Markdown", reply_markup=get_notifications_keyboard(user_id))
    await callback.answer()


@dp.callback_query(F.data == "notify_enable")
async def notify_enable_callback(callback: types.CallbackQuery):
    """Включение уведомлений"""
    await callback.message.edit_text(
        "Выберите класс для уведомлений:\n\n"
        "Вы будете получать расписание этого класса каждый день в 7:00 утра.",
        reply_markup=get_classes_keyboard(action="notify")
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("notify_class_"))
async def notify_class_callback(callback: types.CallbackQuery):
    """Выбор класса для уведомлений"""
    class_name = callback.data.replace("notify_class_", "")
    user_id = callback.from_user.id

    notifications = load_notifications()
    notifications[str(user_id)] = {
        'enabled': True,
        'class': class_name,
        'subscribed_at': datetime.now().isoformat()
    }
    save_notifications(notifications)

    await callback.message.edit_text(
        f"✅ Уведомления включены для класса {class_name}!\n\n"
        f"Вы будете получать расписание каждый день в 7:00 утра.",
        reply_markup=get_notifications_keyboard(user_id)
    )
    await callback.answer()


@dp.callback_query(F.data == "notify_toggle")
async def notify_toggle_callback(callback: types.CallbackQuery):
    """Включение/выключение уведомлений"""
    user_id = callback.from_user.id

    notifications = load_notifications()
    if str(user_id) in notifications:
        notifications[str(user_id)]['enabled'] = not notifications[str(user_id)].get('enabled', False)
        save_notifications(notifications)

        if notifications[str(user_id)]['enabled']:
            text = "✅ Уведомления включены!"
        else:
            text = "🔕 Уведомления отключены!"
    else:
        text = "Сначала выберите класс для уведомлений."

    await callback.message.edit_text(text, reply_markup=get_notifications_keyboard(user_id))
    await callback.answer()


@dp.callback_query(F.data == "notify_change_class")
async def notify_change_class_callback(callback: types.CallbackQuery):
    """Смена класса для уведомлений"""
    await callback.message.edit_text(
        "Выберите новый класс для уведомлений:",
        reply_markup=get_classes_keyboard(action="notify")
    )
    await callback.answer()


@dp.callback_query(F.data == "notify_view_class")
async def notify_view_class_callback(callback: types.CallbackQuery):
    """Просмотр текущего класса для уведомлений"""
    user_id = callback.from_user.id

    notifications = load_notifications()
    user_notif = notifications.get(str(user_id), {})

    if user_notif.get('enabled', False):
        current_class = user_notif.get('class', 'не выбран')
        text = f"🎒 Ваш текущий класс для уведомлений: {current_class}"
    else:
        text = "Уведомления не настроены."

    await callback.message.edit_text(text, reply_markup=get_notifications_keyboard(user_id))
    await callback.answer()


@dp.callback_query(F.data == "update_schedule")
async def update_schedule_callback(callback: types.CallbackQuery):
    """Обновить расписание"""
    await callback.message.edit_text("🔄 Загружаю свежее расписание...")

    schedule = load_schedule(force_refresh=True)

    if schedule:
        classes_count = len(schedule)
        total_lessons = sum(len(day) for class_schedule in schedule.values() for day in class_schedule.values())

        classes_list = "\n".join([f"🎒 {cls}" for cls in sorted(schedule.keys())])

        await callback.message.edit_text(
            f"✅ Расписание обновлено!\n\n"
            f"📊 Классов: {classes_count}\n"
            f"📚 Уроков всего: {total_lessons}\n\n"
            f"Доступные классы:\n{classes_list}",
            reply_markup=get_main_menu(callback.from_user.id)
        )
    else:
        await callback.message.edit_text(
            "❌ Не удалось загрузить расписание.\n"
            "Проверь конфигурацию листов в sheets_config.json",
            reply_markup=get_main_menu(callback.from_user.id)
        )

    await callback.answer()


@dp.callback_query(F.data == "help")
async def help_callback(callback: types.CallbackQuery):
    """Помощь"""
    help_text = """
ℹ️ *Помощь по использованию бота:*

📚 *Основные функции:*
• 📅 *Расписание на сегодня* - показывает расписание всех классов на сегодня
• 📚 *Расписание* - позволяет посмотреть расписание любого класса
• 🧮 *Задать вопрос с формулами* - задать вопрос по математике с отображением формул
• 🤖 *Обычный вопрос* - задать любой вопрос школьной тематики
• ⏰ *Звонки* - расписание звонков
• 🔔 *Настройка уведомлений* - подписаться на ежедневные уведомления
• 🔄 *Обновить расписание* - загрузить свежее расписание

🔔 *Уведомления:*
Можно подписаться на ежедневные уведомления о расписании.
Уведомления приходят каждый день в 7:00 утра.

📊 *Для администраторов:*
Доступна панель управления с дополнительными функциями.

📝 *Дополнительные команды:*
/start - Главное меню
/update - Обновить расписание
/config - Показать конфигурацию (только для админов)
"""

    await callback.message.edit_text(
        help_text,
        parse_mode="Markdown",
        reply_markup=get_back_to_main()
    )
    await callback.answer()


@dp.callback_query(F.data == "exit_ai")
async def exit_ai_callback(callback: types.CallbackQuery):
    """Выйти из режима ИИ"""
    user_id = callback.from_user.id

    if user_id in neural_mode:
        del neural_mode[user_id]

    await callback.message.edit_text(
        "❌ Режим вопросов отключен.",
        reply_markup=get_main_menu(user_id)
    )
    await callback.answer()


# ========== АДМИНСКИЕ КНОПКИ ==========

@dp.callback_query(F.data == "admin_panel")
async def admin_panel_callback(callback: types.CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Только для админов", show_alert=True)
        return

    await callback.message.edit_text(
        "👑 *Панель управления:*\n\n"
        "Выбери действие:",
        parse_mode="Markdown",
        reply_markup=get_admin_keyboard()
    )
    await callback.answer()


@dp.callback_query(F.data == "admin_stats")
async def admin_stats_callback(callback: types.CallbackQuery):
    """Статистика"""
    if not is_admin(callback.from_user.id):
        return

    user_data = load_user_data()
    notifications = load_notifications()
    schedule = load_schedule()

    active_notifications = sum(1 for v in notifications.values() if v.get('enabled', False))

    text = f"📊 *Статистика бота:*\n\n"
    text += f"👥 Пользователей: {len(user_data)}\n"
    text += f"🔔 Активных уведомлений: {active_notifications}\n"
    text += f"🎒 Классов в расписании: {len(schedule)}\n"

    if schedule:
        total_lessons = sum(len(day) for class_schedule in schedule.values() for day in class_schedule.values())
        text += f"📚 Всего уроков: {total_lessons}\n"

    await callback.message.edit_text(text, parse_mode="Markdown", reply_markup=get_admin_keyboard())
    await callback.answer()


# ========== ОБРАБОТЧИК ТЕКСТОВЫХ СООБЩЕНИЙ ==========

@dp.message(F.text)
async def handle_text(message: Message):
    user_id = message.from_user.id

    if user_id in user_states:
        action = user_states[user_id].get('action')

        if action == 'broadcast' and is_admin(user_id):
            user_data = load_user_data()
            sent = 0
            failed = 0

            for uid in user_data.keys():
                try:
                    await bot.send_message(int(uid), f"📢 *Сообщение от администратора:*\n\n{message.text}",
                                           parse_mode="Markdown")
                    sent += 1
                except:
                    failed += 1

            await message.answer(f"✅ Рассылка отправлена:\n✓ {sent} пользователей\n✗ {failed} не получили")
            del user_states[user_id]
            return

        elif action == 'add_admin' and is_admin(user_id):
            try:
                new_admin_id = int(message.text)
                if new_admin_id not in ADMINS:
                    ADMINS.append(new_admin_id)
                    await message.answer(f"✅ Пользователь {new_admin_id} добавлен в админы")
                else:
                    await message.answer("Этот пользователь уже админ")
            except:
                await message.answer("Неверный ID. ID должен быть числом")

            del user_states[user_id]
            return

    if user_id in neural_mode:
        await message.bot.send_chat_action(chat_id=message.chat.id, action="typing")

        if "привет" in message.text.lower():
            await message.answer(f"👋 Привет, {message.from_user.first_name}! Чем могу помочь?",
                                 reply_markup=get_ai_keyboard())
            return

        is_math_mode = neural_mode[user_id].get('math_mode', False)

        if is_math_mode:
            result = await ask_ai_with_formulas(message.text)

            await message.answer(
                f"🧮 *Ответ:*\n\n{result['text']}",
                parse_mode="Markdown",
                reply_markup=get_ai_keyboard()
            )

            if result['formulas']:
                await message.answer(f"📐 *Найдено формул: {len(result['formulas'])}*")

                for i, formula in enumerate(result['formulas'], 1):
                    try:
                        print(f"📤 Пытаюсь создать изображение для формулы {i}: {formula}")

                        image_buffer = create_formula_image(formula)

                        if image_buffer and image_buffer.getbuffer().nbytes > 100:
                            print(f"✅ Изображение создано, размер: {image_buffer.getbuffer().nbytes} байт")

                            # Сбрасываем указатель в начало
                            image_buffer.seek(0)

                            # Создаем объект фото для Telegram
                            photo = types.BufferedInputFile(
                                file=image_buffer.read(),
                                filename=f"formula_{i}.png"
                            )

                            # Отправляем фото
                            await message.answer_photo(
                                photo=photo,
                                caption=f"📐 Формула {i}: ${formula}$"
                            )

                            # Закрываем буфер
                            image_buffer.close()
                        else:
                            print(f"⚠️ Изображение пустое или слишком маленькое")
                            await message.answer(f"📐 Формула {i}: ${formula}$")

                    except Exception as e:
                        print(f"❌ Ошибка отправки формулы {i}: {e}")
                        await message.answer(f"📐 Формула {i}: ${formula}$")

                if len(result['formulas']) > 0:
                    await message.answer(
                        "✨ Формулы автоматически преобразуются в изображения.",
                        reply_markup=get_ai_keyboard()
                    )

        else:
            try:
                answer = await ask_ai_simple(message.text)
                await message.answer(
                    f"🤖 *Ответ:*\n\n{answer}",
                    parse_mode="Markdown",
                    reply_markup=get_ai_keyboard()
                )
            except Exception as e:
                await message.answer(
                    "Произошла ошибка при обращении к нейросети.",
                    reply_markup=get_ai_keyboard()
                )

        return

    await message.answer(
        "Выбери что нужно в меню:",
        reply_markup=get_main_menu(user_id)
    )


# ========== ЗАПУСК БОТА ==========

async def main():
    print("🚀 Школьный бот запускается...")
    print("📋 Загружаю конфигурацию листов...")

    # Настраиваем matplotlib для формул
    setup_matplotlib_for_formulas()

    # Загружаем конфигурацию
    config = load_sheets_config()
    sheets = config.get('sheets', {})
    print(f"✅ Конфигурация загружена: {len(sheets)} классов")

    if sheets:
        print("📊 Настроенные классы:")
        for class_name, url in sheets.items():
            print(f"  🎒 {class_name}")

    print("🎨 Включена поддержка формул как картинок!")
    print("🔔 Добавлена система уведомлений!")

    # Загружаем расписание
    schedule = load_schedule(force_refresh=True)

    if schedule:
        print(f"\n✅ Расписание загружено: {len(schedule)} классов")
        for class_name, days in schedule.items():
            days_count = len(days)
            lessons_count = sum(len(lessons) for lessons in days.values())
            print(f"  🎒 {class_name}: {days_count} дней, {lessons_count} уроков")
    else:
        print("\n❌ Не удалось загрузить расписание")
        print("\nℹ️ Инструкция по настройке:")
        print("1. Добавь ссылки на листы в файл sheets_config.json")
        print("2. Убедись, что доступ к таблицам открыт для всех по ссылке")
        print("3. Проверь названия столбцов в таблице")

    # Загружаем уведомления
    notifications = load_notifications()
    active_notifications = sum(1 for v in notifications.values() if v.get('enabled', False))
    print(f"🔔 Активных уведомлений: {active_notifications}")

    print(f"👑 Админов: {len(ADMINS)}")
    print("🤖 Бот готов к работе!")

    await dp.start_polling(bot)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n👋 Бот остановлен")