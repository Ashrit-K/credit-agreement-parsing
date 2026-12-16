"""Replay saved visible outputs against their exact request scope; no calls."""
import argparse
import json
from collections import Counter
from pathlib import Path
from credit_agreement_extractor.topic_passages import validate_passage_classifications
from credit_agreement_extractor.tracing import atomic_json


def diagnose(root):
    rows=[]
    for docdir in (root/'documents').iterdir():
        debug=root/'traces'/('golden-e2e-'+docdir.name)/'debug'
        outputs={}
        requests={}
        for p in debug.glob('C-output-*.json'):
            d=json.loads(p.read_text());outputs[d['_trace']['span_id']]=d
        for p in debug.glob('C-request-*.json'):
            d=json.loads(p.read_text());requests[d['_trace']['span_id']]=d
        source=json.loads(next((root/'source-artifacts'/docdir.name).rglob('document.chunks.json')).read_text())
        for p in debug.glob('B2-validation-error-*.json'):
            error=json.loads(p.read_text());attempt_id=error.get('attempt_id')
            request=next((r for r in requests.values() if r['_trace'].get('attempt_id')==attempt_id),None)
            if request is None: continue
            span=request['_trace']['span_id'];output=outputs.get(span)
            if output is None: continue
            payload=request['payload'];body=json.loads(payload['input'] if request['api_style']=='responses'
                else payload['messages'][-1]['content'])
            try:
                answer=json.loads(output['text'])
                validate_passage_classifications(answer,source,body['chunks'])
                reason='Validation replay passed; inspect later-stage diagnostics.'
            except (ValueError,KeyError,TypeError) as failure:
                reason=str(failure)[:1000]
            rows.append({'document_id':docdir.name,'attempt_id':attempt_id,'span_id':span,
                         'error_type':error['error_type'],'reproduced_error':reason})
    result={'model_calls':0,'failures_replayed':len(rows),'rows':rows,
        'error_counts':dict(Counter(r['reproduced_error'] for r in rows))}
    atomic_json(root/'offline-evaluation/failure-replay.json',result)
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('root',type=Path)
    d=diagnose(parser.parse_args().root.resolve())
    print(json.dumps({'failures_replayed':d['failures_replayed'],'error_counts':d['error_counts']},indent=2))
