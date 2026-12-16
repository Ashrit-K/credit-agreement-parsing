"""The experimental classifier must never collapse multi-label evidence."""
import io
import json
import math
import pytest
from pydantic import SecretStr
from credit_agreement_extractor.config import OpenCodeSettings
from credit_agreement_extractor.tracing import summarize_run


def contract():
    from evaluations.jev_benchmark import make_payload, decode_answers
    return make_payload, decode_answers


def test_payload_targets_one_passage_and_uses_all_topics():
    from credit_agreement_extractor.topic_taxonomy import TOPIC_DEFINITIONS
    make, _ = contract()
    payload = make({'item_id':'#/texts/0','text':'Interest is payable quarterly.'}, {'items':[]})
    assert payload['model'] == 'jev-1.13'
    assert payload['state']['target']['item_id'] == '#/texts/0'
    assert set(payload['questions']) == set(TOPIC_DEFINITIONS)
    assert all(q['type'] == 'noul' and '#/texts/0' in q['instructions']
               for q in payload['questions'].values())
    assert 'reasoning' not in payload


def answer(payload):
    return {'model':'jev-1.13','answers':{
        topic:{'type':'noul','noul':0.1} for topic in payload['questions']},
        'usage':{'input_tokens':100,'output_tokens':0}}


def test_multiple_labels_and_subtopic_parent_are_preserved():
    make, decode = contract()
    payload = make({'item_id':'a','text':'x'}, {})
    raw = answer(payload)
    raw['answers']['parties_and_roles']['noul'] = 0.5
    raw['answers']['interest_and_fees.pik_toggle']['noul'] = 0.8
    result = decode(raw, payload)
    assert set(result['topics']) == {'parties_and_roles','interest_and_fees',
                                   'interest_and_fees.pik_toggle'}
    assert result['probabilities']['interest_and_fees'] == 0.1


@pytest.mark.parametrize('bad', [-0.1, 1.1, True, math.nan, '0.9'])
def test_invalid_probabilities_are_rejected(bad):
    make, decode = contract()
    payload = make({'item_id':'a','text':'x'}, {})
    raw = answer(payload)
    raw['answers']['parties_and_roles']['noul'] = bad
    with pytest.raises(ValueError): decode(raw, payload)


def test_missing_extra_or_wrong_model_answers_are_rejected():
    make, decode = contract()
    payload = make({'item_id':'a','text':'x'}, {})
    for mutation in ('missing','extra','model'):
        raw = answer(payload)
        if mutation == 'missing': raw['answers'].pop('parties_and_roles')
        elif mutation == 'extra': raw['answers']['invented'] = {'type':'noul','noul':0.2}
        else: raw['model'] = 'another-model'
        with pytest.raises(ValueError): decode(raw, payload)


def test_transport_logs_usage_without_credentials(tmp_path):
    from evaluations.jev_benchmark import SystemOneClient
    make, _ = contract()
    payload = make({'item_id':'a','text':'x'}, {})
    def opener(request, timeout):
        assert request.full_url == 'https://opencode.ai/zen/v1/systemone'
        assert json.loads(request.data) == payload
        assert timeout == 60
        return io.StringIO(json.dumps(answer(payload)))
    client = SystemOneClient(settings=OpenCodeSettings(_env_file=None,api_key=SecretStr('test-secret')),
                             opener=opener)
    result = client.evaluate(payload,debug=True,run_id='test',trace_root=tmp_path)
    assert result['topics'] == []
    summary = summarize_run('test',trace_root=tmp_path)
    assert summary['input_tokens'] == 100
    assert summary['known_cost_by_currency']['USD'] == pytest.approx(0.0000042)
    assert all('test-secret' not in p.read_text() for p in tmp_path.rglob('*') if p.is_file())


def test_runner_passes_explicit_trace_settings_to_decorator():
    from evaluations.jev_benchmark import submit_classification
    class Pool:
        def submit(self, function, payload, **kwargs): return kwargs
    options = submit_classification(Pool(),lambda:None,{'example':'source only'},
                                    run_id='test',trace_root='traces')
    assert options == {'debug':True,'run_id':'test','trace_root':'traces'}
