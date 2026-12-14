from uuid import UUID

from sqlalchemy import String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.modules.projects.models import Base


class PlatformConnection(Base):
    __tablename__ = "platform_connections"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    platform: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(120))
    environment: Mapped[str] = mapped_column(String(80))
    api_url: Mapped[str] = mapped_column(String(500))
    credential: Mapped[str | None] = mapped_column(Text)
    test_status: Mapped[str | None] = mapped_column(String(20))
