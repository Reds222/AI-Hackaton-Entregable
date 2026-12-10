import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import Field

from .contracts import Contract


class Price(Contract):
    input_per_million: float = Field(ge=0)
    cached_input_per_million: float | None = Field(default=None, ge=0)
    output_per_million: float = Field(ge=0)
    currency: Literal["USD"] = "USD"
    date: str
    source: str
    estimated: bool = False


class Settings(Contract):
    mode: Literal["offline", "openai", "gemini"] = "offline"
    max_file_bytes: int = Field(default=32 * 1024**2, ge=1)
    max_total_bytes: int = Field(default=512 * 1024**2, ge=1)
    max_files: int = Field(default=2000, ge=1)
    max_pages: int = Field(default=250, ge=1)
    max_table_rows: int = Field(default=100000, ge=1)
    max_model_calls: int = Field(default=24, ge=1)
    model_chunk_chars: int = Field(default=22000, ge=2000)
    ocr: bool = True
    ocr_language: str = "eng"
    allow_downloads: bool = False
    execute_code: bool = False
    docker_image: str | None = None
    r_image: str | None = None
    sandbox_seconds: int = Field(default=30, ge=1, le=300)
    sandbox_memory: str = Field(default="256m", pattern=r"^[1-9]\d*[mg]$")
    pricing: dict[str, Price] = Field(default_factory=dict)

    def model_names(self):
        fast = os.getenv("PAPER_AUDIT_MODEL_FAST") or os.getenv("PAPER_AUDIT_MODEL_REASONING")
        return {
            "fast": fast,
            "reasoning": os.getenv("PAPER_AUDIT_MODEL_REASONING") or fast,
            "vision": os.getenv("PAPER_AUDIT_MODEL_VISION"),
        }


def load(path: Path | None, mode: str | None = None) -> Settings:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) if path else {}
    if mode:
        data = {**data, "mode": mode}
    return Settings.model_validate(data)
