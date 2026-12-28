"""Exercise real A/B/D boundaries through the controller without paid inference."""
import json
import time
import pytest

from credit_agreement_extractor.workbench import Workbench
from credit_agreement_extractor.llm import LlmResponse, MODEL_ROUTES


@pytest.mark.parametrize('use_hierarchy', [True, False])
def test_real_fresh_chain_bypasses_a_and_b_checkpoints_without_overwriting(tmp_path, monkeypatch, use_hierarchy):
    from credit_agreement_extractor import runner
    from credit_agreement_extractor.conversion import convert_document
    from test_conversion import RecordingConverter
    from test_optional_hierarchy import OfflineClient
    source = tmp_path/'public.pdf'
    source.write_bytes(b'%PDF-1.4 public source')
    converted = []
    class Converter(RecordingConverter):
        def convert(self, path):
            converted.append(path)
            return super().convert(path)
    monkeypatch.setattr(runner, 'convert_document', lambda path, **kw:
                        convert_document(path, converter=Converter(), **kw))
    class Client:
        classifications = 0
        extractions = 0
        def complete(self, system, request, **options):
            if 'chunks' in request:
                self.classifications += 1
                return OfflineClient().complete(system, request, **options)
            self.extractions += 1
            payload = {'parties':[], 'relationships':[], 'facilities':[], 'interest':[], 'issues':[]}
            return LlmResponse(json.dumps(payload), options['model'], MODEL_ROUTES[options['model']], {}, 0, {})
    client = Client()
    generated = tmp_path/'generated'
    def run(reuse_cache):
        return runner.run_pipeline(source, client=client, use_hierarchy=use_hierarchy,
            reuse_cache=reuse_cache, generated_root=generated,
            run_id='restart', trace_root=tmp_path/'runs')
    run(True)
    old_files = {p:p.read_bytes() for folder in ('converted', 'stage_b')
                 for p in (generated/folder).rglob('*') if p.is_file()}
    run(True)
    assert len(converted) == 1 and client.classifications == 1
    run(False)
    assert len(converted) == 2 and client.classifications == 2
    assert all(p.read_bytes() == content for p, content in old_files.items())
    assert list((generated/'executions').glob('execution-*/converted/**/document.docling.json'))
    assert list((generated/'executions').glob('execution-*/stage_b/**/document.topic-passage-map.json'))
    assert list((generated/'executions').glob('execution-*/stage_d/**/document.extraction.json'))
    assert source.read_bytes() == b'%PDF-1.4 public source'


def test_real_stage_chain_from_controller_to_readable_result(tmp_path, monkeypatch):
    from credit_agreement_extractor import runner
    from credit_agreement_extractor.conversion import convert_document
    from test_conversion import RecordingConverter
    from test_optional_hierarchy import OfflineClient
    corpus=tmp_path/'raw_documents/pdf'
    corpus.mkdir(parents=True)
    source=corpus/'offline-test.pdf'
    original=b'%PDF-1.4 public offline test'
    source.write_bytes(original)
    monkeypatch.setattr(runner,'convert_document',lambda path,**kw:
                        convert_document(path,converter=RecordingConverter(),**kw))
    class CombinedOfflineClient:
        def complete(self, system, request, **options):
            if 'chunks' in request:
                return OfflineClient().complete(system,request,**options)
            payload={'parties':[{'party_id':'p1','name':'Example Borrower, LLC',
                'roles':['borrower'],'status':'supported','evidence_item_ids':['#/texts/1']}],
                'relationships':[],'facilities':[],'interest':[],
                'issues':['Offline plumbing test; not an extraction accuracy evaluation.']}
            return LlmResponse(json.dumps(payload),options['model'],MODEL_ROUTES[options['model']],{},0,{})
    def pipeline(path,**options):
        return runner.run_pipeline(path,client=CombinedOfflineClient(),**options)
    with_owner=Workbench(tmp_path,pipeline=pipeline)
    job=with_owner.start_job({'document_id':source.name})
    for _ in range(300):
        data=with_owner.run_data(job['run_id'])
        if data['job']['status']!='running':
            break
        time.sleep(.01)
    assert data['job']['status']=='completed',data['job']
    assert {'S1.1','S1.8','S1.11','S2.1','S2.2','S2.3','S2.4','S2.5','S4.1','S4.2','S4.3','S4.4'} <= {
        event.get('stage') for event in data['events']}
    assert data['result']['source_evidence']['#/texts/1']['text']
    assert data['result']['parties'][0]['name']=='Example Borrower, LLC'
    assert source.read_bytes()==original
    assert 'Example Borrower' in with_owner.review(job['run_id'])
    with_owner.close()
