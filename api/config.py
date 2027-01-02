from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Oracle Database
    oracle_dsn: str = "localhost:1525/FREEPDB1"
    oracle_user: str = "f1app"
    oracle_password: str = "f1app"

    # Ollama
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen3.5:35b-a3b"

    # LLM provider: "ollama" (default) or "muse-glimmer"
    llm_provider: Literal["ollama", "muse-glimmer"] = "ollama"

    # Muse-Glimmer -- OpenAI-compatible server (ExLlamaV3 via TabbyAPI), not an Ollama model
    muse_base_url: str = "http://127.0.0.1:8020/v1"
    muse_model: str = "muse-glimmer"
    muse_timeout: float = 600.0
    muse_max_tokens: int = 4096
    muse_reasoning_effort: Literal["low", "medium", "high", "xhigh"] = "low"

    @property
    def llm_model(self) -> str:
        """Model name for the selected provider."""
        return self.muse_model if self.llm_provider == "muse-glimmer" else self.ollama_model

    # AI pipeline
    agentic_chat: bool = Field(
        default=True,
        description="Use the tool-calling agentic pipeline first (falls back to classic RAG)",
    )

    # External APIs
    openf1_base_url: str = "https://api.openf1.org/v1"
    ergast_base_url: str = "https://ergast.com/api/f1"

    # App
    app_env: str = "development"
    log_level: str = "INFO"

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


settings = Settings()
