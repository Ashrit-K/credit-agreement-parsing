"""Shared LLM transport: normalize gateway/endpoint differences, not legal meaning."""
from __future__ import annotations
from copy import deepcopy
from dataclasses import dataclass
import json
import math
import re
import time
import urllib.request
import urllib.error
from .config import LlmProvider, LlmSettings, OpenCodeSettings, OpenRouterSettings
from .tracing import current_trace, traced

OPENCODE_ZEN_BASE_URL = 'https://opencode.ai/zen/v1'
OPENCODE_OPENAI_BASE_URL = 'https://opencode.ai/inference/openai/v1'
OPENCODE_ANTHROPIC_BASE_URL = 'https://opencode.ai/inference/anthropic/v1'
OPENROUTER_BASE_URL = 'https://openrouter.ai/api/v1'
OPENROUTER_FP8_QUANTIZATIONS = ('fp8', 'fp16', 'bf16', 'fp32')

# Explicit routes keep unrecognized models from silently using a wrong API.
MODEL_ROUTES = {'gpt-5.6-luna':'responses', 'gpt-5.6-sol':'responses',
                'gpt-5.6-terra':'responses', 'gpt-6-luna':'responses',
                'qwen3.8-max':'chat_completions', 'qwen3.8-flash':'messages',
                'deepseek-v4.1-flash':'chat_completions',
                'deepseek-v4.1-flash-fast':'chat_completions',
                'deepseek-v4.1-flash-free':'chat_completions',
                'deepseek-v4-pro':'chat_completions', 'deepseek-v4-flash':'chat_completions'}

# Verified canonical-to-OpenRouter wire slug map so downstream stages and
# checkpoints keep canonical model IDs while OpenRouter routes to exact slugs.
OPENROUTER_MODEL_MAP = {
    'deepseek-v4.1-flash': 'deepseek/deepseek-v4.1-flash-1214',
    'deepseek-v4.1-flash-fast': 'deepseek/deepseek-v4.1-flash-1214',
    'deepseek-v4.1-flash-free': 'deepseek/deepseek-v4.1-flash-1214',
    'deepseek-v4-pro': 'deepseek/deepseek-v4-pro-0813',
    'deepseek-v4-flash': 'deepseek/deepseek-v4-flash-0731',
    'gpt-5.6-luna': 'openai/gpt-5.6-luna',
    'gpt-5.6-sol': 'openai/gpt-5.6-sol',
    'gpt-5.6-terra': 'openai/gpt-5.6-terra',
    'gpt-6-luna': 'openai/gpt-6-luna',
    'qwen3.8-max': 'qwen/qwen3.8-max-0902',
    'qwen3.8-flash': 'qwen/qwen3.8-flash',
}
OPENROUTER_SLUG_RE = re.compile(r'^[A-Za-z0-9_.-]+/[A-Za-z0-9_.:-]+$')

# Dated gateway list-price snapshot, not a claim about a user's final bill.
# Overrides can replace this mapping; an empty mapping disables estimates.
# Unknown models/tiers remain unknown rather than inheriting Luna pricing.
DEFAULT_PRICING = {
    'gpt-5.6-luna': {
        'date':'2026-10-01', 'source':'https://opencode.ai/docs/zen/#pricing',
        'currency':'USD', 'input_per_million':0.20, 'output_per_million':1.20,
        'cached_input_per_million':0.02, 'cache_write_per_million':0.25,
        'max_input_tokens':272000,
    },
    'deepseek-v4.1-flash': {
        'date':'2026-12-16', 'source':'https://opencode.ai/zen/v1/models',
        'currency':'USD', 'input_per_million':0.12, 'output_per_million':0.48,
        'cached_input_per_million':0.0024, 'max_input_tokens':1000000,
    },
    'deepseek-v4-pro': {
        'date':'2026-12-16', 'source':'https://opencode.ai/zen/v1/models',
        'currency':'USD', 'input_per_million':1.74, 'output_per_million':3.48,
        'cached_input_per_million':0.145, 'max_input_tokens':1000000,
    },
}


def _resolve_endpoint_url(base_url: str, style: str) -> str:
    """Resolve protocol-specific OpenCode inference roots while honoring custom proxies."""
    endpoint = {'responses':'/responses', 'chat_completions':'/chat/completions',
                'messages':'/messages'}[style]
    root = str(base_url).rstrip('/')
    if root in (OPENCODE_ZEN_BASE_URL, OPENCODE_OPENAI_BASE_URL, OPENCODE_ANTHROPIC_BASE_URL):
        base = OPENCODE_ANTHROPIC_BASE_URL if style == 'messages' else OPENCODE_OPENAI_BASE_URL
        return base + endpoint
    return root + endpoint


def _normalize_strict_schema(schema: dict) -> dict:
    """Normalize Pydantic JSON schemas for OpenAI-compatible strict json_schema mode."""
    root = deepcopy(schema)

    def walk(node):
        if isinstance(node, list):
            for item in node:
                walk(item)
            return
        if not isinstance(node, dict):
            return
        if '$ref' in node:
            ref = node['$ref']
            node.clear()
            node['$ref'] = ref
            return
        # Constrained JSON-schema decoders (e.g. DeepSeek Flash) anchor regex
        # `pattern` as full-string match, turning Pydantic's `\S` into 1 char.
        # Strip `pattern` on the wire while keeping full Pydantic checks in Python.
        node.pop('pattern', None)
        if node.get('type') == 'object' or 'properties' in node:
            node['additionalProperties'] = False
            props = node.get('properties')
            if isinstance(props, dict):
                node['required'] = list(props.keys())
                for prop_schema in props.values():
                    walk(prop_schema)
        for key in ('$defs', 'definitions'):
            defs = node.get(key)
            if isinstance(defs, dict):
                for def_schema in defs.values():
                    walk(def_schema)
        for key in ('items', 'additionalProperties'):
            if isinstance(node.get(key), dict):
                walk(node[key])
        for key in ('anyOf', 'oneOf', 'allOf'):
            if isinstance(node.get(key), list):
                walk(node[key])

    walk(root)
    return root


class LlmError(RuntimeError):
    def __init__(self, message, *, retryable=False, status=None):
        super().__init__(message)
        self.retryable, self.status = retryable, status


@dataclass(frozen=True)
class LlmResponse:
    text: str
    model: str
    api_style: str
    usage: dict
    latency_seconds: float
    cost: dict
    response_id: str | None = None


def visible_response(value):
    """Strip provider thinking before debug persistence, retaining usage counts.

    A raw provider response can contain chain-of-thought even when we never
    requested a reasoning summary. Never persist those blocks or signatures.
    This is a logging view only; parsing still uses the original in memory.
    """
    if isinstance(value, dict):
        if value.get('type') in ('thinking', 'redacted_thinking', 'reasoning'):
            return {'type': value['type'], 'omitted': True}
        hidden = {'reasoning', 'reasoning_content', 'reasoning_details', 'thinking',
                  'signature', 'encrypted_content', 'redacted_data'}
        return {k: visible_response(v) for k, v in value.items() if k not in hidden}
    if isinstance(value, list):
        return [visible_response(v) for v in value]
    return value


def estimate_cost(usage, rates=None):
    """Use explicit dated gateway rates only; missing data is not free usage."""
    if not rates or not all(k in rates for k in ('date','source','currency','input_per_million','output_per_million')):
        return {'kind':'unknown','amount':None}
    inputs, outputs = usage.get('input_tokens'), usage.get('output_tokens')
    if not isinstance(inputs, int) or not isinstance(outputs, int) or min(inputs, outputs) < 0:
        return {'kind':'unknown','amount':None}
    if inputs > rates.get('max_input_tokens',float('inf')):
        return {'kind':'unknown','amount':None}
    cached = (usage.get('input_tokens_details') or {}).get('cached_tokens', 0) or 0
    written = (usage.get('input_tokens_details') or {}).get('cache_write_tokens', 0) or 0
    if cached and 'cached_input_per_million' not in rates:
        return {'kind':'unknown','amount':None}
    if not isinstance(cached, int) or not 0 <= cached <= inputs:
        return {'kind':'unknown','amount':None}
    if not isinstance(written,int) or written < 0 or written+cached > inputs or written and 'cache_write_per_million' not in rates:
        return {'kind':'unknown','amount':None}
    # Reasoning tokens are a detail of output_tokens, not an additional charge.
    amount = ((inputs-cached-written)*rates['input_per_million'] + cached*rates.get('cached_input_per_million',0)
              + written*rates.get('cache_write_per_million',0)
              + outputs*rates['output_per_million']) / 1_000_000
    return {'kind':'estimated','amount':amount,'currency':rates['currency'],
            'pricing_date':rates['date'],'pricing_source':rates['source']}


class OpenCodeClient:
    def __init__(self, settings=None, *, opener=None, pricing=None, timeout_seconds=300,
                 max_output_tokens=32768):
        # High-effort non-streaming responses may legitimately exceed a minute.
        # This transport setting changes neither the prompt nor cache identity.
        if (isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float))
            or not math.isfinite(timeout_seconds) or timeout_seconds <= 0):
            raise ValueError('timeout_seconds must be a positive finite number.')
        self.timeout_seconds = timeout_seconds
        if type(max_output_tokens) is not int or max_output_tokens <= 0:
            raise ValueError('max_output_tokens must be a positive integer.')
        self.max_output_tokens = max_output_tokens
        self.settings = settings or OpenCodeSettings()
        self.opener = opener or urllib.request.urlopen
        self.pricing = DEFAULT_PRICING if pricing is None else pricing

    @traced('LLM')
    def complete(self, system, evidence, *, model=None, reasoning_effort='medium',
                 api_style=None, json_schema=None, schema_name='structured_output',
                 debug=False, run_id=None, trace_root='tmp/runs'):
        model = model or self.settings.model or 'gpt-5.6-luna'
        style = api_style or MODEL_ROUTES.get(model)
        if style not in ('responses','chat_completions','messages'):
            raise ValueError('Unknown model route: supply an explicit supported api_style.')
        if reasoning_effort not in ('none','minimal','low','medium','high','xhigh','max'):
            raise ValueError('Unsupported reasoning effort.')
        key = self.settings.api_key
        if key is None or not key.get_secret_value().strip():
            raise ValueError('OPENCODE_API_KEY is required.')
        content = json.dumps(evidence, ensure_ascii=False)
        if style == 'responses':
            text_format = ({'type':'json_schema','name':schema_name,'strict':True,
                            'schema':_normalize_strict_schema(json_schema)}
                           if json_schema is not None else {'type':'json_object'})
            payload = {'model':model,'instructions':system,'input':content,'store':False,
                       'reasoning':{'effort':reasoning_effort},'max_output_tokens':self.max_output_tokens,
                       'text':{'format':text_format}}
        elif style == 'chat_completions':
            response_format = ({'type':'json_schema','json_schema':{
                                'name':schema_name,'strict':True,
                                'schema':_normalize_strict_schema(json_schema)}}
                               if json_schema is not None else {'type':'json_object'})
            payload = {'model':model,'messages':[{'role':'system','content':system},
                       {'role':'user','content':content}], 'max_tokens':self.max_output_tokens,
                       'response_format':response_format}
            # Do not claim a reasoning override was honored by an open model
            # unless it is explicitly supplied to that endpoint.
            if reasoning_effort != 'none': payload['reasoning_effort'] = reasoning_effort
        else:
            # OpenCode's non-adaptive Messages high variant uses a 16k thinking
            # budget. This is a budget mapping, not a native reasoning_effort
            # dial. Other tiers are rejected rather than silently translated.
            # Source: anomalyco/opencode, provider/transform.ts Messages variants.
            if reasoning_effort not in ('none', 'high'):
                raise ValueError('Messages supports none or high (16000-token thinking budget).')
            messages_system = (
                f'{system}\n\nRequired JSON schema:\n'
                f'{json.dumps(_normalize_strict_schema(json_schema), ensure_ascii=False)}'
                if json_schema is not None else system
            )
            payload = {'model':model, 'system':messages_system,
                       'messages':[{'role':'user','content':content}],
                       'max_tokens':32768 if reasoning_effort == 'high' else 8192,
                       'thinking':{'type':'enabled','budget_tokens':16000}
                       if reasoning_effort == 'high' else {'type':'disabled'}}
        trace = current_trace()
        trace.snapshot('LLM-request', {'api_style':style,'payload':payload})
        headers = {'Content-Type':'application/json','User-Agent':'CreditAgreementParser/0.1'}
        if style == 'messages':
            headers.update({'x-api-key':key.get_secret_value(),'anthropic-version':'2023-06-01'})
        else:
            headers['Authorization'] = 'Bearer '+key.get_secret_value()
        request = urllib.request.Request(_resolve_endpoint_url(self.settings.base_url, style),
                  data=json.dumps(payload).encode(), headers=headers, method='POST')
        started = time.monotonic()
        try:
            with self.opener(request, timeout=self.timeout_seconds) as response:
                raw = json.load(response)
        except urllib.error.HTTPError as error:
            trace.event('llm_attempt', {'model':model,'api_style':style,'status':'failed',
                        'http_status':error.code,'latency_seconds':time.monotonic()-started,
                        'cost':{'kind':'unknown','amount':None}})
            # Never expose or persist an untrusted error body that may echo auth.
            raise LlmError(f'OpenCode HTTP {error.code}',retryable=error.code==429 or error.code>=500,
                           status=error.code) from None
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            trace.event('llm_attempt', {'model':model,'api_style':style,'status':'failed',
                        'error_type':type(error).__name__,'latency_seconds':time.monotonic()-started,
                        'cost':{'kind':'unknown','amount':None}})
            raise LlmError('OpenCode connection failure',retryable=True) from None
        except (ValueError, TypeError):
            trace.event('llm_attempt', {'model':model,'api_style':style,'status':'failed',
                        'error_type':'InvalidResponseJSON','latency_seconds':time.monotonic()-started,
                        'cost':{'kind':'unknown','amount':None}})
            raise LlmError('OpenCode returned invalid response JSON',retryable=True) from None
        if not isinstance(raw,dict) or not isinstance(raw.get('usage',{}),dict):
            trace.event('llm_attempt', {'model':model,'api_style':style,'status':'failed',
                        'error_type':'InvalidResponseEnvelope','latency_seconds':time.monotonic()-started,
                        'cost':{'kind':'unknown','amount':None}})
            raise LlmError('OpenCode returned invalid response envelope',retryable=True)
        trace.snapshot('LLM-response', visible_response(raw))
        usage = raw.get('usage') or {}
        if style == 'chat_completions':
            usage = {**usage,'input_tokens':usage.get('prompt_tokens',usage.get('input_tokens')),
                     'output_tokens':usage.get('completion_tokens',usage.get('output_tokens')),
                     'input_tokens_details':usage.get('prompt_tokens_details',{}),
                     'output_tokens_details':usage.get('completion_tokens_details',{})}
        elif style == 'messages':
            # Messages input_tokens excludes cache reads/writes. Our unified
            # total includes them; estimate_cost then charges each bucket once.
            inputs = [usage.get('input_tokens'), usage.get('cache_read_input_tokens', 0),
                      usage.get('cache_creation_input_tokens', 0)]
            usage = {**usage, 'input_tokens':sum(inputs)
                     if all(type(n) is int and n >= 0 for n in inputs) else None,
                     'input_tokens_details':{'cached_tokens':inputs[1],
                                             'cache_write_tokens':inputs[2]}}
        cost = estimate_cost(usage, self.pricing.get(model))
        # Only an explicit currency/amount object can mean reported cost. A
        # bare number has ambiguous units and is intentionally not interpreted.
        reported = raw.get('cost')
        if (isinstance(reported,dict) and isinstance(reported.get('amount'),(int,float))
            and not isinstance(reported['amount'],bool) and math.isfinite(reported['amount'])
            and reported['amount'] >= 0 and isinstance(reported.get('currency'),str)
            and reported['currency']):
            cost = {'kind':'reported','amount':reported['amount'],'currency':reported['currency']}
        latency = time.monotonic()-started
        trace.event('llm_attempt', {'model':raw.get('model',model),'api_style':style,'status':'received',
                                  'usage':usage,'cost':cost,'latency_seconds':latency})
        try:
            if style == 'responses':
                if raw.get('status') not in (None,'completed'):
                    raise LlmError('OpenCode response incomplete',retryable=True)
                text = ''.join(p.get('text','') for i in raw.get('output',[]) if i.get('type')=='message'
                               for p in i.get('content',[]) if p.get('type')=='output_text')
            elif style == 'chat_completions':
                choices = raw.get('choices') or []
                if not choices or choices[0].get('finish_reason') != 'stop':
                    raise LlmError('OpenCode chat response incomplete',retryable=True)
                text = choices[0].get('message',{}).get('content','')
            else:
                if raw.get('stop_reason') != 'end_turn':
                    raise LlmError('OpenCode messages response incomplete',retryable=True)
                text = ''.join(block.get('text','') for block in raw.get('content', [])
                               if block.get('type') == 'text')
        except (AttributeError,TypeError,KeyError,IndexError):
            # The paid attempt/usage was recorded above; do not count it twice.
            trace.event('llm_response_invalid', {'model':model,'api_style':style})
            raise LlmError('OpenCode response content malformed',retryable=True) from None
        if not isinstance(text, str) or not text:
            raise LlmError('OpenCode returned no text',retryable=True)
        return LlmResponse(text,raw.get('model') or 'unknown',style,usage,latency,cost,raw.get('id'))


def resolve_openrouter_model(model: str) -> str:
    """Resolve a canonical model ID or validated OpenRouter vendor/model slug."""
    if not isinstance(model, str) or not model or len(model) > 120 or '..' in model:
        raise ValueError('Unknown OpenRouter model: supply a mapped canonical model or vendor/model slug.')
    if model in OPENROUTER_MODEL_MAP:
        return OPENROUTER_MODEL_MAP[model]
    if '/' in model and OPENROUTER_SLUG_RE.fullmatch(model):
        return model
    raise ValueError('Unknown OpenRouter model: supply a mapped canonical model or vendor/model slug.')


def _openrouter_model_matches(returned: str | None, requested_wire: str, canonical: str) -> bool:
    """Reject silent substitution while allowing OpenRouter routing suffixes."""
    base_wire = requested_wire.split(':', 1)[0]
    return (isinstance(returned, str) and bool(returned.strip())
            and returned in (requested_wire, base_wire, canonical))


def _split_csv(value: str | None) -> list[str]:
    if value is None:
        return []
    return [part.strip() for part in value.split(',') if part.strip()]


class OpenRouterClient:
    """Shared OpenRouter transport implementing the same complete() contract."""

    def __init__(self, settings=None, *, opener=None, pricing=None, timeout_seconds=300,
                 max_output_tokens=32768):
        if (isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float))
            or not math.isfinite(timeout_seconds) or timeout_seconds <= 0):
            raise ValueError('timeout_seconds must be a positive finite number.')
        self.timeout_seconds = timeout_seconds
        if type(max_output_tokens) is not int or max_output_tokens <= 0:
            raise ValueError('max_output_tokens must be a positive integer.')
        self.max_output_tokens = max_output_tokens
        self.settings = settings or OpenRouterSettings()
        self.opener = opener or urllib.request.urlopen
        # Never inherit OpenCode list rates; prefer OpenRouter usage.cost or explicit overrides.
        self.pricing = {} if pricing is None else pricing

    @staticmethod
    def resolve_api_style_for_model(model: str) -> str | None:
        try:
            resolve_openrouter_model(model)
        except ValueError:
            return None
        return 'chat_completions'

    def resolve_api_style(self, model: str) -> str | None:
        return self.resolve_api_style_for_model(model)

    def _build_provider_preferences(self, wire_model: str) -> dict:
        prefs: dict = {'require_parameters': True}
        if self.settings.sort:
            prefs['sort'] = self.settings.sort
        if self.settings.quantizations is not None:
            quants = _split_csv(self.settings.quantizations)
            if quants:
                prefs['quantizations'] = quants
        elif wire_model.startswith('deepseek/'):
            # Match OpenCode's native FP8 precision for open-weight DeepSeek models.
            # Closed-weight models (openai/*, qwen/*, anthropic/*) use quantization='unknown'
            # on OpenRouter and would HTTP 404 if filtered by quantizations.
            prefs['quantizations'] = list(OPENROUTER_FP8_QUANTIZATIONS)
        if self.settings.data_collection:
            prefs['data_collection'] = self.settings.data_collection
        if self.settings.zdr:
            prefs['zdr'] = True
        order = _split_csv(self.settings.provider_order)
        if order:
            prefs['order'] = order
        ignore = _split_csv(self.settings.provider_ignore)
        if ignore:
            prefs['ignore'] = ignore
        return prefs

    @traced('LLM')
    def complete(self, system, evidence, *, model=None, reasoning_effort='medium',
                 api_style=None, json_schema=None, schema_name='structured_output',
                 debug=False, run_id=None, trace_root='tmp/runs'):
        model = model or self.settings.model or 'gpt-5.6-luna'
        wire_model = resolve_openrouter_model(model)
        style = api_style or 'chat_completions'
        if style != 'chat_completions':
            raise ValueError('OpenRouterClient supports chat_completions api_style.')
        if reasoning_effort not in ('none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max'):
            raise ValueError('Unsupported reasoning effort.')
        key = self.settings.api_key
        if key is None or not key.get_secret_value().strip():
            raise ValueError('OPENROUTER_API_KEY is required.')
        content = json.dumps(evidence, ensure_ascii=False)
        response_format = ({'type': 'json_schema', 'json_schema': {
                            'name': schema_name, 'strict': True,
                            'schema': _normalize_strict_schema(json_schema)}}
                           if json_schema is not None else {'type': 'json_object'})
        reasoning = ({'enabled': False} if reasoning_effort == 'none'
                     else {'effort': reasoning_effort, 'exclude': True})
        payload = {
            'model': wire_model,
            'messages': [{'role': 'system', 'content': system},
                         {'role': 'user', 'content': content}],
            'max_tokens': self.max_output_tokens,
            'response_format': response_format,
            'reasoning': reasoning,
            'usage': {'include': True},
            'provider': self._build_provider_preferences(wire_model),
        }
        trace = current_trace()
        trace.snapshot('LLM-request', {'api_style': style, 'gateway': 'openrouter',
                                       'canonical_model': model, 'payload': payload})
        headers = {
            'Content-Type': 'application/json',
            'User-Agent': 'CreditAgreementParser/0.1',
            'Authorization': 'Bearer ' + key.get_secret_value(),
        }
        if self.settings.app_url and self.settings.app_url.strip():
            headers['HTTP-Referer'] = self.settings.app_url.strip()
        if self.settings.app_name and self.settings.app_name.strip():
            headers['X-Title'] = self.settings.app_name.strip()
        url = str(self.settings.base_url).rstrip('/') + '/chat/completions'
        request = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                         headers=headers, method='POST')
        started = time.monotonic()
        try:
            with self.opener(request, timeout=self.timeout_seconds) as response:
                raw = json.load(response)
        except urllib.error.HTTPError as error:
            trace.event('llm_attempt', {'model': model, 'provider_model': wire_model,
                        'gateway': 'openrouter', 'api_style': style, 'status': 'failed',
                        'http_status': error.code, 'latency_seconds': time.monotonic() - started,
                        'cost': {'kind': 'unknown', 'amount': None}})
            raise LlmError(f'OpenRouter HTTP {error.code}',
                           retryable=error.code == 429 or error.code >= 500,
                           status=error.code) from None
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            trace.event('llm_attempt', {'model': model, 'provider_model': wire_model,
                        'gateway': 'openrouter', 'api_style': style, 'status': 'failed',
                        'error_type': type(error).__name__,
                        'latency_seconds': time.monotonic() - started,
                        'cost': {'kind': 'unknown', 'amount': None}})
            raise LlmError('OpenRouter connection failure', retryable=True) from None
        except (ValueError, TypeError):
            trace.event('llm_attempt', {'model': model, 'provider_model': wire_model,
                        'gateway': 'openrouter', 'api_style': style, 'status': 'failed',
                        'error_type': 'InvalidResponseJSON',
                        'latency_seconds': time.monotonic() - started,
                        'cost': {'kind': 'unknown', 'amount': None}})
            raise LlmError('OpenRouter returned invalid response JSON', retryable=True) from None
        if not isinstance(raw, dict) or not isinstance(raw.get('usage', {}), dict):
            trace.event('llm_attempt', {'model': model, 'provider_model': wire_model,
                        'gateway': 'openrouter', 'api_style': style, 'status': 'failed',
                        'error_type': 'InvalidResponseEnvelope',
                        'latency_seconds': time.monotonic() - started,
                        'cost': {'kind': 'unknown', 'amount': None}})
            raise LlmError('OpenRouter returned invalid response envelope', retryable=True)
        trace.snapshot('LLM-response', visible_response(raw))
        raw_usage = raw.get('usage') or {}
        usage = {
            **raw_usage,
            'input_tokens': raw_usage.get('prompt_tokens', raw_usage.get('input_tokens')),
            'output_tokens': raw_usage.get('completion_tokens', raw_usage.get('output_tokens')),
            'input_tokens_details': raw_usage.get('prompt_tokens_details') or {},
            'output_tokens_details': raw_usage.get('completion_tokens_details') or {},
        }
        cost = estimate_cost(usage, self.pricing.get(model) or self.pricing.get(wire_model))
        or_cost = raw_usage.get('cost')
        if (isinstance(or_cost, (int, float)) and not isinstance(or_cost, bool)
            and math.isfinite(or_cost) and or_cost >= 0):
            cost = {'kind': 'reported', 'amount': float(or_cost), 'currency': 'USD'}
        else:
            reported = raw.get('cost')
            if (isinstance(reported, dict) and isinstance(reported.get('amount'), (int, float))
                and not isinstance(reported['amount'], bool) and math.isfinite(reported['amount'])
                and reported['amount'] >= 0 and isinstance(reported.get('currency'), str)
                and reported['currency']):
                cost = {'kind': 'reported', 'amount': reported['amount'],
                        'currency': reported['currency']}
        latency = time.monotonic() - started
        trace.event('llm_attempt', {
            'model': model,
            'provider_model': raw.get('model'),
            'upstream_provider': raw.get('provider'),
            'gateway': 'openrouter',
            'api_style': style,
            'status': 'received',
            'usage': usage,
            'cost': cost,
            'latency_seconds': latency,
        })
        if raw.get('model') is not None and not _openrouter_model_matches(raw.get('model'), wire_model, model):
            raise LlmError('OpenRouter returned unexpected model', retryable=False)
        try:
            choices = raw.get('choices') or []
            if not choices or choices[0].get('finish_reason') != 'stop':
                raise LlmError('OpenRouter chat response incomplete', retryable=True)
            text = choices[0].get('message', {}).get('content', '')
        except (AttributeError, TypeError, KeyError, IndexError):
            trace.event('llm_response_invalid', {'model': model, 'api_style': style})
            raise LlmError('OpenRouter response content malformed', retryable=True) from None
        if not isinstance(text, str) or not text:
            raise LlmError('OpenRouter returned no text', retryable=True)
        return LlmResponse(text, model, style, usage, latency, cost, raw.get('id'))


def resolve_api_style(model: str, *, api_style: str | None = None, client=None,
                      provider: str | None = None) -> str | None:
    """Resolve the endpoint style for a model, respecting explicit clients and provider."""
    if api_style is not None:
        return api_style
    if client is not None:
        if hasattr(client, 'resolve_api_style'):
            return client.resolve_api_style(model)
        return MODEL_ROUTES.get(model)
    active = provider or LlmSettings().provider
    if active == LlmProvider.OPENROUTER:
        return OpenRouterClient.resolve_api_style_for_model(model)
    if active == LlmProvider.OPENCODE:
        return MODEL_ROUTES.get(model)
    raise ValueError(f'Unsupported LLM provider: {active!r}.')


def default_llm_client(*, provider: str | None = None, **kwargs):
    """Instantiate the configured shared LLM gateway client."""
    selected = provider or LlmSettings().provider
    if selected == LlmProvider.OPENCODE:
        return OpenCodeClient(**kwargs)
    if selected == LlmProvider.OPENROUTER:
        return OpenRouterClient(**kwargs)
    raise ValueError(f'Unsupported LLM provider: {selected!r}. Expected opencode or openrouter.')
