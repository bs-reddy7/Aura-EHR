"""Shared adapter for hosted providers that speak the OpenAI Chat Completions protocol
(temporary presentation feature; see docs/AI.md "Release strategy").

Imported only by ``openai_provider.py`` and ``groq_provider.py``, which ``providers.build_provider``
imports lazily when the server configuration selects that provider with external inference
enabled. Each subclass fixes its endpoint, model allowlist and per-model request options in
code; nothing here is configurable from request data.

Every request: fixed ``base_url`` (re-checked after the client is built), allowlisted model,
system + user messages only, strict ``json_schema`` response format, bounded output tokens and
timeout. No ``tools``, ``functions``, ``tool_choice`` or ``stream`` parameter is ever sent.
"""
from __future__ import annotations

import json

from .providers import SYSTEM_PROMPT, AIProvider, ProviderError, ProviderRequest, ProviderResponse, ProviderUnavailable


class OpenAICompatibleProvider(AIProvider):
    NAME = ''
    VENDOR = ''            # shown in safe error messages
    BASE_URL = ''
    MODELS: dict = {}      # model id -> extra request options (sent as ``extra_body``)

    def __init__(self, api_key: str, model: str, *, timeout: float, max_retries: int):
        if model not in self.MODELS:
            raise ProviderUnavailable(f'The configured {self.VENDOR} model is not on the approved list.')
        if not api_key:
            raise ProviderUnavailable(f'No {self.VENDOR} API key is configured.')
        super().__init__(name=self.NAME, external=True, demo=False, model=model)
        from openai import OpenAI
        # base_url is passed explicitly, so OPENAI_BASE_URL in the environment is ignored.
        self._client = OpenAI(api_key=api_key, base_url=self.BASE_URL, timeout=timeout, max_retries=max_retries)
        if str(self._client.base_url).rstrip('/') != self.BASE_URL:
            raise ProviderUnavailable('Untrusted provider endpoint.')

    def _options(self) -> dict:
        options = self.MODELS[self.model]
        return {'extra_body': dict(options)} if options else {}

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
                **self._options(),
            )
        except openai.RateLimitError:
            raise ProviderError('RateLimitError', rate_limited=True) from None
        except openai.OpenAIError as exc:
            # Only the exception class name is kept: SDK messages can echo request details.
            raise ProviderError(type(exc).__name__) from None
        try:
            choice = completion.choices[0]
            text = choice.message.content
            if getattr(choice.message, 'refusal', None):
                raise ProviderError('refusal')
            if choice.finish_reason != 'stop' or not isinstance(text, str):
                raise ProviderError(f'finish_reason={choice.finish_reason}'[:40])
        except (AttributeError, IndexError, TypeError):
            raise ProviderError('malformed provider response') from None
        usage = getattr(completion, 'usage', None)
        return ProviderResponse(text, getattr(usage, 'prompt_tokens', None), getattr(usage, 'completion_tokens', None))
