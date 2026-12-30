from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    llm_provider: Literal["demo", "ollama", "gemini", "anthropic", "openai"] = "demo"
    llm_model: str = ""
    gemini_api_key: str = ""
    anthropic_api_key: str = ""
    openai_api_key: str = ""
    # US dollars for a million tokens, for models that costs.py has no price for.
    llm_input_price: float | None = Field(default=None, ge=0)
    llm_output_price: float | None = Field(default=None, ge=0)
    ollama_url: str = "http://localhost:11434"

    # Lets the researcher search the web. The queries it writes are sent to tavily.com.
    web_search: bool = True
    tavily_api_key: str = ""

    database_url: str = "sqlite:///data/agentflow.db"
    chroma_url: str = ""
    data_dir: Path = Path("data")
    # "default" is a small local model. "hash" only matches words, which is enough for tests.
    embeddings: Literal["default", "hash"] = "default"

    queue: Literal["inline", "celery"] = "inline"
    redis_url: str = "redis://localhost:6379/0"

    # False means new people need an invite link. The first account can always be created.
    open_signup: bool = True

    confidence_threshold: float = Field(default=0.6, ge=0, le=1)
    max_revisions: int = Field(default=2, ge=0)
    max_tool_rounds: int = Field(default=6, ge=1)
    max_parallel_steps: int = Field(default=3, ge=1)

    @property
    def parallel_steps(self) -> int:
        # A model on this computer answers one call at a time, so waiting in line gains nothing.
        return 1 if self.llm_provider == "ollama" else self.max_parallel_steps

    @field_validator("llm_input_price", "llm_output_price", mode="before")
    @classmethod
    def _empty_means_not_set(cls, value):
        return None if value == "" else value

    @property
    def uses_postgres(self) -> bool:
        return self.database_url.startswith("postgresql")


@lru_cache
def get_settings() -> Settings:
    return Settings()
