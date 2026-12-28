"""Offline unit and integration tests for OpenRouter gateway support."""
from __future__ import annotations

import io
import json
import time
import urllib.error

import pytest
from pydantic import SecretStr, ValidationError

from credit_agreement_extractor import (
    LlmError,
    OpenCodeClient,
    OpenRouterClient,
    __main__ as cli,
    default_llm_client,
    runner,
)
from credit_agreement_extractor.chunking import ChunkArtifact
from credit_agreement_extractor.config import (
    LlmProvider,
    LlmSettings,
    OpenRouterSettings,
)
from credit_agreement_extractor.definitions import build_definitions_index
from credit_agreement_extractor.extraction_specialist import CreditTermSpecialist
from credit_agreement_extractor.llm import (
    OPENROUTER_FP8_QUANTIZATIONS,
    OPENROUTER_MODEL_MAP,
    resolve_api_style,
    resolve_openrouter_model,
)
from credit_agreement_extractor.topic_map import build_topic_map
from credit_agreement_extractor.topic_reflection import reflect_topics
from credit_agreement_extractor.tracing import summarize_run
from credit_agreement_extractor.workbench import Workbench
from tests.chunk_fixtures import document as chunk_document


class _FakeHttpResponse:
    def __init__(self, data):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def read(self):
        return json.dumps(self.data).encode()


def _or_settings(**kwargs) -> OpenRouterSettings:
    defaults = dict(_env_file=None, api_key=SecretStr('or-test-key'))
    defaults.update(kwargs)
    return OpenRouterSettings(**defaults)


def _chat_ok(model: str, content: str = '{}', *, cost: float | None = 0.00125,
             provider: str = 'Morph', reasoning: str | None = None) -> dict:
    msg: dict = {'role': 'assistant', 'content': content}
    if reasoning is not None:
        msg['reasoning'] = reasoning
        msg['reasoning_content'] = reasoning
    usage: dict = {
        'prompt_tokens': 1000,
        'completion_tokens': 250,
        'total_tokens': 1250,
        'prompt_tokens_details': {'cached_tokens': 200},
        'completion_tokens_details': {'reasoning_tokens': 50},
    }
    if cost is not None:
        usage['cost'] = cost
    return {
        'id': 'gen-test-123',
        'model': model,
        'provider': provider,
        'choices': [{'finish_reason': 'stop', 'message': msg}],
        'usage': usage,
    }


def test_llm_and_openrouter_settings_defaults_and_validation(monkeypatch):
    monkeypatch.delenv('LLM_PROVIDER', raising=False)
    monkeypatch.delenv('OPENROUTER_API_KEY', raising=False)
    monkeypatch.delenv('OPENROUTER_MODEL', raising=False)
    monkeypatch.delenv('OPENROUTER_SORT', raising=False)
    monkeypatch.delenv('OPENROUTER_QUANTIZATIONS', raising=False)
    monkeypatch.delenv('OPENROUTER_DATA_COLLECTION', raising=False)
    monkeypatch.delenv('OPENROUTER_ZDR', raising=False)

    llm_cfg = LlmSettings(_env_file=None)
    assert llm_cfg.provider == LlmProvider.OPENCODE

    cfg = OpenRouterSettings(_env_file=None)
    assert cfg.api_key is None
    assert cfg.model is None
    assert str(cfg.base_url) == 'https://openrouter.ai/api/v1'
    assert cfg.sort == 'price'
    assert cfg.quantizations is None
    assert cfg.data_collection is None
    assert cfg.zdr is False

    with pytest.raises(ValueError, match='OPENROUTER_API_KEY, OPENROUTER_MODEL'):
        cfg.require_live_credentials()

    masked = OpenRouterSettings(_env_file=None, api_key='super-secret-or', model='deepseek-v4-pro')
    assert 'super-secret-or' not in repr(masked)

    # Blank sort/data_collection normalize to None; invalid values fail validation.
    blank = OpenRouterSettings(_env_file=None, sort='  ', data_collection='')
    assert blank.sort is None and blank.data_collection is None
    with pytest.raises(ValidationError):
        OpenRouterSettings(_env_file=None, sort='fastest')
    with pytest.raises(ValidationError):
        OpenRouterSettings(_env_file=None, data_collection='maybe')


@pytest.mark.parametrize('canonical,expected', [
    ('deepseek-v4.1-flash', 'deepseek/deepseek-v4.1-flash-1214'),
    ('deepseek-v4-pro', 'deepseek/deepseek-v4-pro-0813'),
    ('gpt-5.6-luna', 'openai/gpt-5.6-luna'),
    ('qwen3.8-flash', 'qwen/qwen3.8-flash'),
    ('anthropic/claude-sonnet-5.6', 'anthropic/claude-sonnet-5.6'),
    ('deepseek/deepseek-v4-pro:floor', 'deepseek/deepseek-v4-pro:floor'),
])
def test_openrouter_model_resolution_and_rejection(canonical, expected):
    assert resolve_openrouter_model(canonical) == expected


@pytest.mark.parametrize('bad', ['', 'invented', 'a/../b', 'bad slug/model', '/leading', 'trailing/'])
def test_openrouter_rejects_invalid_models(bad):
    with pytest.raises(ValueError, match='Unknown OpenRouter model'):
        resolve_openrouter_model(bad)


def test_openrouter_payload_headers_schema_and_routing_policy(tmp_path):
    captured = []

    def opener(request, timeout):
        body = json.loads(request.data)
        captured.append((request, timeout, body))
        return _FakeHttpResponse(_chat_ok(body['model']))

    client = OpenRouterClient(
        _or_settings(app_url='https://example.local/cap', app_name='CAP-Test'),
        opener=opener,
        timeout_seconds=180,
        max_output_tokens=16384,
    )
    schema = {
        'type': 'object',
        'properties': {'name': {'type': 'string', 'pattern': r'\S+'}},
    }
    res = client.complete(
        'sys', {'k': 'v'}, model='deepseek-v4.1-flash', reasoning_effort='medium',
        json_schema=schema, schema_name='probe', trace_root=tmp_path,
    )
    req, timeout, body = captured[-1]
    assert req.full_url == 'https://openrouter.ai/api/v1/chat/completions'
    assert req.get_header('Authorization') == 'Bearer or-test-key'
    assert req.get_header('Http-referer') == 'https://example.local/cap'
    assert req.get_header('X-title') == 'CAP-Test'
    assert timeout == 180
    assert body['model'] == 'deepseek/deepseek-v4.1-flash-1214'
    assert body['max_tokens'] == 16384
    assert body['reasoning'] == {'effort': 'medium', 'exclude': True}
    assert body['usage'] == {'include': True}
    assert body['provider'] == {
        'require_parameters': True,
        'sort': 'price',
        'quantizations': list(OPENROUTER_FP8_QUANTIZATIONS),
    }
    assert 'zdr' not in body['provider']
    assert 'data_collection' not in body['provider']
    wire_schema = body['response_format']['json_schema']['schema']
    assert wire_schema['additionalProperties'] is False
    assert wire_schema['required'] == ['name']
    assert 'pattern' not in wire_schema['properties']['name']
    # Canonical model returned to caller, not wire slug.
    assert res.model == 'deepseek-v4.1-flash'
    assert res.api_style == 'chat_completions'

    # Non-DeepSeek models must NOT send quantizations by default (avoids HTTP 404).
    for non_ds in ('gpt-5.6-luna', 'qwen3.8-flash', 'anthropic/claude-sonnet-5.6'):
        client.complete('sys', {}, model=non_ds, reasoning_effort='none', trace_root=tmp_path)
        body = captured[-1][2]
        assert body['reasoning'] == {'enabled': False}
        assert body['provider'] == {'require_parameters': True, 'sort': 'price'}
        assert 'quantizations' not in body['provider']


def test_openrouter_explicit_routing_overrides(tmp_path):
    bodies = []

    def opener(request, timeout):
        body = json.loads(request.data)
        bodies.append(body)
        return _FakeHttpResponse(_chat_ok(body['model']))

    # Empty string explicitly disables default DeepSeek quantization filter.
    c_no_quant = OpenRouterClient(_or_settings(quantizations=''), opener=opener)
    c_no_quant.complete('sys', {}, model='deepseek-v4-pro', trace_root=tmp_path)
    assert 'quantizations' not in bodies[-1]['provider']

    # Full custom policy overrides.
    c_custom = OpenRouterClient(
        _or_settings(
            sort='throughput',
            quantizations='fp8',
            zdr=True,
            data_collection='deny',
            provider_order='DeepInfra, Morph',
            provider_ignore='Baidu',
        ),
        opener=opener,
    )
    c_custom.complete('sys', {}, model='deepseek-v4-pro', trace_root=tmp_path)
    assert bodies[-1]['provider'] == {
        'require_parameters': True,
        'sort': 'throughput',
        'quantizations': ['fp8'],
        'data_collection': 'deny',
        'zdr': True,
        'order': ['DeepInfra', 'Morph'],
        'ignore': ['Baidu'],
    }


def test_openrouter_cost_reporting_unknown_fallback_and_reasoning_redaction(tmp_path):
    def opener_with_cost(request, timeout):
        body = json.loads(request.data)
        return _FakeHttpResponse(_chat_ok(
            body['model'], cost=0.0042, provider='DeepInfra', reasoning='SECRET-THOUGHT',
        ))

    client = OpenRouterClient(_or_settings(), opener=opener_with_cost)
    res = client.complete(
        'sys', {}, model='deepseek-v4-pro', debug=True, run_id='or-cost', trace_root=tmp_path,
    )
    assert res.cost == {'kind': 'reported', 'amount': 0.0042, 'currency': 'USD'}
    assert res.usage['input_tokens'] == 1000
    assert res.usage['output_tokens'] == 250
    assert res.usage['input_tokens_details'] == {'cached_tokens': 200}

    summary = summarize_run('or-cost', trace_root=tmp_path)
    assert summary['known_cost_by_currency']['USD'] == pytest.approx(0.0042)
    assert summary['cost_complete'] is True
    assert summary['by_model']['deepseek-v4-pro']['request_count'] == 1

    # Hidden reasoning must never be persisted to debug snapshots.
    logs = ''.join(p.read_text() for p in (tmp_path / 'or-cost').rglob('*.json*'))
    assert 'SECRET-THOUGHT' not in logs

    # Absent usage.cost stays unknown (never inherits OpenCode DEFAULT_PRICING).
    client_no_cost = OpenRouterClient(
        _or_settings(),
        opener=lambda req, timeout: _FakeHttpResponse(_chat_ok(json.loads(req.data)['model'], cost=None)),
    )
    res_unknown = client_no_cost.complete('sys', {}, model='deepseek-v4-pro', trace_root=tmp_path)
    assert res_unknown.cost == {'kind': 'unknown', 'amount': None}


@pytest.mark.parametrize('status,retryable', [(401, False), (402, False), (403, False), (404, False), (429, True), (500, True)])
def test_openrouter_http_errors_sanitized(status, retryable, tmp_path):
    def opener(request, timeout):
        raise urllib.error.HTTPError(request.full_url, status, 'SECRET-OR-KEY', {}, io.BytesIO(b'SECRET-OR-KEY'))

    client = OpenRouterClient(_or_settings(api_key=SecretStr('SECRET-OR-KEY')), opener=opener)
    with pytest.raises(LlmError) as exc:
        client.complete('sys', {}, model='deepseek-v4-pro', debug=True, trace_root=tmp_path)
    assert exc.value.retryable is retryable
    assert exc.value.status == status
    assert 'SECRET-OR-KEY' not in str(exc.value)
    assert 'SECRET-OR-KEY' not in ''.join(p.read_text() for p in tmp_path.rglob('*.json*'))


def test_openrouter_model_substitution_guard_logs_paid_usage_once(tmp_path):
    # Matching base slug when :floor suffix was requested is accepted.
    c_ok = OpenRouterClient(
        _or_settings(),
        opener=lambda req, timeout: _FakeHttpResponse(_chat_ok('deepseek/deepseek-v4-pro')),
    )
    res = c_ok.complete('sys', {}, model='deepseek/deepseek-v4-pro:floor', trace_root=tmp_path)
    assert res.model == 'deepseek/deepseek-v4-pro:floor'

    # Unrelated model returned by OpenRouter fails non-retryably AFTER logging paid attempt once.
    c_bad = OpenRouterClient(
        _or_settings(),
        opener=lambda req, timeout: _FakeHttpResponse(_chat_ok('openai/gpt-6-luna', cost=0.001)),
    )
    with pytest.raises(LlmError, match='unexpected model') as exc:
        c_bad.complete('sys', {}, model='deepseek-v4-pro', run_id='sub-guard', trace_root=tmp_path)
    assert exc.value.retryable is False
    events = [json.loads(line) for line in (tmp_path / 'sub-guard/events.jsonl').read_text().splitlines()]
    attempts = [e for e in events if e['event'] == 'llm_attempt']
    assert len(attempts) == 1
    assert attempts[0]['gateway'] == 'openrouter'
    assert attempts[0]['provider_model'] == 'openai/gpt-6-luna'
    assert attempts[0]['cost']['amount'] == pytest.approx(0.001)


def test_default_client_and_resolve_api_style_isolation(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv('LLM_PROVIDER', raising=False)
    assert isinstance(default_llm_client(), OpenCodeClient)
    assert isinstance(default_llm_client(provider='openrouter'), OpenRouterClient)
    with pytest.raises(ValueError, match='Unsupported LLM provider'):
        default_llm_client(provider='unknown')

    monkeypatch.setenv('LLM_PROVIDER', 'openrouter')
    assert isinstance(default_llm_client(), OpenRouterClient)
    assert resolve_api_style('gpt-5.6-luna') == 'chat_completions'
    assert resolve_api_style('anthropic/claude-sonnet-5.6') == 'chat_completions'
    # Explicit fake client without resolve_api_style must NOT read LLM_PROVIDER from env!
    assert resolve_api_style('gpt-5.6-luna', client=object()) == 'responses'
    # Explicit OpenRouterClient resolves mapped and raw slugs cleanly.
    or_client = OpenRouterClient(_or_settings())
    assert resolve_api_style('qwen3.8-flash', client=or_client) == 'chat_completions'
    assert resolve_api_style('anthropic/claude-sonnet-5.6', client=or_client) == 'chat_completions'


def test_stage_s2_s3_s4_integration_with_openrouter_client(tmp_path):
    doc = chunk_document('"Adjusted Term SOFR" means Term SOFR plus 0.10%. Borrower is Acme Corp. Facility is $10,000,000.')
    chunks_path = tmp_path / 'stage_b' / ('a' * 64) / 'document.chunks.json'
    chunks_path.parent.mkdir(parents=True)
    chunks_path.write_text(json.dumps(doc))
    chunks = ChunkArtifact('a' * 64, chunks_path.parent, chunks_path, 1, 'test-profile', False)

    calls = []

    def opener(request, timeout):
        body = json.loads(request.data)
        calls.append(body['model'])
        sname = body['response_format']['json_schema']['name']
        if sname == 'b2_passage_classifications':
            payload = {
                'classifications': [{
                    'chunk_id': 'chunk-000001',
                    'topics': [
                        {'topic': 'contract_definitions',
                         'groups': [{'evidence_item_ids': ['#/texts/0'], 'context_item_ids': []}]},
                        {'topic': 'parties_and_roles',
                         'groups': [{'evidence_item_ids': ['#/texts/0'], 'context_item_ids': []}]},
                        {'topic': 'facility_and_commitment_terms',
                         'groups': [{'evidence_item_ids': ['#/texts/0'], 'context_item_ids': []}]},
                    ],
                }],
            }
        elif sname == 'e1_defined_terms':
            payload = {
                'definitions': [{
                    'term': 'Adjusted Term SOFR',
                    'evidence_item_ids': ['#/texts/0'],
                }],
            }
        else:
            payload = {
                'parties': [{'party_id': 'acme', 'name': 'Acme Corp.', 'roles': ['borrower'],
                             'status': 'supported', 'evidence_item_ids': ['#/texts/0']}],
                'relationships': [],
                'facilities': [{'facility_id': 'fac-1', 'type': 'revolving',
                                'currency': 'USD',
                                'amount': {'kind': 'commitment', 'value': 10000000,
                                           'status': 'supported', 'evidence_item_ids': ['#/texts/0']},
                                'lender_commitments': [],
                                'evidence_item_ids': ['#/texts/0']}],
                'interest': [],
                'issues': [],
            }
        return _FakeHttpResponse(_chat_ok(body['model'], json.dumps(payload)))

    or_client = OpenRouterClient(_or_settings(), opener=opener)

    # S2.2 passes strict response.model == model and writes canonical checkpoint.
    classified = reflect_topics(chunks, client=or_client, trace_root=tmp_path / 'runs')
    assert classified.cached is False
    # Re-running reuses the canonical checkpoint with 0 new LLM calls.
    calls_before = len(calls)
    classified_cached = reflect_topics(chunks, client=or_client, trace_root=tmp_path / 'runs')
    assert classified_cached.cached is True
    assert len(calls) == calls_before

    topic_map = build_topic_map(chunks, classified, trace_root=tmp_path / 'runs')

    # S3.1 passes strict response.model == model and indexes definition cleanly.
    defs_art = build_definitions_index(topic_map, chunks, client=or_client, trace_root=tmp_path / 'runs')
    assert defs_art.definition_count == 1
    assert defs_art.cached is False

    # S4.2 specialist passes strict response.model == selected_model for canonical AND raw slug.
    def fake_retrieve():
        item = {'item_id': '#/texts/0', 'text': doc['chunks'][0]['content'],
                'original_text': doc['chunks'][0]['content'], 'pages': [1], 'heading_path': []}
        group = {'chunk_id': 'chunk-000001', 'evidence': [item], 'context': []}
        return {
            'source_sha256': 'a' * 64,
            'topics': {'parties_and_roles': [group], 'facility_and_commitment_terms': [group],
                       'interest_and_fees': []},
        }

    spec = CreditTermSpecialist()
    result_canonical, _, _, used_model, used_style = spec.run(
        fake_retrieve, client=or_client, model='deepseek-v4-pro', trace_root=tmp_path / 'runs',
    )
    assert used_model == 'deepseek-v4-pro'
    assert used_style == 'chat_completions'
    assert result_canonical['parties'][0]['name'] == 'Acme Corp.'

    result_raw, _, _, raw_model, _ = spec.run(
        fake_retrieve, client=or_client, model='anthropic/claude-sonnet-5.6',
        trace_root=tmp_path / 'runs',
    )
    assert raw_model == 'anthropic/claude-sonnet-5.6'
    assert result_raw['facilities'][0]['facility_id'] == 'fac-1'
    assert 'deepseek/deepseek-v4.1-flash-1214' in calls
    assert 'deepseek/deepseek-v4-pro-0813' in calls
    assert 'anthropic/claude-sonnet-5.6' in calls


def test_runner_cli_and_workbench_provider_wiring(tmp_path, monkeypatch):
    # CLI --provider forwards to runner.run_pipeline.
    captured = {}

    def fake_run(path, **kwargs):
        captured['kwargs'] = kwargs
        return {'status': 'completed'}

    monkeypatch.setattr(runner, 'run_pipeline', fake_run)
    assert cli.main(['doc.pdf', '--provider', 'openrouter']) == 0
    assert captured['kwargs']['provider'] == 'openrouter'

    # runner.run_pipeline(..., provider='openrouter') constructs OpenRouterClient once.
    stage_clients = []
    monkeypatch.setattr(runner, 'run_pipeline', runner.run_pipeline)
    from credit_agreement_extractor import runner as real_runner
    # Restore real_runner.run_pipeline by reloading attribute via monkeypatch undo:
    monkeypatch.undo()
    monkeypatch.setattr(runner, 'convert_document', lambda *a, **k: 'conv')
    monkeypatch.setattr(runner, 'build_chunks', lambda *a, **k: 'chunks')
    monkeypatch.setattr(runner, 'build_topic_map', lambda *a, **k: 'tmap')

    def capture_reflect(*a, **k):
        stage_clients.append(k['client'])
        return 'classified'

    def capture_extract(*a, **k):
        stage_clients.append(k['client'])
        return {'status': 'completed'}

    monkeypatch.setattr(runner, 'reflect_topics', capture_reflect)
    monkeypatch.setattr(runner, 'extract_credit_terms', capture_extract)
    runner.run_pipeline('doc.pdf', provider='openrouter', trace_root=tmp_path / 'runs')
    assert len(stage_clients) == 2
    assert isinstance(stage_clients[0], OpenRouterClient)
    assert stage_clients[0] is stage_clients[1]

    # Workbench accepts raw vendor/model slugs and qwen3.8-flash medium under LLM_PROVIDER=openrouter.
    corpus = tmp_path / 'raw_documents/pdf'
    corpus.mkdir(parents=True)
    (corpus / '011_credit_agreement.pdf').write_bytes(b'%PDF-1.4')
    monkeypatch.setenv('LLM_PROVIDER', 'openrouter')
    wb = Workbench(tmp_path, pipeline=lambda *a, **k: {})
    try:
        job = wb.start_job({
            'document_id': '011_credit_agreement.pdf',
            'model': 'anthropic/claude-sonnet-5.6',
            'classification_model': 'qwen3.8-flash',
            'classification_reasoning_effort': 'medium',
        })
        for _ in range(200):
            if wb.run_data(job['run_id'])['job']['status'] != 'running':
                break
            time.sleep(0.005)
        assert job['settings']['model'] == 'anthropic/claude-sonnet-5.6'
        assert job['settings']['classification_model'] == 'qwen3.8-flash'
        with pytest.raises(ValueError, match='Invalid model identifier'):
            wb.start_job({'document_id': '011_credit_agreement.pdf', 'model': 'bad/../slug'})
    finally:
        wb.close()
