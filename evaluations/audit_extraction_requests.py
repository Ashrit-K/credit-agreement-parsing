"""Reconstruct every saved request from source packets, never from references."""
import argparse
import json
from pathlib import Path
from types import SimpleNamespace
from credit_agreement_extractor.topic_passages import build_passage_packets, canonical_table_context
from credit_agreement_extractor.topic_taxonomy import VOCABULARY, TOPIC_DEFINITIONS
from credit_agreement_extractor.extraction_models import CreditTerms
from credit_agreement_extractor.tracing import atomic_json


def audit(root):
    manifest=json.loads((root/'inputs.json').read_text())
    checked=[]
    for doc in manifest['documents']:
        source=root/'source-artifacts'/doc['id']
        chunk=json.loads(next(source.rglob('document.chunks.json')).read_text())
        conversion=SimpleNamespace(source_sha256=doc['source_sha256'],
            docling_json_path=next(source.rglob('document.docling.json')))
        tables,_=canonical_table_context(chunk,conversion)
        packets={p['chunk_id']:p for p in build_passage_packets(chunk,table_texts=tables)}
        evidence_paths=list(source.rglob('document.evidence.json'))
        debug=root/'traces'/('golden-e2e-'+doc['id'])/'debug'
        for path in debug.glob('C-request*.json'):
            saved=json.loads(path.read_text());payload=saved['payload'];trace=saved['_trace']
            body=json.loads(payload['input'] if saved['api_style']=='responses'
                            else payload['messages'][-1]['content'])
            if str(trace.get('batch_id','')).startswith('batch-'):
                assert set(body)=={'taxonomy','topic_definitions','chunks'}
                assert body['taxonomy']==list(VOCABULARY)
                assert body['topic_definitions']==dict(TOPIC_DEFINITIONS)
                assert body['chunks'] and all(p==packets[p['chunk_id']] for p in body['chunks'])
                stage='B2';model=manifest['classification_model']
            else:
                assert set(body)=={'evidence','output_schema'}
                assert body['output_schema']==CreditTerms.model_json_schema()
                assert any(body['evidence']==json.loads(p.read_text()) for p in evidence_paths)
                stage='D2';model=manifest['extraction_model']
            assert payload['model']==model
            checked.append({'document':doc['id'],'stage':stage,'attempt_id':trace.get('attempt_id'),
                            'span_id':trace['span_id'],'request':str(path)})
    assert len({r['span_id'] for r in checked})==len(checked)
    result={'status':'passed','requests_checked':len(checked),
            'method':'Exact equality to reconstructed source packets/shared taxonomy or persisted evidence/schema.',
            'reference_files_read':False,'checked_requests':checked}
    atomic_json(root/'offline-evaluation/request-boundary-audit.json',result)
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('root',type=Path)
    result=audit(parser.parse_args().root.resolve())
    print(json.dumps({'status':result['status'],'requests_checked':result['requests_checked']}))
