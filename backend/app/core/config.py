from pathlib import Path
import secrets

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    APP_NAME: str = "ResearchGraph AI"
    APP_ENV: str = "development"
    API_V1_PREFIX: str = "/api/v1"
    DATABASE_URL: str = "sqlite:///./researchgraph.db"
    GRAPH_BACKEND: str = "sqlite"
    SPACY_MODEL: str = "en_core_web_sm"
    EMBEDDING_MODEL: str = "BAAI/bge-small-en-v1.5"
    EMBEDDING_DIMENSIONS: int = 384
    EMBEDDING_CACHE_DIR: str = "../data/models"
    RETRIEVAL_CHUNK_SIZE: int = 1200
    RETRIEVAL_CHUNK_OVERLAP: int = 180
    NEO4J_URI: str = "bolt://localhost:7687"
    NEO4J_USERNAME: str = "neo4j"
    NEO4J_PASSWORD: str = ""
    UPLOAD_DIR: str = "../data/raw"
    MAX_UPLOAD_MB: int = Field(default=30, ge=1, le=250)
    MAX_PDF_PAGES: int = Field(default=1000, ge=1, le=10000)
    MAX_EXTRACTED_TEXT_CHARS: int = Field(default=5_000_000, ge=10000, le=20000000)
    PDF_OCR_ENABLED: bool = True
    PDF_OCR_LANGUAGE: str = Field(default="eng", pattern=r"^[A-Za-z0-9_+.-]+$")
    PDF_OCR_DPI: int = Field(default=300, ge=72, le=600)
    MAX_OCR_PAGES: int = Field(default=100, ge=1, le=1000)
    TESSDATA_PATH: str = ""
    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"
    AUTH_SECRET_KEY: str = Field(default_factory=lambda: secrets.token_urlsafe(48))
    AUTH_TOKEN_ISSUER: str = "researchgraph-ai"
    AUTH_ACCESS_TOKEN_MINUTES: int = Field(default=20, gt=0, le=1440)
    AUTH_REFRESH_TOKEN_DAYS: int = Field(default=30, gt=0, le=365)
    AUTH_COOKIE_SAMESITE: str = Field(default="strict", pattern="^(strict|lax|none)$")
    AUTH_MIN_PASSWORD_LENGTH: int = Field(default=12, ge=12, le=128)
    AUTO_MIGRATE: bool = True
    LOG_LEVEL: str = "INFO"
    METRICS_ENABLED: bool = True
    MAX_ANALYTICS_PAPERS: int = Field(default=500, gt=0, le=10000)
    OPENALEX_API_KEY: str = ""
    OPENALEX_MAILTO: str = ""
    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_MODEL: str = "claude-sonnet-latest"
    ANTHROPIC_MAX_TOKENS: int = Field(default=1200, ge=128, le=4096)
    DIGEST_POLL_INTERVAL_SECONDS: int = Field(default=300, ge=30, le=3600)
    SMTP_HOST: str = ""
    SMTP_PORT: int = Field(default=587, ge=1, le=65535)
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM_EMAIL: str = ""
    SMTP_USE_STARTTLS: bool = True

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @field_validator("AUTH_SECRET_KEY", mode="before")
    @classmethod
    def generate_development_secret(cls, value, info):
        if (
            isinstance(value, str)
            and not value.strip()
            and str(info.data.get("APP_ENV", "development")).strip().lower() != "production"
        ):
            return secrets.token_urlsafe(48)
        return value

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def auth_cookie_secure(self) -> bool:
        return (
            self.APP_ENV.strip().lower() == "production"
            or self.AUTH_COOKIE_SAMESITE == "none"
        )

    @property
    def upload_path(self) -> Path:
        path = Path(self.UPLOAD_DIR)
        if not path.is_absolute():
            path = (Path(__file__).resolve().parents[3] / path).resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def embedding_cache_path(self) -> Path:
        path = Path(self.EMBEDDING_CACHE_DIR)
        if not path.is_absolute():
            path = (Path(__file__).resolve().parents[3] / path).resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path

settings = Settings()


def validate_runtime_configuration() -> None:
    if len(settings.AUTH_SECRET_KEY) < 32:
        raise RuntimeError("AUTH_SECRET_KEY must contain at least 32 characters.")
    if settings.APP_ENV.strip().lower() == "production":
        if "AUTH_SECRET_KEY" not in settings.model_fields_set:
            raise RuntimeError("AUTH_SECRET_KEY must be explicitly configured in production.")
        if settings.GRAPH_BACKEND.strip().lower() == "neo4j" and not settings.NEO4J_PASSWORD:
            raise RuntimeError("NEO4J_PASSWORD must be configured in production.")
