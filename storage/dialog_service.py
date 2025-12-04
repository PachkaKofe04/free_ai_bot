from __future__ import annotations

from datetime import datetime
from typing import List

from .db import get_db
from .models import User, Message


# ===== USERS =====================================================


async def get_or_create_user(external_id: str) -> User:
    """
    Находит пользователя по external_id (например, Telegram chat_id).
    Если нет — создаёт.
    """
    conn = await get_db()

    # ищем
    cursor = await conn.execute(
        "SELECT id, external_id, created_at FROM users WHERE external_id = ?;",
        (external_id,),
    )
    row = await cursor.fetchone()

    if row:
        user_id, ext_id, created_at = row
        return User(
            id=user_id,
            external_id=ext_id,
            created_at=datetime.fromisoformat(created_at),
        )

    # создаём
    now = datetime.utcnow().isoformat()
    cursor = await conn.execute(
        "INSERT INTO users (external_id, created_at) VALUES (?, ?);",
        (external_id, now),
    )
    await conn.commit()

    user_id = cursor.lastrowid
    return User(
        id=user_id,
        external_id=external_id,
        created_at=datetime.fromisoformat(now),
    )



# ===== MESSAGES ==================================================


async def add_message(user_id: int, role: str, content: str) -> Message:
    """
    Сохраняет сообщение в историю.
    """
    conn = await get_db()
    now = datetime.utcnow().isoformat()

    cursor = await conn.execute(
        "INSERT INTO messages (user_id, role, content, created_at) "
        "VALUES (?, ?, ?, ?);",
        (user_id, role, content, now),
    )
    await conn.commit()

    msg_id = cursor.lastrowid
    return Message(
        id=msg_id,
        user_id=user_id,
        role=role,
        content=content,
        created_at=datetime.fromisoformat(now),
    )


async def get_last_messages(
    user_id: int,
    limit: int = 20,
) -> List[Message]:
    """
    Возвращает последние N сообщений пользователя (от старых к новым),
    чтобы скормить их модели как контекст.
    """
    conn = await get_db()

    cursor = await conn.execute(
        """
        SELECT id, user_id, role, content, created_at
        FROM messages
        WHERE user_id = ?
        ORDER BY id DESC
        LIMIT ?;
        """,
        (user_id, limit),
    )
    rows = await cursor.fetchall()

    # Разворачиваем, чтобы было от старых к новым
    rows = list(reversed(rows))

    messages: List[Message] = []
    for msg_id, u_id, role, content, created_at in rows:
        messages.append(
            Message(
                id=msg_id,
                user_id=u_id,
                role=role,
                content=content,
                created_at=datetime.fromisoformat(created_at),
            )
        )
    return messages



async def delete_history(user_id: int) -> None:
    """
    Удаляет историю сообщений пользователя (используем для /delete).
    """
    conn = await get_db()
    await conn.execute(
        "DELETE FROM messages WHERE user_id = ?;",
        (user_id,),
    )
    await conn.commit()
