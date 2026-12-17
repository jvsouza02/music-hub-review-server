from enum import Enum
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StrictBool


class UserRole(Enum):
    USER = "user"
    MODERATOR = "moderator"
    ADMIN = "admin"


class User(BaseModel):
    model_config = ConfigDict(
        frozen=True,  # Impede que a entidade se torne mutável
        from_attributes=True,  # Permite a conversão para modelos SQLAchemy
        str_strip_whitespace=True,  # Trim leading and trailing whitespace from strings
    )

    id: UUID = Field(default_factory=uuid4)
    username: str = Field(min_length=2, max_length=50)
    email: EmailStr
    password: str
    role: UserRole = UserRole.USER
    is_active: StrictBool = True
