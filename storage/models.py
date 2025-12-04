from dataclasses import dataclass
from datetime import datetime


@dataclass
class User:
    id: int
    external_id: str
    created_at: datetime


@dataclass
class Message:
    id: int
    user_id: int
    role: str
    content: str
    created_at: datetime
