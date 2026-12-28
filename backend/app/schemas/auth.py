from pydantic import BaseModel, EmailStr, Field, field_validator


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=1024)
    tenant_slug: str | None = Field(default=None, min_length=1, max_length=80)


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=1024)
    workspace_name: str = Field(min_length=1, max_length=200)

    @field_validator("workspace_name")
    @classmethod
    def normalize_workspace_name(cls, value: str) -> str:
        name = value.strip()
        if not name:
            raise ValueError("Workspace name cannot be empty.")
        return name


class UserProfile(BaseModel):
    id: int
    email: EmailStr
    tenant_id: int
    tenant_name: str
    tenant_slug: str
    role: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserProfile


class SessionTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserProfile


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=32, max_length=256)


class CreateMemberRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=1024)
    role: str = Field(default="member", pattern="^(admin|member)$")


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=12, max_length=1024)
