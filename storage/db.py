import aiosqlite

from config import get_settings

_DB: aiosqlite.Connection | None = None


async def get_db() -> aiosqlite.Connection:
    """
    Возвращает singleton-подключение к SQLite.
    Включаем foreign_keys и нормальный journaling режим.
    """
    global _DB

    if _DB is None:
        settings = get_settings()
        _DB = await aiosqlite.connect(settings.db_path)
        await _DB.execute("PRAGMA foreign_keys = ON;")
        await _DB.execute("PRAGMA journal_mode = WAL;")
        await _DB.execute("PRAGMA synchronous = NORMAL;")

    return _DB


async def init_db() -> None:
    """
    Создаёт таблицы, если их ещё нет.
    """
    conn = await get_db()

    await conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            external_id TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            role TEXT NOT NULL,          -- 'user' / 'assistant' / 'system'
            content TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
        );
        """
    )
    await conn.commit()
