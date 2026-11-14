from datetime import datetime
from typing import Optional
from pydantic import BaseModel, EmailStr, Field


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1)


class UserOut(BaseModel):
    id: str
    email: EmailStr
    full_name: str
    role: str
    customer_id: Optional[str] = None

    model_config = {"from_attributes": True}


class AuthResponse(BaseModel):
    user: UserOut
    csrf_token: str


class MessageResponse(BaseModel):
    detail: str


class HealthResponse(BaseModel):
    status: str
    environment: str
    time: datetime
