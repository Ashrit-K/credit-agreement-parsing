"""Offline shell contract and JavaScript syntax; browser QA checks interactions."""
from pathlib import Path
import re
import shutil
import subprocess
import credit_agreement_extractor


def test_shell_has_actual_run_controls_and_no_inline_source_execution():
    path = Path(credit_agreement_extractor.__file__).with_name('workbench.html')
    assert path.exists(), 'The real pipeline workbench shell is missing'
    html = path.read_text()
    for identifier in ('document-select', 'provider', 'classification-model', 'extraction-model',
                       'model-presets', 'classification-effort', 'extraction-effort', 'debug', 'start',
                       'run-select', 'rail', 'inspector', 'source-pdf', 'reuse-cache'):
        assert f'id="{identifier}"' in html
    assert '/api/runs' in html and '/snapshots/' in html
    assert 'innerHTML' not in html
    assert 'Illustrative preview' not in html
    assert 'epoch' in html  # stale run-switch responses are guarded
    assert "reuse_cache:$('reuse-cache').checked" in html
    assert "provider:$('provider').value" in html
    assert 'Billed: ' in html and 'Upstream: ' in html and 'Gateway: ' in html


def test_shell_script_parses_in_node():
    path = Path(credit_agreement_extractor.__file__).with_name('workbench.html')
    assert path.exists(), 'The real pipeline workbench shell is missing'
    node = shutil.which('node')
    if not node:
        return
    script = re.findall(r'<script>(.*?)</script>', path.read_text(), re.S)[0]
    result = subprocess.run([node, '--check'], input=script, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr


def test_shell_omits_slogans_and_repeated_caveats():
    html = Path(credit_agreement_extractor.__file__).with_name('workbench.html').read_text()
    for text in ('Local · one document at a time',
                 'Run a document. Follow the evidence.',
                 'Cache hits skip conversion, not replay it.',
                 'Actual pipeline events and artifacts only.',
                 'Estimates are not bills;',
                 'Validated structured output. Source citations are record-level;',
                 'Reused read-only reviewer. This view loads the actual saved artifacts'):
        assert text not in html
    # Keep meaningful operational information, not a promotional explainer.
    assert 'Run pipeline · uses API' in html
    assert 'role="alert"' in html
    assert 'inspect-status' in html


def test_history_layout_and_live_event_revision_are_explicit():
    node = shutil.which('node')
    if not node:
        return
    path = Path(credit_agreement_extractor.__file__).with_name('workbench.html')
    script=path.read_text()
    functions=[]
    for name in ('historicalLayout', 'inspectorRevision'):
        matches=re.findall(r'^function '+name+r'\(.*$',script,re.M)
        assert matches, f'{name} is required to avoid stale/mislabelled trace views'
        functions.append(matches[0])
    program='\n'.join(functions)+'''\n
    if(!historicalLayout({status:'historical',pipeline_layout:null}))throw Error('old layout');
    if(historicalLayout({status:'historical',pipeline_layout:'stage-b-v2'}))throw Error('new layout');
    if(historicalLayout({status:'running'}))throw Error('current job');
    const a={events:[],snapshots:[],job:{status:'running'}};
    const b={events:[{stage:'S2.2',event:'batch_attempt'}],snapshots:[],job:{status:'running'}};
    const c={events:[{stage:'B2',event:'batch_attempt'}],snapshots:[],job:{status:'running'}};
    if(inspectorRevision(a,'run','S2.2','events')===inspectorRevision(b,'run','S2.2','events'))throw Error('stale events');
    if(inspectorRevision(a,'run','B2','events')===inspectorRevision(c,'run','B2','events'))throw Error('stale legacy events');
    '''
    result=subprocess.run([node,'-'],input=program,text=True,capture_output=True)
    assert result.returncode==0,result.stderr


def test_embedded_json_and_collapsible_tree_controls_work_in_node():
    node = shutil.which('node')
    if not node:
        return
    html = Path(credit_agreement_extractor.__file__).with_name('workbench.html').read_text()
    script = re.findall(r'<script>(.*?)</script>', html, re.S)[0]
    fn_extract = re.search(r'^function extractEmbeddedJson\(.*$', script, re.M).group(0)
    fn_pair = re.search(r'^function pairClientExchangesFromEntries\(.*$', script, re.M).group(0)
    fn_node = re.search(r'^const node=.*$', script, re.M).group(0)
    fn_raw = re.search(r'^function prettyRaw\(.*$', script, re.M).group(0)
    fn_tree = re.search(r'^function jsonTree\(.*?^function pretty\(', script, re.S | re.M).group(0).rsplit('\nfunction pretty(', 1)[0]
    program = '\n'.join([
        r'''
class Elem {
  constructor(tag){this.tag=tag;this.className='';this.textContent='';this.children=[];this.attrs={};this.listeners={};this.hidden=false}
  append(...xs){for(const x of xs)this.children.push(x)}
  replaceChildren(...xs){this.children=xs}
  setAttribute(k,v){this.attrs[k]=String(v)}
  getAttribute(k){return this.attrs[k]??null}
  addEventListener(ev,fn){(this.listeners[ev]=this.listeners[ev]||[]).push(fn)}
  querySelectorAll(sel){
    const out=[];
    const match=(el,s)=>{
      if(s==='.jt-node'||s===':scope > .jt-node')return el.className.split(/\s+/).includes('jt-node');
      return false;
    };
    const walk=(el,direct)=>{
      for(const c of el.children||[]){
        if(!c||typeof c!=='object'||!c.tag)continue;
        if(sel.startsWith(':scope > ')){
          if(match(c,sel))out.push(c);
        }else{
          if(match(c,sel))out.push(c);
          walk(c,false);
        }
      }
    };
    walk(this,true);return out;
  }
}
const document={createElement:t=>new Elem(t),createTextNode:t=>({textContent:t})};
const navigator={clipboard:{async writeText(){}}};
''',
        fn_node,
        fn_raw,
        fn_extract,
        fn_pair,
        fn_tree,
        r'''
const parsed=extractEmbeddedJson({response:{text:'{"definitions":[{"term":"Affiliate"}]}'}});
if(!parsed||parsed.definitions[0].term!=='Affiliate')throw Error('extractEmbeddedJson failed');
if(extractEmbeddedJson({text:'plain text'})!==null)throw Error('non-json should return null');

const paired=pairClientExchangesFromEntries('S2.2',false,[
  {filename:'B2-request-2.json',stage:'B2',data:{batch_id:'batch-000002',attempt:1,attempt_id:'a2',evidence:{chunks:[{chunk_id:'chunk-6',items:[{pages:[6]}]}]}}},
  {filename:'B2-request-1.json',stage:'B2',data:{batch_id:'batch-000001',attempt:1,attempt_id:'a1',evidence:{chunks:[{chunk_id:'chunk-1',items:[{pages:[1,2]}]}]}}},
  {filename:'B2-response-1.json',stage:'B2',data:{batch_id:'batch-000001',attempt:1,attempt_id:'a1',response:{text:'{}'}}},
]);
if(paired.length!==2||paired[0].batch_id!=='batch-000001'||paired[0].request!=='B2-request-1.json'||paired[0].response!=='B2-response-1.json')throw Error('client pairing failed');

const host=new Elem('div');
jsonTree({a:{b:{c:[1,2,3]}},s:'hello'},host,{depth:1});
const box=host.children[0];
const bar=box.children[0];
const [toggleBtn,depthBtn,modeBtn]=bar.children;
const body=box.children[1];
const nodesBefore=body.querySelectorAll('.jt-node');
if(!nodesBefore[0]._isOpen())throw Error('root should open at depth 1');
if(nodesBefore[1]._isOpen()||!nodesBefore[1]._childrenEl.hidden)throw Error('level 1 should stay collapsed with hidden=true');
toggleBtn.onclick();
if(toggleBtn.getAttribute('aria-expanded')!=='true')throw Error('expand all should set aria-expanded=true');
if(!body.querySelectorAll('.jt-node').every(n=>n._isOpen()&&!n._childrenEl.hidden))throw Error('expand all should open all nodes');
toggleBtn.onclick();
if(toggleBtn.getAttribute('aria-expanded')!=='false')throw Error('collapse all should set aria-expanded=false');
if(!body.querySelectorAll('.jt-node').every(n=>!n._isOpen()&&n._childrenEl.hidden))throw Error('collapse all should hide all children');
modeBtn.onclick();
if(body.children[0].tag!=='pre')throw Error('Raw JSON toggle should render pre');
modeBtn.onclick();
if(body.children[0].tag!=='div')throw Error('Tree toggle should restore div tree');
'''
    ])
    result = subprocess.run([node, '-'], input=program, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr


def test_openrouter_cost_label_and_model_validation_helpers_work_in_node():
    node = shutil.which('node')
    if not node:
        return
    html = Path(credit_agreement_extractor.__file__).with_name('workbench.html').read_text()
    script = re.findall(r'<script>(.*?)</script>', html, re.S)[0]
    fn_cost = re.search(r'^function formatCostSummary\(.*$', script, re.M).group(0)
    re_slug = re.search(r'^const OPENROUTER_SLUG_RE=.*$', script, re.M).group(0)
    fn_val = re.search(r'^function validateModelInput\(.*$', script, re.M).group(0)
    program = '\n'.join([
        fn_cost,
        re_slug,
        r'''
let providerVal='openrouter';
const config={defaults:{provider:'openrouter'},models_by_provider:{opencode:{'deepseek-v4-pro':'chat_completions'},openrouter:{'deepseek-v4-pro':'chat_completions'}}};
const $=id=>id==='provider'?{value:providerVal}:null;
function mkInput(v){return {value:v,err:'',attrs:{},setCustomValidity(m){this.err=m},setAttribute(k,val){this.attrs[k]=val},removeAttribute(k){delete this.attrs[k]}}}
''',
        fn_val,
        r'''
const [l1,v1]=formatCostSummary({reported_cost_requests:2,estimated_cost_requests:0,reported_cost_by_currency:{USD:0.12345},known_cost_by_currency:{USD:0.12345}});
if(l1!=='Reported billed cost'||v1!=='USD 0.12345')throw Error('reported cost label failed: '+l1+' / '+v1);
const [l2,v2]=formatCostSummary({reported_cost_requests:0,estimated_cost_requests:2,known_cost_by_currency:{USD:0.5}});
if(l2!=='Known estimated cost'||v2!=='USD 0.50000')throw Error('estimated cost label failed');
const [l3]=formatCostSummary({reported_cost_requests:1,estimated_cost_requests:1,reported_cost_by_currency:{USD:0.1},estimated_cost_by_currency:{USD:0.2},known_cost_by_currency:{USD:0.3}});
if(l3!=='Cost (reported + est.)')throw Error('mixed cost label failed');
if(!validateModelInput(mkInput('anthropic/claude-sonnet-5.6')))throw Error('openrouter slug should pass');
if(!validateModelInput(mkInput('deepseek-v4-pro')))throw Error('openrouter preset should pass');
if(validateModelInput(mkInput('not-a-valid-slug')))throw Error('invalid openrouter slug should fail');
providerVal='opencode';
if(validateModelInput(mkInput('anthropic/claude-sonnet-5.6')))throw Error('opencode must reject custom slug');
if(!validateModelInput(mkInput('deepseek-v4-pro')))throw Error('opencode preset should pass');
''',
    ])
    result = subprocess.run([node, '-'], input=program, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
