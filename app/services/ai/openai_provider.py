"""OpenAI adapter (temporary presentation feature; see docs/AI.md "Release strategy").

Isolated from the core EHR: only ``providers.build_provider`` imports it, and only when the
server configuration selects ``AI_PROVIDER=openai`` with ``AI_EXTERNAL_ENABLED=true``.
Deleting this file, the ``openai`` pins in requirements.txt and the OpenAI config keys
removes the external-inference attack surface without touching Clinical or Sentinel.
"""
from __future__ import annotations

import json

from .providers import SYSTEM_PROMPT, AIProvider, ProviderError, ProviderRequest, ProviderResponse, ProviderUnavailable

OPENAI_BASE_URL = 'https://api.openai.com/v1'
# Code-level allowlist. The operator selects one with AI_OPENAI_MODEL; availability must be
# confirmed on the OpenAI models page before enabling external inference.
OPENAI_MODELS = ('gpt-5-mini', 'gpt-5-nano', 'gpt-5')


class OpenAIProvider(AIProvider):
    """External inference through the official SDK. Endpoint fixed; model allowlisted;
    no tools/functions are ever passed; the key is never logged or rendered."""

    def __init__(self, api_key: str, model: str, *, timeout: float, max_retries: int):
        if model not in OPENAI_MODELS:
            raise ProviderUnavailable('The configured OpenAI model is not on the approved list.')
        if not api_key:
            raise ProviderUnavailable('No OpenAI API key is configured.')
        super().__init__(name='openai', external=True, demo=False, model=model)
        from openai import OpenAI
        # base_url is passed explicitly, so OPENAI_BASE_URL in the environment is ignored.
        self._client = OpenAI(api_key=api_key, base_url=OPENAI_BASE_URL, timeout=timeout,
                              max_retries=max_retries)
        if str(self._client.base_url).rstrip('/') != OPENAI_BASE_URL:
            raise ProviderUnavailable('Untrusted provider endpoint.')

    def generate(self, request: ProviderRequest) -> ProviderResponse:
        import openai
        from .schemas import provider_schema
        try:
            completion = self._client.chat.completions.create(
                model=self.model,
                messages=[{'role': 'system', 'content': SYSTEM_PROMPT},
                          {'role': 'user', 'content': json.dumps(request.payload, ensure_ascii=False)}],
                response_format={'type': 'json_schema', 'json_schema': {
                    'name': f'aura_{request.task}', 'strict': True, 'schema': provider_schema(request.schema)}},
                max_completion_tokens=request.max_output_tokens,
                timeout=request.timeout,
            )
        except openai.OpenAIError as exc:
            raise ProviderError(type(exc).__name__) from None
        try:
            choice = completion.choices[0]
            text = choice.message.content
            if choice.finish_reason != 'stop' or not isinstance(text, str):
                raise ProviderError(f'finish_reason={choice.finish_reason}')
        except (AttributeError, IndexError, TypeError):
            raise ProviderError('malformed provider response') from None
        usage = getattr(completion, 'usage', None)
        return ProviderResponse(text, getattr(usage, 'prompt_tokens', None), getattr(usage, 'completion_tokens', None))
