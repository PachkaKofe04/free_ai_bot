from aiogram import Router

router = Router()

# ВАЖНО: этот импорт нужен, чтобы хендлеры действительно зарегистрировались.
# При импорте bot (в main.py) подтянется и bot.handlers,
# а декораторы @router.message(...) навесятся на router.
from . import handlers  # noqa: F401, E402

__all__ = ["router"]
