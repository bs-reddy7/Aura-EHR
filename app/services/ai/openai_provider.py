"""OpenAI adapter (temporary presentation feature; see docs/AI.md "Release strategy").

Isolated from the core EHR: only ``providers.build_provider`` imports it, and only when the
server configuration selects ``AI_PROVIDER=openai`` with ``AI_EXTERNAL_ENABLED=true``.
Deleting this file, ``openai_compat.py``, the ``openai`` pins in requirements.txt and the
OpenAI config keys removes the external-inference attack surface without touching Clinical
or Sentinel.
"""
from __future__ import annotations

from .openai_compat import OpenAICompatibleProvider

OPENAI_BASE_URL = 'https://api.openai.com/v1'
# Code-level allowlist. The operator selects one with AI_OPENAI_MODEL; availability must be
# confirmed on the OpenAI models page before enabling external inference.
OPENAI_MODELS = ('gpt-5-mini', 'gpt-5-nano', 'gpt-5')


class OpenAIProvider(OpenAICompatibleProvider):
    """External inference through the official SDK. Endpoint fixed; model allowlisted;
    no tools/functions are ever passed; the key is never logged or rendered."""
    NAME = 'openai'
    VENDOR = 'OpenAI'
    BASE_URL = OPENAI_BASE_URL
    MODELS = {model: {} for model in OPENAI_MODELS}
