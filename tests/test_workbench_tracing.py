import gzip
import json

import pytest

from credit_agreement_extractor import tracing
from credit_agreement_extractor.conversion import convert_document, InvalidDocumentInputError
from test_conversion import RecordingConverter, FailingConverter, FakeDoclingDocument


def events(root, run):
    return [json.loads(line) for line in (root/run/'events.jsonl').read_text().splitlines()]


def starts(rows):
    return [row['stage'] for row in rows if row['event'] == 'stage_started']


def test_step_is_noop_without_trace_and_restores_nested_failure(tmp_path):
    assert hasattr(tracing, 'trace_step')
    with tracing.trace_step('unused') as record:
        record({'answer': 1})

    @tracing.traced('parent')
    def operation(**kwargs):
        with tracing.trace_step('child', {'api_key': 'secret'}) as record:
            record({'answer': 1})
            with pytest.raises(ValueError):
                with tracing.trace_step('failed'):
                    raise ValueError('sensitive')
            tracing.current_trace().event('restored')
        tracing.current_trace().event('parent_restored')

    operation(debug=True, run_id='nested', trace_root=tmp_path)
    rows = events(tmp_path, 'nested')
    by_stage = {r['stage']: r for r in rows if r['event']=='stage_started'}
    assert by_stage['child']['parent_span_id'] == by_stage['parent']['span_id']
    assert by_stage['failed']['parent_span_id'] == by_stage['child']['span_id']
    assert next(r for r in rows if r['event']=='restored')['span_id'] == by_stage['child']['span_id']
    assert next(r for r in rows if r['event']=='parent_restored')['span_id'] == by_stage['parent']['span_id']
    assert next(r for r in rows if r['event']=='stage_finished' and r['stage']=='failed')['status']=='failed'
    assert 'sensitive' not in (tmp_path/'nested'/'events.jsonl').read_text()


@pytest.mark.parametrize('suffix,compressed,setup', [('.pdf', False, 'S1.5'), ('.htm', False, 'S1.6'), ('.htm', True, 'S1.6')])
def test_conversion_records_only_actual_paths_and_full_debug_evidence(tmp_path, suffix, compressed, setup):
    source = tmp_path/('source'+suffix)
    content = b'<html>agreement</html>' if suffix=='.htm' else b'%PDF source'
    original_bytes = gzip.compress(content) if compressed else content
    source.write_bytes(original_bytes)
    artifact = convert_document(source, tmp_path/'converted', converter=RecordingConverter(),
                                debug=True, run_id='fresh', trace_root=tmp_path/'runs')
    rows = events(tmp_path/'runs', 'fresh')
    assert starts(rows)==['S1','S1.1','S1.2','S1.3','S1.4',setup]+(['S1.7'] if compressed else [])+['S1.8','S1.9','S1.10','S1.11']
    captured = [(p.name,json.loads(p.read_text())) for p in (tmp_path/'runs/fresh/debug').glob('*.json')]
    s1_8 = next(value for name,value in captured if name.startswith('S1.8-output-'))
    assert s1_8['canonical'] == FakeDoclingDocument().export_to_dict()
    assert s1_8['markdown'].startswith('# Credit Agreement')
    s1_11 = next(value for name,value in captured if name.startswith('S1.11-output-artifacts-'))
    assert s1_11['docling_json_path'] == FakeDoclingDocument().export_to_dict()
    assert s1_11['manifest_path']['source']['sha256']==artifact.source_sha256
    assert source.read_bytes()==original_bytes


def test_cache_trace_captures_cached_return_without_replaying_conversion(tmp_path):
    source=tmp_path/'source.pdf'; source.write_bytes(b'%PDF source')
    first=convert_document(source,tmp_path/'converted',converter=RecordingConverter(),trace_root=tmp_path/'runs')
    before={p:p.stat().st_mtime_ns for p in first.output_directory.iterdir()}
    artifact=convert_document(source,tmp_path/'converted',converter=FailingConverter(),debug=True,run_id='cached',trace_root=tmp_path/'runs')
    assert starts(events(tmp_path/'runs','cached'))==['S1','S1.1','S1.2','S1.3','S1.3a']
    assert artifact.cached
    assert before=={p:p.stat().st_mtime_ns for p in before}
    outputs=list((tmp_path/'runs/cached/debug').glob('S1.3a-output-*.json'))
    assert any(json.loads(p.read_text()).get('cached') is True for p in outputs)


def test_disabled_hierarchy_is_explicit_skip_and_invalid_input_fails_a1(tmp_path):
    source=tmp_path/'source.pdf'; source.write_bytes(b'%PDF source')
    convert_document(source,tmp_path/'converted',converter=RecordingConverter(),use_hierarchy=False,run_id='off',trace_root=tmp_path/'runs')
    rows=events(tmp_path/'runs','off')
    assert 'S1.10' not in starts(rows)
    assert any(r['event']=='stage_skipped' and r['stage']=='S1.10' for r in rows)
    with pytest.raises(InvalidDocumentInputError):
        convert_document(tmp_path/'missing.pdf',run_id='invalid',trace_root=tmp_path/'runs')
    rows=events(tmp_path/'runs','invalid')
    assert starts(rows)==['S1','S1.1']
    assert next(r for r in rows if r['event']=='stage_finished' and r['stage']=='S1.1')['status']=='failed'


def test_converter_failure_is_at_a8_without_later_stages(tmp_path):
    source=tmp_path/'source.pdf'; source.write_bytes(b'%PDF source')
    with pytest.raises(AssertionError):
        convert_document(source,tmp_path/'converted',converter=FailingConverter(),run_id='failed',trace_root=tmp_path/'runs')
    rows=events(tmp_path/'runs','failed')
    assert starts(rows)==['S1','S1.1','S1.2','S1.3','S1.4','S1.5','S1.8']
    assert next(r for r in rows if r['event']=='stage_finished' and r['stage']=='S1.8')['status']=='failed'


def test_debug_does_not_read_incomplete_cache_before_cache_validation(tmp_path):
    source=tmp_path/'source.pdf'; source.write_bytes(b'%PDF source')
    first=convert_document(source,tmp_path/'converted',converter=RecordingConverter(),trace_root=tmp_path/'runs')
    first.hierarchy_json_path.write_text('{')
    replacement=RecordingConverter()
    result=convert_document(source,tmp_path/'converted',converter=replacement,debug=True,run_id='repair',trace_root=tmp_path/'runs')
    assert not result.cached
    assert replacement.received_paths==[source]


def test_cache_decision_closes_skipped_paths_after_cached_return(tmp_path):
    source=tmp_path/'source.pdf'; source.write_bytes(b'%PDF source')
    convert_document(source,tmp_path/'converted',converter=RecordingConverter(),trace_root=tmp_path/'runs')
    convert_document(source,tmp_path/'converted',converter=FailingConverter(),run_id='cached-state',trace_root=tmp_path/'runs')
    rows=events(tmp_path/'runs','cached-state')
    hit=next(r for r in rows if r['event']=='cache_hit' and r['stage']=='S1.3a')
    finished=next(r for r in rows if r['event']=='stage_finished' and r['stage']=='S1.3a')
    assert rows.index(hit)>rows.index(finished)
    assert hit['span_id']!=finished['span_id']
    assert {r['stage'] for r in rows if r['event']=='stage_skipped' and r['reason']=='cache_hit'}=={'S1.4','S1.5','S1.6','S1.7','S1.8','S1.9','S1.10','S1.11'}


def test_fresh_plain_pdf_decisions_and_a9_output_are_recorded(tmp_path):
    source=tmp_path/'source.pdf'; source.write_bytes(b'%PDF source')
    artifact=convert_document(source,tmp_path/'converted',converter=RecordingConverter(),debug=True,run_id='decisions',trace_root=tmp_path/'runs')
    rows=events(tmp_path/'runs','decisions')
    skipped={r['stage']:r for r in rows if r['event']=='stage_skipped'}
    assert set(skipped)=={'S1.3a','S1.6','S1.7'}
    assert skipped['S1.3a']['reason']=='cache_miss'
    assert skipped['S1.6']['reason']=='unselected_format'
    assert skipped['S1.7']['reason']=='not_gzip_html'
    output=json.loads(next((tmp_path/'runs/decisions/debug').glob('S1.9-output-*.json')).read_text())
    assert output['canonical']==json.loads(artifact.docling_json_path.read_text())
    assert output['markdown']==artifact.markdown_path.read_text()
