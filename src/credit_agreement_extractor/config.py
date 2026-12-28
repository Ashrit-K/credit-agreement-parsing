"""Environment-backed credentials/configuration for the shared OpenCode client.

Loading settings is separate from running the scaffold pipeline. This lets the
conversion and scaffold functions work without credentials,
and ``SecretStr`` prevents accidental key disclosure in logs and tracebacks.
"""

from enum import StrEnum

from pydantic import AnyHttpUrl, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class LlmProvider(StrEnum):
    """Supported shared LLM gateway backends."""

    OPENCODE = "opencode"
    OPENROUTER = "openrouter"


class ApiStyle(StrEnum):
    """Endpoint shapes currently documented by OpenCode Zen."""

    RESPONSES = "responses"
    CHAT_COMPLETIONS = "chat_completions"
    MESSAGES = "messages"


class LlmSettings(BaseSettings):
    """Shared gateway provider selection loaded from ``.env``."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="LLM_",
        extra="ignore",
    )

    provider: LlmProvider = LlmProvider.OPENCODE


class OpenCodeSettings(BaseSettings):
    """OpenCode credentials and endpoint selection loaded from ``.env``."""

    # The prefix maps ``api_key`` to ``OPENCODE_API_KEY`` and applies the same
    # convention to every provider setting. Unknown variables are ignored so a
    # project-level .env may safely hold unrelated configuration later.
    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="OPENCODE_",
        extra="ignore",
    )

    api_key: SecretStr | None = None
    model: str | None = None
    base_url: AnyHttpUrl = AnyHttpUrl("https://opencode.ai/zen/v1")
    api_style: ApiStyle = ApiStyle.RESPONSES

    def require_live_credentials(self) -> None:
        """Fail clearly only when a caller requests live model access."""
        missing: list[str] = []
        if self.api_key is None:
            missing.append("OPENCODE_API_KEY")
        if not self.model:
            missing.append("OPENCODE_MODEL")
        if missing:
            raise ValueError(f"Missing live OpenCode settings: {', '.join(missing)}")


class OpenRouterSettings(BaseSettings):
    """OpenRouter credentials and routing preferences loaded from ``.env``."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="OPENROUTER_",
        extra="ignore",
    )

    api_key: SecretStr | None = None
    model: str | None = None
    base_url: AnyHttpUrl = AnyHttpUrl("https://openrouter.ai/api/v1")
    sort: str | None = "price"
    quantizations: str | None = None
    data_collection: str | None = None
    zdr: bool = False
    provider_order: str | None = None
    provider_ignore: str | None = None
    app_url: str | None = None
    app_name: str = "CreditAgreementParser"

    @field_validator("sort")
    @classmethod
    def _validate_sort(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        if value not in ("price", "throughput", "latency"):
            raise ValueError("OPENROUTER_SORT must be one of: price, throughput, latency.")
        return value

    @field_validator("data_collection")
    @classmethod
    def _validate_data_collection(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        if value not in ("allow", "deny"):
            raise ValueError("OPENROUTER_DATA_COLLECTION must be one of: allow, deny.")
        return value

    def require_live_credentials(self) -> None:
        """Fail clearly only when a caller requests live OpenRouter access."""
        missing: list[str] = []
        if self.api_key is None:
            missing.append("OPENROUTER_API_KEY")
        if not self.model:
            missing.append("OPENROUTER_MODEL")
        if missing:
            raise ValueError(f"Missing live OpenRouter settings: {', '.join(missing)}")
