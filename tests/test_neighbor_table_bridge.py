"""Canonical tables cross B2/B3 without altering the persisted B1 artifact."""
import copy
import hashlib
import json
from types import SimpleNamespace
import pytest
from test_topic_reflection import artifacts, FakeClient
from credit_agreement_extractor.topic_passages import canonical_table_context
from credit_agreement_extractor.topic_reflection import reflect_topics
from credit_agreement_extractor.topic_map import build_topic_map


def fixture(tmp_path):
    chunks=artifacts(tmp_path)
    doc=json.loads(chunks.chunks_json_path.read_text())
    # The last item of the first chunk is the next chunk's neighboring table.
    item=doc['chunks'][0]['items'][-1]; old_id=item['item_id']
    item.update(item_id='#/tables/0',text='',original_text='')
    doc['chunks'][0]['item_ids'][-1]='#/tables/0'
    doc['source_reading_order']=['#/tables/0' if i==old_id else i for i in doc['source_reading_order']]
    next_item={'item_id':'#/texts/1','text':'Interest is quarterly.',
               'original_text':'Interest is quarterly.','heading_path':[]}
    doc['source_reading_order'].append('#/texts/1')
    doc['chunks'].append({'chunk_id':'chunk-000002','item_ids':['#/texts/1'],
                         'items':[next_item],'content':'Interest is quarterly.'})
    table={'self_ref':'#/tables/0','data':{'num_rows':1,'num_cols':1,'table_cells':[
        {'text':'SOFR plus 3%','start_row_offset_idx':0,'end_row_offset_idx':1,
         'start_col_offset_idx':0,'end_col_offset_idx':1}],
        'grid':[[{'text':'SOFR plus 3%'}]]}}
    canonical=tmp_path/'document.docling.json'
    canonical.write_text(json.dumps({'tables':[table]}))
    doc['inputs']={'docling_json_sha256':hashlib.sha256(canonical.read_bytes()).hexdigest()}
    chunks.chunks_json_path.write_text(json.dumps(doc))
    conversion=SimpleNamespace(source_sha256=chunks.source_sha256,docling_json_path=canonical)
    return chunks,conversion,doc


def test_missing_or_mismatched_conversion_fails_before_paid_calls(tmp_path):
    chunks,conversion,doc=fixture(tmp_path); client=FakeClient()
    with pytest.raises(ValueError,match='Neighbor table requires'):
        reflect_topics(chunks,client=client,trace_root=tmp_path/'runs')
    wrong=copy.copy(conversion); wrong.source_sha256='z'*64
    with pytest.raises(ValueError,match='different source'): canonical_table_context(doc,wrong)
    conversion.docling_json_path.write_text('{}')
    with pytest.raises(ValueError,match='canonical hash'):
        reflect_topics(chunks,conversion=conversion,client=client,trace_root=tmp_path/'runs')
    assert not client.calls


def test_classification_map_and_checkpoint_preserve_original_b1(tmp_path):
    chunks,conversion,doc=fixture(tmp_path); original=chunks.chunks_json_path.read_bytes()
    client=FakeClient()
    classified=reflect_topics(chunks,conversion=conversion,client=client,trace_root=tmp_path/'runs')
    saved=json.loads(classified.classifications_json_path.read_text())
    assert saved['profile']['neighbor_table_canonical_sha256']==doc['inputs']['docling_json_sha256']
    assert any(i['text']=='SOFR plus 3%' for packet in client.calls[0][0]['chunks'] for i in packet['neighbor_items'])
    with pytest.raises(ValueError,match='conversion input'):
        build_topic_map(chunks,classified,trace_root=tmp_path/'runs')
    mapped=build_topic_map(chunks,classified,conversion=conversion,trace_root=tmp_path/'runs')
    assert mapped.topic_map_json_path.exists()
    reflect_topics(chunks,conversion=conversion,client=client,trace_root=tmp_path/'runs')
    assert len(client.calls)==1 and chunks.chunks_json_path.read_bytes()==original
