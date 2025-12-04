from __future__ import annotations

import time
from typing import Dict, Any, List

import httpx

from config import get_settings
from utils import get_logger
from .schema import ChatMessage

log = get_logger(__name__)

# Кэш моделей и цен
_MODELS_CACHE: Dict[str, Dict[str, Any]] = {}
_MODELS_CACHE_TS: float | None = None

# Текущая активная (уже выбранная) бесплатная модель в рамках процесса
_ACTIVE_MODEL_ID: str | None = None

# Модели, которые в этом процессе уже давали ошибки (429, 5xx, кривой ответ)
_BAD_MODELS: set[str] = set()


def _cache_expired(ttl: int) -> bool:
    if _MODELS_CACHE_TS is None:
        return True
    return (time.monotonic() - _MODELS_CACHE_TS) > ttl


async def _fetch_models_metadata() -> None:
    """
    Тянем список моделей с OpenRouter и кладём в кэш.
    """
    global _MODELS_CACHE, _MODELS_CACHE_TS

    settings = get_settings()

    headers = {
        "Authorization": f"Bearer {settings.openrouter_api_key}",
        "Accept": "application/json",
    }

    url = settings.openrouter_api_url.rstrip("/") + "/models"

    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.get(url, headers=headers)

    # Пытаемся разобрать JSON
    try:
        data = resp.json()
    except Exception:
        raise RuntimeError(
            f"OpenRouter /models вернул не JSON (HTTP {resp.status_code}): {resp.text}"
        )

    # Обрабатываем ошибки HTTP
    if resp.status_code >= 400:
        if isinstance(data, dict) and "error" in data:
            raise RuntimeError(
                f"OpenRouter /models HTTP {resp.status_code}: {data['error']}"
            )
        raise RuntimeError(f"OpenRouter /models HTTP {resp.status_code}: {data}")

    # Строка вместо объекта — тоже ошибка
    if isinstance(data, str):
        raise RuntimeError(f"OpenRouter /models error string: {data}")

    if not isinstance(data, dict):
        raise RuntimeError(f"Неожиданный формат /models: {type(data)} {data}")

    models_raw = data.get("data") or data.get("models") or []
    cache: Dict[str, Dict[str, Any]] = {}

    for item in models_raw:
        if not isinstance(item, dict):
            continue

        model_id = item.get("id")
        if not model_id:
            continue

        pricing = item.get("pricing") or {}

        # prompt / input
        pp_raw = pricing.get("prompt") or pricing.get("input") or 0.0
        if isinstance(pp_raw, dict):
            prompt_price = float(pp_raw.get("usd") or 0.0)
        else:
            try:
                prompt_price = float(pp_raw)
            except (TypeError, ValueError):
                prompt_price = 0.0

        # completion / output
        cp_raw = pricing.get("completion") or pricing.get("output") or 0.0
        if isinstance(cp_raw, dict):
            completion_price = float(cp_raw.get("usd") or 0.0)
        else:
            try:
                completion_price = float(cp_raw)
            except (TypeError, ValueError):
                completion_price = 0.0

        cache[model_id] = {
            "raw": item,
            "prompt_price": prompt_price,
            "completion_price": completion_price,
        }

    _MODELS_CACHE = cache
    _MODELS_CACHE_TS = time.monotonic()

    log.info(
        "[LLM] Обновлён список моделей OpenRouter (в кэше %s шт.)",
        len(_MODELS_CACHE),
    )


async def _ensure_models_cache() -> None:
    settings = get_settings()
    if not _MODELS_CACHE or _cache_expired(settings.free_model_cache_ttl):
        await _fetch_models_metadata()


def _is_model_free(meta: Dict[str, Any]) -> bool:
    return meta.get("prompt_price", 0.0) == 0.0 and meta.get("completion_price", 0.0) == 0.0


async def _pick_free_model(settings) -> str:
    """
    Выбирает одну бесплатную модель:
    1) если есть активная, не в BAD, ещё free — её;
    2) иначе — первую по списку кандидатов, free и не в BAD.
    """
    global _ACTIVE_MODEL_ID

    await _ensure_models_cache()

    candidates = settings.openrouter_model_candidates

    # 1) пытаемся использовать активную
    if _ACTIVE_MODEL_ID and _ACTIVE_MODEL_ID not in _BAD_MODELS:
        meta = _MODELS_CACHE.get(_ACTIVE_MODEL_ID)
        if meta and _is_model_free(meta):
            log.info("[LLM] Используем активную бесплатную модель: %s", _ACTIVE_MODEL_ID)
            return _ACTIVE_MODEL_ID
        else:
            log.info(
                "[LLM] Активная модель %s больше не считается бесплатной или пропала, сбрасываем",
                _ACTIVE_MODEL_ID,
            )
            _ACTIVE_MODEL_ID = None

    # 2) ищем первую подходящую по списку
    for model_id in candidates:
        if model_id in _BAD_MODELS:
            log.warning(
                "[LLM] Модель %s ранее давала ошибку, временно пропускаем",
                model_id,
            )
            continue

        meta = _MODELS_CACHE.get(model_id)
        if not meta:
            log.warning("[LLM] Модель %s не найдена в /models, пропускаем", model_id)
            continue

        if _is_model_free(meta):
            log.info("[LLM] Выбрана новая активная бесплатная модель: %s", model_id)
            _ACTIVE_MODEL_ID = model_id
            return model_id

        log.info(
            "[LLM] Модель %s платная (prompt=%s, completion=%s), пропускаем",
            model_id,
            meta.get("prompt_price"),
            meta.get("completion_price"),
        )

    raise RuntimeError(
        "Не удалось найти бесплатную модель среди OPENROUTER_MODEL_CANDIDATES"
    )


async def chat_with_llm(messages: List[ChatMessage]) -> str:
    """
    Делает запрос к OpenRouter (chat/completions) с авто-выбором бесплатной модели.
    Если модель даёт ошибку (429/5xx/кривой ответ) — помечаем её bad и пробуем следующую.
    """
    global _ACTIVE_MODEL_ID, _BAD_MODELS

    settings = get_settings()
    candidates = settings.openrouter_model_candidates
    if not candidates:
        raise RuntimeError("Не задан список OPENROUTER_MODEL_CANDIDATES в .env")

    max_attempts = max(1, len(candidates))
    last_error: str | None = None

    for attempt in range(max_attempts):
        # выбираем модель с учётом BAD/ACTIVE
        model_id = await _pick_free_model(settings)

        url = settings.openrouter_api_url.rstrip("/") + "/chat/completions"
        payload: Dict[str, Any] = {
            "model": model_id,
            "messages": [m.model_dump() for m in messages],
            "temperature": 0.4,   # меньше креатива
            "top_p": 0.8,
            "max_tokens": 512,    # не разливайся мыслью по древу
        }

        headers = {
            "Authorization": f"Bearer {settings.openrouter_api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        log.info("[LLM] Запрос к модели %s (попытка %s/%s)", model_id, attempt + 1, max_attempts)

        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                resp = await client.post(url, headers=headers, json=payload)
        except Exception as e:
            # сеть/таймаут — помечаем модель проблемной
            err_text = f"Ошибка HTTP-запроса к модели {model_id}: {e}"
            log.warning("[LLM] %s", err_text)
            _BAD_MODELS.add(model_id)
            _ACTIVE_MODEL_ID = None
            last_error = err_text
            continue

        # Парсим JSON
        try:
            data = resp.json()
        except Exception:
            err_text = (
                f"Модель {model_id} вернула не JSON (HTTP {resp.status_code}): {resp.text}"
            )
            log.warning("[LLM] %s", err_text)
            _BAD_MODELS.add(model_id)
            _ACTIVE_MODEL_ID = None
            last_error = err_text
            continue

        # HTTP-ошибки
        if resp.status_code >= 400:
            if isinstance(data, dict) and "error" in data:
                err_text = (
                    f"Модель {model_id} вернула ошибку HTTP {resp.status_code}: {data['error']}"
                )
            else:
                err_text = (
                    f"Модель {model_id} вернула ошибку HTTP {resp.status_code}: {data}"
                )
            log.warning("[LLM] %s", err_text)
            _BAD_MODELS.add(model_id)
            _ACTIVE_MODEL_ID = None
            last_error = err_text
            continue

        if isinstance(data, str):
            err_text = f"Модель {model_id} вернула строку вместо объекта: {data}"
            log.warning("[LLM] %s", err_text)
            _BAD_MODELS.add(model_id)
            _ACTIVE_MODEL_ID = None
            last_error = err_text
            continue

        if not isinstance(data, dict):
            err_text = (
                f"Модель {model_id} вернула неожиданный формат /chat/completions: "
                f"{type(data)} {data}"
            )
            log.warning("[LLM] %s", err_text)
            _BAD_MODELS.add(model_id)
            _ACTIVE_MODEL_ID = None
            last_error = err_text
            continue

        # Аккуратно достаём content
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            err_text = f"Модель {model_id} вернула ответ без choices: {data}"
            log.warning("[LLM] %s", err_text)
            _BAD_MODELS.add(model_id)
            _ACTIVE_MODEL_ID = None
            last_error = err_text
            continue

        first = choices[0]
        if not isinstance(first, dict):
            err_text = f"Модель {model_id}: неожиданный формат первого choice: {first}"
            log.warning("[LLM] %s", err_text)
            _BAD_MODELS.add(model_id)
            _ACTIVE_MODEL_ID = None
            last_error = err_text
            continue

        message = first.get("message") or {}
        if not isinstance(message, dict):
            err_text = f"Модель {model_id}: неожиданный формат message: {message}"
            log.warning("[LLM] %s", err_text)
            _BAD_MODELS.add(model_id)
            _ACTIVE_MODEL_ID = None
            last_error = err_text
            continue

        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            err_text = f"Модель {model_id}: пустой или некорректный content: {data}"
            log.warning("[LLM] %s", err_text)
            _BAD_MODELS.add(model_id)
            _ACTIVE_MODEL_ID = None
            last_error = err_text
            continue

        # Успешный ответ — возвращаем
        return content.strip()

    # Если сюда дошли — ни одна модель не справилась
    raise RuntimeError(last_error or "Не удалось получить ответ ни от одной бесплатной модели")
