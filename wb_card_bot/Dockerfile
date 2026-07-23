FROM python:3.11-slim

# ВАЖНО: пакета "fonts-montserrat" не существует в стандартных репозиториях
# Debian/Ubuntu (это было ошибочно указано в исходном ТЗ). Вместо него ставим
# fonts-dejavu-core - официальный пакет Debian с шрифтом DejaVu Sans, который
# полностью поддерживает кириллицу и используется как надёжный fallback в
# services/text_overlay.py, если файлов Montserrat-*.ttf нет в ./fonts.
# Чтобы получить фирменную типографику Montserrat - положи файлы
# Montserrat-Bold.ttf, Montserrat-SemiBold.ttf, Montserrat-Regular.ttf,
# Montserrat-Medium.ttf в директорию ./fonts перед сборкой образа (см. README).
RUN apt-get update && apt-get install -y --no-install-recommends \
    libjpeg62-turbo-dev \
    zlib1g-dev \
    libpng-dev \
    curl \
    fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN mkdir -p /app/data/uploads /app/data/results /app/fonts \
    && useradd --create-home appuser \
    && chown -R appuser:appuser /app

USER appuser

ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1
ENV DATABASE_PATH=/app/data/bot.db
ENV MEDIA_PATH=/app/media
ENV FONTS_PATH=/app/fonts
ENV UPLOADS_PATH=/app/data/uploads
ENV RESULTS_PATH=/app/data/results

HEALTHCHECK --interval=60s --timeout=10s --retries=3 \
    CMD curl -f "https://api.telegram.org/bot${BOT_TOKEN}/getMe" || exit 1

CMD ["python", "bot.py"]
