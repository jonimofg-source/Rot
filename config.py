import os

# Токен бота из переменной окружения (или замените строку напрямую для теста)
BOT_TOKEN: str = os.getenv("BOT_TOKEN", "YOUR_BOT_TOKEN_HERE")

# Путь к файлу SQLite-базы данных
DB_PATH: str = os.getenv("DB_PATH", "mining_bot.db")
