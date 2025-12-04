from __future__ import annotations

from aiogram import F
from aiogram.filters import Command, CommandStart
from aiogram.types import Message

from bot import router
from llm import ChatMessage, chat_with_llm
from storage import (
    get_or_create_user,
    add_message,
    get_last_messages,
    delete_history,
)
from utils import get_logger

log = get_logger(__name__)


WELCOME_TEXT = (
    "Привет! Я - простой ИИ-бот, который общается с тобой"
    "Просто пиши как другу. Я постараюсь отвечать по-человечески.\n\n"
    "Команды:\n"
    "/stop — просто сказать, что ты закончил диалог\n"
    "/delete — очистить историю нашей переписки (только у меня в базе)"
)

STOP_TEXT = (
    "Окей, зафиксировал, что ты остановился. "
    "Можешь всегда вернуться и просто написать мне заново."
)

DELETE_TEXT = "Я удалил историю нашего диалога у себя. Начнём с чистого листа."


@router.message(CommandStart())
async def cmd_start(message: Message) -> None:
    external_id = str(message.chat.id)
    user = await get_or_create_user(external_id)
    log.info("Пользователь %s (%s) вызвал /start", user.id, external_id)

    await message.answer(WELCOME_TEXT)


@router.message(Command("stop"))
async def cmd_stop(message: Message) -> None:
    external_id = str(message.chat.id)
    user = await get_or_create_user(external_id)
    log.info("Пользователь %s (%s) вызвал /stop", user.id, external_id)

    await message.answer(STOP_TEXT)


@router.message(Command("delete"))
async def cmd_delete(message: Message) -> None:
    external_id = str(message.chat.id)
    user = await get_or_create_user(external_id)
    log.info("Пользователь %s (%s) вызвал /delete", user.id, external_id)

    await delete_history(user.id)
    await message.answer(DELETE_TEXT)


@router.message(F.text)
async def handle_text(message: Message) -> None:
    """
    Обычное текстовое сообщение — ведём себя как нормальный диалог:
    1) определяем пользователя
    2) достаём последние сообщения
    3) добавляем системный промт (тон общения)
    4) отправляем всё в LLM
    5) сохраняем вопрос и ответ в историю
    """
    text = message.text or ""
    external_id = str(message.chat.id)

    user = await get_or_create_user(external_id)
    log.info("Сообщение от пользователя %s (%s): %s", user.id, external_id, text)

    # сохраняем сообщение пользователя
    await add_message(user.id, role="user", content=text)

    # достаём историю
    history = await get_last_messages(user.id, limit=20)

    # формируем список сообщений для модели
    messages_for_llm: list[ChatMessage] = []

    # системный промт — стиль диалога
    system_prompt = (
        "Ты спокойный, адекватный ИИ-собеседник. "
        "Общайся с пользователем на \"ты\", как с нормальным знакомым, "
        "но без кринжа, без лишней эмоциональности и без навязчивости. "
        "Отвечай по-русски, коротко и по делу: 1–3 предложения. "
        "Не используй сленг типа \"йоу\", \"робот в отпуске\" и т.п. "
        "Не выдумывай лишние детали про себя, не начинай разговор первым, "
        "не сравнивай себя с животными, людьми, героями и т.п. "
        "Не задавай встречные вопросы, если пользователь их не просил. "
        "Шутки допустимы, но редкие, простые и без перебора. "
        "Эмодзи можно использовать не чаще одного и не в каждом ответе."
        "Главная цель — быть понятным, спокойным и полезным собеседником."
    )

    messages_for_llm.append(ChatMessage(role="system", content=system_prompt))

    # из истории добавляем реальные реплики
    for msg in history:
        if msg.role not in ("user", "assistant"):
            continue
        messages_for_llm.append(
            ChatMessage(
                role=msg.role,  # 'user' или 'assistant'
                content=msg.content,
            )
        )

    # и текущее сообщение (на случай, если не успело попасть в history)
    messages_for_llm.append(ChatMessage(role="user", content=text))

    try:
        reply_text = await chat_with_llm(messages_for_llm)
    except Exception:
        # Покажет полный стек: файл, строка, всё.
        log.exception("Ошибка при обращении к LLM")
        await message.answer(
            "Что-то пошло не так на стороне ИИ. Попробуй позже ещё раз."
        )
        return


    # сохраняем ответ ассистента
    await add_message(user.id, role="assistant", content=reply_text)

    await message.answer(reply_text)
