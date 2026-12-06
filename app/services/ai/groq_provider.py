"""GroqCloud adapter: hosted open-weight models through Groq's OpenAI-compatible API
(temporary presentation feature; see docs/AI.md "Release strategy" and "GroqCloud").

Isolated like the OpenAI adapter: only ``providers.build_provider`` imports it, and only when
``AI_PROVIDER=groq`` with ``AI_EXTERNAL_ENABLED=true``. It reuses the pinned ``openai`` SDK
against a fixed Groq endpoint. Inference is HOSTED by Groq (data leaves this computer); it is
not a local model.

Hardening specific to pointing the OpenAI SDK at a third party:
  * The SDK silently reads ``OPENAI_ORG_ID``, ``OPENAI_PROJECT_ID``, ``OPENAI_CUSTOM_HEADERS``
    and ``OPENAI_ADMIN_KEY`` from the environment and would attach the first three as request
    headers. Startup refuses the provider if any is set, and the built client is re-checked, so
    no OpenAI account identifier or custom header is ever sent to Groq.
  * ``max_retries`` is 0: the SDK would otherwise sleep a request thread for up to the server's
    ``retry-after`` (capped at 2 minutes) on HTTP 429. A rate-limited request fails at once and
    is reported to the physician as rate limited.
  * Only strict ``json_schema`` output (constrained decoding) is requested. There is no fallback
    to best-effort or JSON-object mode: if a model rejects strict mode, the request fails.
"""
from __future__ import annotations

import os

from .openai_compat import OpenAICompatibleProvider
from .providers import ProviderUnavailable

GROQ_BASE_URL = 'https://api.groq.com/openai/v1'

# Code-level allowlist with fixed per-model reasoning options (Groq docs, checked 6 Dec 2026):
#   qwen/qwen3.8-27b    Preview model ("may be discontinued at short notice"). Strict mode is
#                       listed for it. Reasoning off ('none'); 'hidden' keeps any reasoning text
#                       out of message.content so only the JSON answer is returned.
#   openai/gpt-oss-120b Production model; strict mode. reasoning_format is not supported for
#                       GPT-OSS, so reasoning text is excluded with include_reasoning=false.
# No tools are ever requested; Groq's built-in tools (browser search, code execution) are
# enabled only through the ``tools`` parameter, which this adapter never sends.
GROQ_MODELS = {
    'qwen/qwen3.8-27b': {'reasoning_effort': 'none', 'reasoning_format': 'hidden'},
    'openai/gpt-oss-120b': {'reasoning_effort': 'low', 'include_reasoning': False},
}

# Environment variables the OpenAI SDK reads implicitly and must never forward to Groq.
SDK_AMBIENT_ENV = ('OPENAI_ORG_ID', 'OPENAI_PROJECT_ID', 'OPENAI_CUSTOM_HEADERS', 'OPENAI_ADMIN_KEY')


class GroqProvider(OpenAICompatibleProvider):
    NAME = 'groq'
    VENDOR = 'Groq'
    BASE_URL = GROQ_BASE_URL
    MODELS = GROQ_MODELS

    def __init__(self, api_key: str, model: str, *, timeout: float, max_retries: int = 0):
        present = [name for name in SDK_AMBIENT_ENV if os.environ.get(name)]
        if present:
            raise ProviderUnavailable('Groq inference is refused while OpenAI SDK account or header variables are '
                                      'set in the environment (' + ', '.join(present) + '). Unset them and restart.')
        super().__init__(api_key, model, timeout=timeout, max_retries=0)
        client = self._client
        if any(getattr(client, attr, None) for attr in ('organization', 'project', 'admin_api_key')):
            raise ProviderUnavailable('Untrusted provider client configuration.')
