import logging

from config import get_settings


def get_logger(name: str) -> logging.Logger:
    """
    Единый логгер по всему проекту.
    Первый вызов настраивает формат и уровень логирования.
    """
    logger = logging.getLogger(name)

    if not logger.handlers:
        settings = get_settings()
        level = getattr(logging, settings.log_level.upper(), logging.INFO)
        logger.setLevel(level)

        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)

        # Чтобы не дублировались сообщения в root-логгер
        logger.propagate = False

    return logger
