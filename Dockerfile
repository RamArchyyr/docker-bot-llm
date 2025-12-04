# Используем официальный образ Python 3.13 (slim - облегчённая версия)
FROM python:3.13-slim

# Устанавливаем метаданные образа
LABEL description="Telegram Bot with LLM integration"
LABEL version="1.0"

# Все последующие команды будут выполняться в этой директории
WORKDIR /app

# Копируем файл зависимостей
COPY requirements.txt .

# Устанавливаем зависимости Python
# --no-cache-dir - не сохранять кэш pip (уменьшает размер образа)
# --upgrade pip - обновляем pip до последней версии
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Копируем основной файл бота
COPY bot_conteinered.py .

# Не рекомендуется запускать приложения от root
# Создаём пользователя botuser с UID 1000
RUN useradd -m -u 1000 botuser && \
    chown -R botuser:botuser /app

# Переключаемся на созданного пользователя
USER botuser

# Настраиваем переменные окружения
# Отключаем создание .pyc файлов (немного ускоряет запуск)
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

# Эта команда выполнится при запуске контейнера
CMD ["python", "bot_conteinered.py"]
