import json
from typing import Self

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "backend/.env"),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # General
    ENVIRONMENT: str = "development"
    PROJECT_NAME: str = "FounderSignal API"
    VERSION: str = "0.1.0"
    API_V1_STR: str = "/api/v1"
    PORT: int = 8000
    HOST: str = "0.0.0.0"

    # Security & Authentication
    SECRET_KEY: str = "dev_secret_key_change_in_production_min_32_chars"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7  # 7 days
    BACKEND_CORS_ORIGINS: list[str] | str = ["http://localhost:3000"]

    @field_validator("BACKEND_CORS_ORIGINS", mode="before")
    @classmethod
    def assemble_cors_origins(cls, v: str | list[str]) -> list[str]:
        if isinstance(v, str) and not v.startswith("["):
            origins = [i.strip() for i in v.split(",") if i.strip()]
        elif isinstance(v, list):
            origins = [str(i).strip() for i in v if str(i).strip()]
        elif isinstance(v, str):
            origins = json.loads(v)
        else:
            origins = []

        return origins

    # Database
    DATABASE_URL: str = (
        "postgresql+psycopg://foundersignal:foundersignal_secret@localhost:5432/foundersignal"
    )
    DB_ECHO: bool = False

    # Audio Storage Configuration
    AUDIO_STORAGE_PATH: str = "storage/audio"
    MAX_AUDIO_UPLOAD_SIZE_MB: int = 25

    # AI Providers
    MOCK_PROVIDERS: bool = True
    GNANI_PRISMA_API_KEY: str = ""
    GNANI_PRISMA_ENDPOINT: str = "https://api.vachana.ai/stt/v3"
    GNANI_PRISMA_BATCH_ENDPOINT: str = "https://api.vachana.ai/stt/v3/batch/jobs"
    TIMBRE_API_KEY: str = ""
    TIMBRE_ENDPOINT: str = "https://api.gnani.ai/timbre/v1/tts"
    # LLM Extraction Provider
    LLM_PROVIDER: str = "mock"
    LLM_FALLBACK_PROVIDER: str = ""
    LLM_API_KEY: str = ""
    LLM_MODEL: str = "gpt-4o-mini"
    GNANI_LLM_API_KEY: str = ""
    GNANI_LLM_ENDPOINT: str = "https://api.vachana.ai/v1/chat/completions"
    GNANI_LLM_MODEL: str = "evon-v3.5"
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.8-flash"

    # Background Worker Configuration
    WORKER_ENABLED: bool = True
    WORKER_POLL_INTERVAL_SECONDS: float = 2.0
    BATCH_STATUS_POLL_INTERVAL_SECONDS: int = 10
    WORKER_LEASE_DURATION_SECONDS: int = 60
    WORKER_BATCH_SIZE: int = 5
    MAX_JOB_RETRIES: int = 3
    MAX_BACKOFF_SECONDS: int = 300

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT.lower() == "production"

    @model_validator(mode="after")
    def validate_production_and_cors(self) -> Self:
        # Prevent wildcard CORS origins
        if isinstance(self.BACKEND_CORS_ORIGINS, list):
            if "*" in self.BACKEND_CORS_ORIGINS:
                raise ValueError("Wildcard origin '*' is forbidden when credentials are enabled.")

        # Validate secret key length
        if len(self.SECRET_KEY) < 32:
            raise ValueError("SECRET_KEY must be at least 32 characters long.")

        # Production Safeguards
        if self.is_production:
            llm_provider = (self.LLM_PROVIDER or "").strip().lower()
            if self.MOCK_PROVIDERS:
                raise ValueError("MOCK_PROVIDERS cannot be enabled in production mode.")
            if llm_provider == "mock":
                raise ValueError("LLM_PROVIDER cannot be 'mock' in production mode.")
            if self.SECRET_KEY == "dev_secret_key_change_in_production_min_32_chars":
                raise ValueError(
                    "SECRET_KEY must be changed from development default in production."
                )
            if not (self.GNANI_PRISMA_API_KEY or "").strip():
                raise ValueError("GNANI_PRISMA_API_KEY is required in production.")
            if not (self.TIMBRE_API_KEY or "").strip():
                raise ValueError("TIMBRE_API_KEY is required in production.")
            if llm_provider in ("gnani", "gnani_evon"):
                if not (
                    (self.GNANI_LLM_API_KEY or "").strip()
                    or (self.GNANI_PRISMA_API_KEY or "").strip()
                    or (self.LLM_API_KEY or "").strip()
                ):
                    raise ValueError(
                        "GNANI_LLM_API_KEY, GNANI_PRISMA_API_KEY, or LLM_API_KEY is required "
                        "in production when LLM_PROVIDER is 'gnani'."
                    )
            elif llm_provider == "gemini":
                if not ((self.GEMINI_API_KEY or "").strip() or (self.LLM_API_KEY or "").strip()):
                    raise ValueError(
                        "GEMINI_API_KEY is required in production when LLM_PROVIDER is 'gemini'."
                    )
            elif not (self.LLM_API_KEY or "").strip():
                raise ValueError("LLM_API_KEY is required in production.")

        return self


settings = Settings()
