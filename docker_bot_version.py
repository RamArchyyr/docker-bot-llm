import os
import logging
from typing import Dict, List
import asyncio
from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command
from aiogram.types import Message
from openai import AsyncOpenAI

# Попытка загрузить .env файл (для локальной разработки)
try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    # python-dotenv не установлен или не нужен в Docker
    pass

# НАСТРОЙКИ ИЗ ПЕРЕМЕННЫХ ОКРУЖЕНИЯ
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
MODEL_NAME = os.getenv("MODEL_NAME", "google/gemini-2.0-flash-exp:free")

# Проверка обязательных переменных
if not TELEGRAM_TOKEN:
    raise ValueError(
        "TELEGRAM_TOKEN не установлен!\n"
        "Установите переменную окружения:\n"
        "export TELEGRAM_TOKEN='your_token'"
    )

if not OPENROUTER_API_KEY:
    raise ValueError(
        "OPENROUTER_API_KEY не установлен!\n"
        "Установите переменную окружения:\n"
        "export OPENROUTER_API_KEY='your_key'"
    )

# НАСТРОЙКА ЛОГИРОВАНИЯ
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

# Инициализация бота и диспетчера
bot = Bot(token=TELEGRAM_TOKEN)
dp = Dispatcher()

# Инициализация OpenAI клиента для OpenRouter
# OpenRouter предоставляет OpenAI-совместимый API
client = AsyncOpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=OPENROUTER_API_KEY,
    # Дополнительные заголовки для OpenRouter
    default_headers={
        "HTTP-Referer": "https://github.com/RamArchyyr/C-Users-RamArchyyr-Desktop-VvNT-Ranetsky_BIK2403_2BOT.git",
        "X-Title": "Telegram LLM Bot",  # Имя вашего приложения
    },
)

# Хранилище контекста диалогов
user_contexts: Dict[int, List[Dict]] = {}

# Максимальная длина истории сообщений
MAX_HISTORY_LENGTH = 10


def sanitize_html(text: str) -> str:
    """
    Очищает HTML от неподдерживаемых Telegram тегов
    Telegram поддерживает только: b, i, u, s, code, pre, a
    """
    import re

    # Удаляем неподдерживаемые теги (но сохраняем их содержимое)
    unsupported_tags = [
        "ul",
        "ol",
        "li",
        "p",
        "div",
        "span",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "br",
        "hr",
        "strong",
        "em",
    ]

    for tag in unsupported_tags:
        # Удаляем открывающие и закрывающие теги, но оставляем содержимое
        text = re.sub(f"<{tag}[^>]*>", "", text, flags=re.IGNORECASE)
        text = re.sub(f"</{tag}>", "", text, flags=re.IGNORECASE)

    # Заменяем <br>, <br/>, <br /> на перенос строки
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)

    # Заменяем <strong> на <b>
    text = re.sub(r"<strong>", "<b>", text, flags=re.IGNORECASE)
    text = re.sub(r"</strong>", "</b>", text, flags=re.IGNORECASE)

    # Заменяем <em> на <i>
    text = re.sub(r"<em>", "<i>", text, flags=re.IGNORECASE)
    text = re.sub(r"</em>", "</i>", text, flags=re.IGNORECASE)

    # Удаляем HTML-комментарии
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)

    # Удаляем лишние пробелы и переносы
    text = re.sub(r"\n{3,}", "\n\n", text)

    return text.strip()


def markdown_to_html(text: str) -> str:
    """
    Конвертирует Markdown разметку в HTML для Telegram
    """
    import re

    # Замена **text** и __text__ на <b>text</b>
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"__(.+?)__", r"<b>\1</b>", text)

    # Замена *text* и _text_ на <i>text</i>
    text = re.sub(r"\*([^\*]+?)\*", r"<i>\1</i>", text)
    text = re.sub(r"_([^_]+?)_", r"<i>\1</i>", text)

    # Замена `code` на <code>code</code>
    text = re.sub(r"`([^`]+?)`", r"<code>\1</code>", text)

    # Замена ```code block``` на <pre>code block</pre>
    text = re.sub(r"```(.+?)```", r"<pre>\1</pre>", text, flags=re.DOTALL)

    # Замена [text](url) на <a href="url">text</a>
    text = re.sub(r"\[(.+?)\]\((.+?)\)", r'<a href="\2">\1</a>', text)

    # Очищаем от неподдерживаемых тегов
    text = sanitize_html(text)

    return text


async def get_llm_response(user_id: int, message: str) -> str:
    """
    Отправляет запрос к LLM и получает ответ с учётом контекста диалога
    """
    try:
        # Получаем или создаём контекст для пользователя
        if user_id not in user_contexts:
            user_contexts[user_id] = []

        # Добавляем системный промпт для первого сообщения
        if len(user_contexts[user_id]) == 0:
            user_contexts[user_id].append(
                {
                    "role": "system",
                    "content": (
                        "Ты полезный AI-ассистент в Telegram. "
                        "ВАЖНО: Используй ТОЛЬКО эти HTML-теги: "
                        "<b>жирный</b>, <i>курсив</i>, <u>подчёркнутый</u>, <s>зачёркнутый</s>, "
                        "<code>код</code>, <pre>блок кода</pre>, <a href='url'>ссылка</a>. "
                        "НЕ используй: ul, ol, li, p, div, span, h1-h6, br, strong, em. "
                        "Для переносов строк используй обычный \\n. "
                        "Для списков используй эмодзи (•, ▪, ✓) вместо тегов. "
                        "Структурируй ответы с помощью переносов строк и эмодзи."
                    ),
                }
            )

        # Добавляем новое сообщение пользователя в контекст
        user_contexts[user_id].append({"role": "user", "content": message})

        # Ограничиваем длину истории (сохраняем системный промпт)
        if len(user_contexts[user_id]) > MAX_HISTORY_LENGTH * 2 + 1:
            user_contexts[user_id] = [user_contexts[user_id][0]] + user_contexts[
                user_id
            ][-(MAX_HISTORY_LENGTH * 2) :]

        logger.info(f"Отправка запроса к LLM для пользователя {user_id}")
        logger.debug(
            f"Модель: {MODEL_NAME}, Сообщений в контексте: {len(user_contexts[user_id])}"
        )

        # Отправляем запрос к LLM
        response = await client.chat.completions.create(
            model=MODEL_NAME,
            messages=user_contexts[user_id],
            max_tokens=1500,
            temperature=0.7,
        )

        # Извлекаем ответ
        assistant_message = response.choices[0].message.content

        # Конвертируем Markdown в HTML (если LLM вернул Markdown)
        assistant_message = markdown_to_html(assistant_message)

        # Добавляем ответ ассистента в контекст
        user_contexts[user_id].append(
            {"role": "assistant", "content": assistant_message}
        )

        logger.info(f"Получен ответ от LLM для пользователя {user_id}")
        return assistant_message

    except Exception as e:
        logger.error(f"Ошибка при обращении к LLM: {type(e).__name__}: {e}")

        # Подробная информация об ошибке
        error_details = str(e)
        if "401" in error_details or "Unauthorized" in error_details:
            return (
                "<b>Ошибка авторизации</b>\n\n"
                "Проверьте правильность OPENROUTER_API_KEY.\n"
                "Получить ключ: https://openrouter.ai/settings/keys"
            )
        elif "404" in error_details or "Not Found" in error_details:
            return (
                "<b>Модель не найдена</b>\n\n"
                f"Модель <code>{MODEL_NAME}</code> недоступна.\n"
                "Список моделей: https://openrouter.ai/models"
            )
        elif "429" in error_details or "rate limit" in error_details.lower():
            return (
                "<b>Превышен лимит запросов</b>\n\n"
                "Попробуйте через несколько секунд."
            )
        elif "Connection" in error_details or "timeout" in error_details.lower():
            return (
                "<b>Ошибка подключения</b>\n\n"
                "Проверьте интернет-соединение контейнера."
            )
        else:
            return (
                f"<b>Ошибка API:</b>\n"
                f"<code>{error_details[:200]}</code>\n\n"
                "Попробуйте /clear и повторите запрос."
            )


@dp.message(Command("start"))
async def cmd_start(message: Message):
    """Обработчик команды /start"""
    user_name = message.from_user.first_name or "пользователь"
    welcome_text = (
        f"Привет, {user_name}!\n\n"
        "Я интеллектуальный бот на основе LLM. "
        "Могу поддержать беседу на любую тему и помочь с вопросами.\n\n"
        "Просто напиши мне сообщение, и я отвечу!\n\n"
        "Доступные команды:\n"
        "/start - Начать работу\n"
        "/help - Показать справку\n"
        "/clear - Очистить контекст диалога\n"
        "/info - Информация о боте"
    )
    await message.answer(welcome_text)
    logger.info(f"Пользователь {message.from_user.id} ({user_name}) запустил бота")


@dp.message(Command("help"))
async def cmd_help(message: Message):
    """Обработчик команды /help"""
    help_text = (
        "<b>Справка по использованию бота</b>\n\n"
        "Этот бот использует искусственный интеллект для общения. "
        "Он запоминает контекст вашего диалога для более релевантных ответов.\n\n"
        "<b>Возможности:</b>\n"
        "• Ответы на вопросы\n"
        "• Помощь с задачами\n"
        "• Генерация идей\n"
        "• Объяснение сложных концепций\n"
        "• Поддержка беседы на любые темы\n\n"
        "<b>Команды:</b>\n"
        "/start - Начать работу с ботом\n"
        "/help - Показать эту справку\n"
        "/clear - Очистить историю диалога\n"
        "/info - Информация о боте и модели\n\n"
        "<b>Совет:</b> Бот помнит до 10 последних сообщений, "
        "поэтому вы можете вести естественный диалог!"
    )
    await message.answer(help_text, parse_mode="HTML")
    logger.info(f"Пользователь {message.from_user.id} запросил справку")


@dp.message(Command("clear"))
async def cmd_clear(message: Message):
    """Обработчик команды /clear - очистка контекста диалога"""
    user_id = message.from_user.id

    if user_id in user_contexts and len(user_contexts[user_id]) > 0:
        message_count = (
            len(user_contexts[user_id]) - 1
        ) // 2  # Вычитаем системный промпт
        user_contexts[user_id] = []
        await message.answer(
            f"История диалога очищена!\n"
            f"Удалено сообщений: {message_count}\n\n"
            "Начнём с чистого листа!"
        )
        logger.info(f"Контекст диалога очищен для пользователя {user_id}")
    else:
        await message.answer("История диалога уже пуста.")


@dp.message(Command("info"))
async def cmd_info(message: Message):
    """Обработчик команды /info - информация о боте"""
    user_id = message.from_user.id
    messages_in_context = max(0, (len(user_contexts.get(user_id, [])) - 1) // 2)

    info_text = (
        "<b>Информация о боте</b>\n\n"
        f"<b>Используемая модель:</b>\n{MODEL_NAME}\n\n"
        f"<b>Текущий контекст:</b>\n"
        f"Сообщений в памяти: {messages_in_context}\n"
        f"Максимум: {MAX_HISTORY_LENGTH} сообщений\n\n"
        "<b>Особенности:</b>\n"
        "• Поддержка контекста диалога\n"
        "• Асинхронная обработка запросов\n"
        "• HTML форматирование ответов\n"
        "• Работа в Docker контейнере\n\n"
        "<b>Версия:</b> 1.0 (Docker)\n"
        "<b>Библиотеки:</b> aiogram, openai"
    )
    await message.answer(info_text, parse_mode="HTML")
    logger.info(f"Пользователь {user_id} запросил информацию о боте")


@dp.message()
async def handle_message(message: Message):
    """Обработчик всех текстовых сообщений"""
    user_id = message.from_user.id
    user_message = message.text
    user_name = message.from_user.first_name or "Пользователь"

    logger.info(
        f"Получено сообщение от {user_name} ({user_id}): {user_message[:50]}..."
    )

    # Отправляем индикатор "печатает..."
    await bot.send_chat_action(message.chat.id, "typing")

    try:
        # Получаем ответ от LLM
        response = await get_llm_response(user_id, user_message)

        # Пытаемся отправить ответ с HTML форматированием
        try:
            await message.answer(response, parse_mode="HTML")
            logger.info(f"Ответ отправлен пользователю {user_name} ({user_id})")
        except Exception as parse_error:
            # Если ошибка парсинга HTML, отправляем без форматирования
            if "can't parse entities" in str(parse_error):
                logger.warning(f"Ошибка парсинга HTML, отправка без форматирования")
                # Удаляем все HTML-теги
                import re

                clean_response = re.sub(r"<[^>]+>", "", response)
                await message.answer(clean_response)
            else:
                raise

    except Exception as e:
        logger.error(f"Ошибка при обработке сообщения: {e}")
        error_text = (
            "Извините, произошла ошибка при обработке вашего сообщения.\n\n"
            "Попробуйте:\n"
            "• Отправить сообщение ещё раз\n"
            "• Использовать /clear для сброса контекста\n"
        )
        await message.answer(error_text)


async def main():
    """Главная функция запуска бота"""
    print("=" * 60)
    print("ЗАПУСК TELEGRAM-БОТА С LLM (DOCKER VERSION)")
    print("=" * 60)
    print(f"Модель: {MODEL_NAME}")
    print(f"Максимум сообщений в контексте: {MAX_HISTORY_LENGTH}")
    print("=" * 60)

    logger.info("Запуск бота...")

    try:
        # Удаляем вебхуки (если были установлены)
        await bot.delete_webhook(drop_pending_updates=True)
        logger.info("Вебхуки удалены")

        # Получаем информацию о боте
        bot_info = await bot.get_me()
        print(f"Бот запущен: @{bot_info.username}")
        print(f"Имя бота: {bot_info.first_name}")
        print("=" * 60)
        print("Ожидание сообщений...\n")

        # Запускаем polling
        await dp.start_polling(bot)

    except Exception as e:
        logger.error(f" Критическая ошибка: {e}")
        print(f"\n ОШИБКА: {e}")
        print("\n Проверьте переменные окружения:")
        print("   - TELEGRAM_TOKEN")
        print("   - OPENROUTER_API_KEY")

    finally:
        await bot.session.close()
        print("\n Бот остановлен")


if __name__ == "__main__":
    asyncio.run(main())
