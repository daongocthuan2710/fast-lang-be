import uuid
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, EmailStr, Field

Email = Annotated[EmailStr, AfterValidator(str.lower)]
NewPassword = Annotated[str, Field(min_length=8, max_length=128)]


class SignUpIn(BaseModel):
    email: Email
    password: NewPassword


class SignInIn(BaseModel):
    email: Email
    password: str = Field(min_length=1, max_length=128)


class ForgotIn(BaseModel):
    email: Email


class ResetIn(BaseModel):
    token: str = Field(min_length=1, max_length=256)
    password: NewPassword


class UserOut(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    email: str


class TokenOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: UserOut
