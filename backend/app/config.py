"""Environment-based settings. No secrets are hardcoded here.

All secrets come from environment variables (see .env.example).
Defaults are safe for local development only.
"""
import os


class Settings:
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL", "sqlite:///./company_brain.db"
    )
    JWT_SECRET: str = os.getenv("JWT_SECRET", "dev-only-change-me-in-production")
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = int(os.getenv("JWT_EXPIRE_MINUTES", "480"))
    UPLOAD_DIR: str = os.getenv("UPLOAD_DIR", "./uploads")
    MAX_UPLOAD_MB: int = int(os.getenv("MAX_UPLOAD_MB", "25"))
    # Optional model providers (all off by default; local extractive is default)
    OPENAI_API_KEY: str | None = os.getenv("OPENAI_API_KEY")
    OPENAI_BASE_URL: str = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
    OPENAI_MODEL: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    OLLAMA_BASE_URL: str | None = os.getenv("OLLAMA_BASE_URL")
    OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "llama3.1:8b")
    AWS_REGION: str | None = os.getenv("AWS_REGION")
    AWS_BEDROCK_MODEL_ID: str = os.getenv(
        "AWS_BEDROCK_MODEL_ID", "amazon.nova-pro-v1:0"
    )
    # Best-of-best (closed/paid) providers — ALL optional. The core runs
    # on the local provider with no keys at all; these are used only when
    # configured, via the router's fallback chain. Terms/licences are
    # noted in ARCHITECTURE.md; never claim one was used without a key.
    ANTHROPIC_API_KEY: str | None = os.getenv("ANTHROPIC_API_KEY")
    ANTHROPIC_MODEL: str = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-5")
    GOOGLE_API_KEY: str | None = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
    GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    # Bedrock access via standard AWS env vars (AWS_ACCESS_KEY_ID /
    # AWS_SECRET_ACCESS_KEY) or an IAM role; never put keys in code.
    DEFAULT_PROVIDER: str = os.getenv("DEFAULT_PROVIDER", "local")
    # Phase 3: execution artefacts + workers (no secrets here)
    OUTBOX_DIR: str = os.getenv("OUTBOX_DIR", "./outbox")
    EXPORT_DIR: str = os.getenv("EXPORT_DIR", "./exports")
    REDIS_URL: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    CELERY_BROKER_URL: str = os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0")
    WORKER_POLL_SECONDS: float = float(os.getenv("WORKER_POLL_SECONDS", "0.5"))
    WORKER_MAX_RETRIES: int = int(os.getenv("WORKER_MAX_RETRIES", "3"))
    # SMTP is optional: without it, send_email writes to the outbox only
    # and is honestly labelled outbox-only, never "sent".
    SMTP_HOST: str | None = os.getenv("SMTP_HOST")
    SMTP_PORT: int = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USER: str | None = os.getenv("SMTP_USER")
    SMTP_PASSWORD: str | None = os.getenv("SMTP_PASSWORD")
    SMTP_FROM: str | None = os.getenv("SMTP_FROM")
    # Phase 4: integrations (webhook signing secrets; OAuth client ids in .env.example)
    SLACK_SIGNING_SECRET: str | None = os.getenv("SLACK_SIGNING_SECRET")
    GITHUB_WEBHOOK_SECRET: str | None = os.getenv("GITHUB_WEBHOOK_SECRET")
    OAUTH_REDIRECT_BASE: str = os.getenv("OAUTH_REDIRECT_BASE", "http://localhost:8000")
    CORS_ORIGINS: list[str] = [
        o.strip()
        for o in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
        if o.strip()
    ]


settings = Settings()
