import re
from functools import lru_cache
from itertools import pairwise
from pathlib import Path
from typing import Annotated, Any, Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Environment variables take precedence over the project's .env file."""

    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", extra="ignore")

    database_url: str
    # The built web app (frontend/dist). Empty: only the API and MCP are served.
    web_dir: Path | None = None
    eta_speed_kmh: float = Field(default=20, gt=0)
    # Restaurants further than this from the user cannot deliver.
    delivery_radius_km: float = Field(default=30, gt=0)
    # How long a previewed order can be confirmed.
    preview_ttl_seconds: int = Field(default=300, gt=0)
    # Seconds after placement: ACCEPTED, PREPARING, OUT_FOR_DELIVERY, DELIVERED.
    simulator_stage_seconds: Annotated[tuple[int, int, int, int], NoDecode] = (30, 60, 180, 300)

    # Host names clients may use to reach /mcp. A deployment must add its own.
    mcp_allowed_hosts: Annotated[tuple[str, ...], NoDecode] = (
        "localhost",
        "localhost:*",
        "127.0.0.1",
        "127.0.0.1:*",
    )

    @field_validator("database_url")
    @classmethod
    def use_the_installed_driver(cls, value: str) -> str:
        """Hosting companies give out postgres:// or postgresql:// addresses."""
        return re.sub(r"^postgres(ql)?://", "postgresql+psycopg://", value.strip())

    @field_validator("web_dir", mode="before")
    @classmethod
    def empty_is_none(cls, value: Any) -> Any:
        return value or None

    @field_validator("web_dir")
    @classmethod
    def web_app_is_built(cls, value: Path | None) -> Path | None:
        if value and not (value / "index.html").is_file():
            raise ValueError("has no index.html. Build the web app first")
        return value

    @field_validator("mcp_allowed_hosts", mode="before")
    @classmethod
    def split_hosts(cls, value: Any) -> Any:
        if isinstance(value, str):
            return tuple(host.strip() for host in value.split(",") if host.strip())
        return value

    @field_validator("simulator_stage_seconds", mode="before")
    @classmethod
    def split_stages(cls, value: Any) -> Any:
        return tuple(value.split(",")) if isinstance(value, str) else value

    @field_validator("simulator_stage_seconds")
    @classmethod
    def stages_increase(cls, value: tuple[int, ...]) -> tuple[int, ...]:
        if value[0] <= 0 or any(later <= earlier for earlier, later in pairwise(value)):
            raise ValueError("must be positive and increasing")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()


class AuthSettings(BaseSettings):
    """Kept separate so that migrations and seeding do not need a signing key."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env", extra="ignore", hide_input_in_errors=True
    )

    # HS256 needs a key of at least 32 bytes.
    jwt_secret: SecretStr = Field(min_length=32)
    jwt_expire_minutes: int = Field(default=60, gt=0)
    # Evaluation tokens cannot be renewed by logging in, so they last longer.
    eval_token_expire_minutes: int = Field(default=1440, gt=0)
    # Turn off only for local development without HTTPS.
    session_cookie_secure: bool = True
    # For a public demonstration: accounts need an address that cannot belong to anybody.
    demo_emails_only: bool = False
    # Behind a proxy, every request seems to come from the proxy. This names the header in which it
    # reports the visitor. Set it only if the proxy replaces whatever visitors send themselves.
    client_ip_header: str = ""


@lru_cache
def get_auth_settings() -> AuthSettings:
    return AuthSettings()


Provider = Literal["ollama", "gemini", "groq"]


class AgentSettings(BaseSettings):
    """The language model and the Genie agent. The defaults need no cloud account."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env", extra="ignore", hide_input_in_errors=True
    )

    llm_provider: Provider = "ollama"
    # Tried in order if the first provider fails. Cloud providers receive the user's messages, so
    # none is used unless it is listed here.
    llm_fallbacks: Annotated[tuple[Provider, ...], NoDecode] = ()
    llm_think: bool = False
    llm_context_tokens: int = Field(default=4096, ge=4096)
    # The first call after a quiet period also loads the model.
    llm_timeout_seconds: float = Field(default=45, gt=0)
    agent_turn_seconds: float = Field(default=90, gt=0)
    mcp_url: str = "http://localhost:8000/mcp"

    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen3.5:9b"
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = ""
    # The least reasoning, as in the evaluation. Empty: the model's own default.
    gemini_reasoning_effort: Literal["", "none", "minimal", "low", "medium", "high"] = "minimal"
    # Below the free plan (15 a minute, 250,000 tokens a minute, 500 a day)
    gemini_requests_per_minute: int = Field(default=10, gt=0)
    gemini_tokens_per_minute: int = Field(default=200_000, gt=0)
    gemini_requests_per_day: int = Field(default=400, gt=0)
    # A longer wait counts as a failure, and the next provider is asked.
    gemini_max_wait_seconds: float = Field(default=5, ge=0)
    gemini_usage_file: Path = PROJECT_ROOT / "logs" / "gemini_usage.json"
    # For hosts that lose their files on a restart: count in the database instead
    gemini_usage_in_database: bool = False
    # Of one user, while a cloud model answers, so that nobody uses up the day alone. 0: no limit
    chat_messages_per_day: int = Field(default=0, ge=0)
    groq_api_key: SecretStr = SecretStr("")
    groq_model: str = ""

    @field_validator("llm_fallbacks", mode="before")
    @classmethod
    def split_fallbacks(cls, value: Any) -> Any:
        if isinstance(value, str):
            return tuple(name.strip() for name in value.split(",") if name.strip())
        return value

    @model_validator(mode="after")
    def chosen_providers_are_configured(self) -> Self:
        for name in (self.llm_provider, *self.llm_fallbacks):
            if name != "ollama" and not all(self.cloud_credentials(name)):
                raise ValueError(f"{name.upper()}_API_KEY and {name.upper()}_MODEL must be set")
        return self

    @property
    def cloud_providers(self) -> list[str]:
        """Who receives the users' messages, apart from this computer."""
        return [name for name in dict.fromkeys((self.llm_provider, *self.llm_fallbacks)) if name != "ollama"]

    def cloud_credentials(self, name: str) -> tuple[str, str]:
        """The model and API key of a cloud provider."""
        return getattr(self, f"{name}_model"), getattr(self, f"{name}_api_key").get_secret_value()


@lru_cache
def get_agent_settings() -> AgentSettings:
    return AgentSettings()
