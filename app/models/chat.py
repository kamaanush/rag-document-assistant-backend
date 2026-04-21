from sqlalchemy import Column, Integer, DateTime
from datetime import datetime
from zoneinfo import ZoneInfo

from app.db.database import Base


class Chat(Base):
    __tablename__ = "chats"

    id = Column(Integer, primary_key=True, index=True)
    created_at = Column(DateTime, default=lambda: datetime.now(ZoneInfo("Asia/Kolkata")))