"""Application-defined output schemas and a strict first-party validator.

The same schema (minus length/count keywords, which some structured-output modes reject) is
sent to the provider; the full schema is always enforced here, after the response arrives.
"""
from __future__ import annotations

import copy
import unicodedata

SECTIONS = ('conditions', 'medications', 'allergies', 'vitals', 'encounters', 'gaps')
ALIAS_MAX = 8


def _sources():
    return {'type': 'array', 'maxItems': 8, 'items': {'type': 'string', 'maxLength': ALIAS_MAX}}


BRIEFING = {
    'type': 'object', 'additionalProperties': False, 'required': ['status', 'items'],
    'properties': {
        'status': {'type': 'string', 'enum': ['ok', 'insufficient_data']},
        'items': {'type': 'array', 'maxItems': 30, 'items': {
            'type': 'object', 'additionalProperties': False, 'required': ['section', 'text', 'sources'],
            'properties': {'section': {'type': 'string', 'enum': list(SECTIONS)},
                           'text': {'type': 'string', 'maxLength': 300}, 'sources': _sources()}}},
    },
}

QA = {
    'type': 'object', 'additionalProperties': False, 'required': ['status', 'items'],
    'properties': {
        'status': {'type': 'string', 'enum': ['answered', 'not_in_record', 'incomplete_record']},
        'items': {'type': 'array', 'maxItems': 12, 'items': {
            'type': 'object', 'additionalProperties': False, 'required': ['text', 'sources'],
            'properties': {'text': {'type': 'string', 'maxLength': 300}, 'sources': _sources()}}},
    },
}

DRAFT = {
    'type': 'object', 'additionalProperties': False, 'required': ['title', 'sections'],
    'properties': {
        'title': {'type': 'string', 'maxLength': 160},
        'sections': {'type': 'array', 'maxItems': 8, 'items': {
            'type': 'object', 'additionalProperties': False, 'required': ['heading', 'text', 'sources'],
            'properties': {'heading': {'type': 'string', 'maxLength': 80},
                           'text': {'type': 'string', 'maxLength': 1500}, 'sources': _sources()}}},
    },
}

SCHEMAS = {'briefing': BRIEFING, 'qa': QA, 'draft': DRAFT}
_PROVIDER_UNSUPPORTED = ('maxLength', 'maxItems', 'minItems', 'minLength')


class OutputInvalid(ValueError):
    pass


def provider_schema(schema: dict) -> dict:
    out = copy.deepcopy(schema)

    def strip(node):
        if isinstance(node, dict):
            for key in _PROVIDER_UNSUPPORTED:
                node.pop(key, None)
            for value in node.values():
                strip(value)
        elif isinstance(node, list):
            for value in node:
                strip(value)
    strip(out)
    return out


def _clean_text(value: str) -> str:
    value = unicodedata.normalize('NFC', value)
    return ''.join(c for c in value if c in '\n\t' or (ord(c) >= 32 and ord(c) != 127)).strip()


def validate(value, schema: dict, path: str = '$'):
    """Return a cleaned copy of ``value`` or raise OutputInvalid. Unknown keys, wrong types,
    values outside enums and oversized strings or arrays are all rejected."""
    kind = schema['type']
    if kind == 'object':
        if not isinstance(value, dict):
            raise OutputInvalid(f'{path}: expected object')
        props = schema['properties']
        if set(value) - set(props):
            raise OutputInvalid(f'{path}: unexpected keys')
        missing = [k for k in schema.get('required', []) if k not in value]
        if missing:
            raise OutputInvalid(f'{path}: missing {missing[0]}')
        return {k: validate(value[k], props[k], f'{path}.{k}') for k in props if k in value}
    if kind == 'array':
        if not isinstance(value, list):
            raise OutputInvalid(f'{path}: expected array')
        if len(value) > schema.get('maxItems', 1000):
            raise OutputInvalid(f'{path}: too many items')
        return [validate(v, schema['items'], f'{path}[{i}]') for i, v in enumerate(value)]
    if kind == 'string':
        if not isinstance(value, str):
            raise OutputInvalid(f'{path}: expected string')
        if 'enum' in schema and value not in schema['enum']:
            raise OutputInvalid(f'{path}: unsupported value')
        if len(value) > schema.get('maxLength', 10_000):
            raise OutputInvalid(f'{path}: too long')
        return _clean_text(value)
    raise OutputInvalid(f'{path}: unsupported schema type')  # pragma: no cover
