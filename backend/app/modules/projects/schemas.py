from datetime import datetime
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator


class ProjectStatus(StrEnum):
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    ARCHIVED = "archived"


ProjectName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
ProjectDescription = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class ProjectCreate(BaseModel):
    name: ProjectName
    description: ProjectDescription = ""
    status: ProjectStatus = ProjectStatus.IN_PROGRESS


class ProjectUpdate(BaseModel):
    name: ProjectName
    description: ProjectDescription
    status: ProjectStatus


RequirementNumber = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
DeliveryVersion = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
PersonName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class ProjectDelivery(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    requirement_number: RequirementNumber | None = None
    requirement_version: DeliveryVersion | None = None
    developer_name: PersonName | None = None
    reviewer_name: PersonName | None = None
    document_version: DeliveryVersion = "V1.0"


class ProjectDeliveryUpdate(ProjectDelivery):
    requirement_number: RequirementNumber
    developer_name: PersonName

    @field_validator("requirement_version", "reviewer_name", mode="before")
    @classmethod
    def empty_optional_value(cls, value):
        return None if isinstance(value, str) and not value.strip() else value


class ProjectRead(ProjectDelivery):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str
    status: ProjectStatus
    created_at: datetime
    updated_at: datetime
