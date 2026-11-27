from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from agents.email_validation import is_valid_email_address


class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=1, max_length=160)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=12, max_length=128)

    @field_validator("full_name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Name cannot be empty.")
        return value

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        value = value.strip()
        if not is_valid_email_address(value):
            raise ValueError("Enter a valid email address.")
        return value.lower()


class EmailCodeRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    code: str = Field(pattern=r"^\d{6}$")

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        value = value.strip()
        if not is_valid_email_address(value):
            raise ValueError("Enter a valid email address.")
        return value.lower()


class EmailRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        value = value.strip()
        if not is_valid_email_address(value):
            raise ValueError("Enter a valid email address.")
        return value.lower()


class LoginRequest(EmailRequest):
    password: str = Field(min_length=1, max_length=128)


class PasswordResetRequest(EmailCodeRequest):
    new_password: str = Field(min_length=12, max_length=128)


class AuthUserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    full_name: str
    email: str
    created_at: datetime


class MessageResponse(BaseModel):
    message: str


class LoginResponse(BaseModel):
    user: AuthUserResponse
    expires_at: datetime
