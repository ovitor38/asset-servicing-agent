from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # LLM
    llm_provider: str = "gemini"
    llm_model: str = "gemini/gemini-2.0-flash"
    llm_base_url: str = ""
    gemini_api_key: str = ""
    openai_api_key: str = ""
    openrouter_api_key: str = ""

    # Database
    database_url: str = "postgresql+asyncpg://asset:asset_pass@localhost:5432/asset_servicing"

    # Agent behaviour
    confidence_threshold: float = 0.75
    max_tool_rounds: int = 6

    # Paths
    golden_records_path: Path = Path("static/golden_records/golden records.csv")
    output_dir: Path = Path("./output")

    def llm_api_key(self) -> str:
        # Local server (base_url set) always uses the OpenAI-compatible key slot
        if self.llm_base_url:
            return self.openai_api_key
        mapping = {
            "gemini": self.gemini_api_key,
            "openai": self.openai_api_key,
            "openrouter": self.openrouter_api_key,
        }
        return mapping.get(self.llm_provider, "")


@lru_cache
def get_settings() -> Settings:
    return Settings()
