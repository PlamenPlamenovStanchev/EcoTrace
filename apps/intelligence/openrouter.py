"""Lazy, bounded OpenRouter adapter with no import-time network activity."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .configuration import IntelligenceConfiguration
from .privacy import PrivacyOutcome, screen_provider_text


OPENROUTER_COMPLETIONS_URL = 'https://openrouter.ai/api/v1/chat/completions'
MAX_PROMPT_CHARACTERS = 4_000


class OpenRouterUnavailable(RuntimeError):
    """A safe category for unavailable or failed provider access."""


class PrivacyReviewRequired(RuntimeError):
    """Input requires expert review; the exception never carries source text."""


@dataclass(frozen=True)
class OpenRouterAdapter:
    configuration: IntelligenceConfiguration
    api_key: str
    opener: Callable[..., object] = urlopen

    def complete(self, role: str, prompt: str, *, max_tokens: int) -> str:
        """Make one bounded request only after an explicit service call."""
        if not self.configuration.enabled:
            raise OpenRouterUnavailable('feature_disabled')
        if not self.api_key.strip():
            raise OpenRouterUnavailable('missing_api_key')
        if not isinstance(role, str) or not role or not isinstance(prompt, str) or not prompt.strip() or len(prompt) > MAX_PROMPT_CHARACTERS:
            raise ValueError('prompt is invalid.')
        if not isinstance(max_tokens, int) or max_tokens < 1:
            raise ValueError('max_tokens is invalid.')
        screening = screen_provider_text(prompt)
        if screening.outcome is PrivacyOutcome.BLOCKED:
            raise PrivacyReviewRequired('privacy_expert_review_required')

        payload = json.dumps({
            'model': self.configuration.model,
            'messages': [{'role': 'user', 'content': screening.provider_text}],
            'max_tokens': min(max_tokens, self.configuration.max_tokens),
        }).encode('utf-8')
        request = Request(
            OPENROUTER_COMPLETIONS_URL,
            data=payload,
            headers={
                'Authorization': f'Bearer {self.api_key}',
                'Content-Type': 'application/json',
            },
            method='POST',
        )
        try:
            with self.opener(request, timeout=self.configuration.timeout_seconds) as response:
                body = json.loads(response.read().decode('utf-8'))
            content = body['choices'][0]['message']['content']
            if not isinstance(content, str) or not content.strip():
                raise OpenRouterUnavailable('invalid_provider_response')
            return content
        except (HTTPError, URLError, TimeoutError, OSError, KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError) as error:
            if isinstance(error, OpenRouterUnavailable):
                raise
            raise OpenRouterUnavailable('provider_unavailable') from None
