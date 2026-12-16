"""Validated settings for the optional intelligence runtime."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from django.conf import settings


MAX_TIMEOUT_SECONDS = 30
MAX_TOKENS = 512
MAX_STEPS = 12
MAX_TOOL_CALLS = 8


@dataclass(frozen=True)
class IntelligenceConfiguration:
    enabled: bool
    knowledge_base_path: Path
    model: str
    timeout_seconds: int
    max_tokens: int
    max_steps: int
    max_tool_calls: int

    @classmethod
    def from_django_settings(cls) -> 'IntelligenceConfiguration':
        configuration = cls(
            enabled=bool(settings.INTELLIGENCE_ENABLED),
            knowledge_base_path=Path(settings.INTELLIGENCE_KNOWLEDGE_BASE_PATH),
            model=str(settings.INTELLIGENCE_OPENROUTER_MODEL).strip(),
            timeout_seconds=int(settings.INTELLIGENCE_OPENROUTER_TIMEOUT_SECONDS),
            max_tokens=int(settings.INTELLIGENCE_OPENROUTER_MAX_TOKENS),
            max_steps=int(settings.INTELLIGENCE_MAX_STEPS),
            max_tool_calls=int(settings.INTELLIGENCE_MAX_TOOL_CALLS),
        )
        configuration.validate()
        return configuration

    def validate(self) -> None:
        if self.timeout_seconds < 1 or self.timeout_seconds > MAX_TIMEOUT_SECONDS:
            raise ValueError('INTELLIGENCE_OPENROUTER_TIMEOUT_SECONDS is out of range.')
        if self.max_tokens < 1 or self.max_tokens > MAX_TOKENS:
            raise ValueError('INTELLIGENCE_OPENROUTER_MAX_TOKENS is out of range.')
        if self.max_steps < 1 or self.max_steps > MAX_STEPS:
            raise ValueError('INTELLIGENCE_MAX_STEPS is out of range.')
        if self.max_tool_calls < 0 or self.max_tool_calls > MAX_TOOL_CALLS:
            raise ValueError('INTELLIGENCE_MAX_TOOL_CALLS is out of range.')
        if not self.knowledge_base_path.is_absolute():
            raise ValueError('INTELLIGENCE_KNOWLEDGE_BASE_PATH must be absolute.')
        if self.enabled and not self.model:
            raise ValueError('Enabled intelligence requires INTELLIGENCE_OPENROUTER_MODEL.')
