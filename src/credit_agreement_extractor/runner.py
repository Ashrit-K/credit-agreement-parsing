"""Explicit whole-pipeline composition; standalone stages remain standalone."""
from pathlib import Path
from tempfile import mkdtemp

from .chunking import build_chunks
from .conversion import convert_document
from .llm import default_llm_client
from .orchestrator import extract_credit_terms
from .topic_map import build_topic_map
from .topic_reflection import reflect_topics
from .tracing import current_trace, traced


@traced('pipeline')
def run_pipeline(path: str | Path, *, client=None, provider: str | None = None,
                 model='deepseek-v4-pro',
                 reasoning_effort='high', classification_model=None,
                 classification_reasoning_effort='medium', use_hierarchy=True, reuse_cache=True,
                 use_definitions=True, specialists=None,
                 classification_max_concurrency=5,
                 resume_execution_dir: str | Path | None = None,
                 debug=False, run_id=None, trace_root='tmp/runs', generated_root=None) -> dict:
    """Convert, classify, map and extract through existing public boundaries.

    The direct D call is the readiness signal. No background worker, queue or
    paid work is hidden inside B3. Each stage must return successfully before
    the next is invoked; nested spans share the runner's generated/provided ID.
    Classification and extraction models can be changed independently.
    reuse_cache=False rebuilds every stage in a fresh versioned artifact tree;
    previous caches and checkpoints are never removed or overwritten.
    """
    if not isinstance(reuse_cache, bool):
        raise ValueError('reuse_cache must be a boolean.')
    if not reuse_cache and resume_execution_dir is not None:
        raise ValueError('resume_execution_dir cannot be combined with reuse_cache=False.')
    if client is None and provider is not None:
        client = default_llm_client(provider=provider)
    options = dict(debug=debug, run_id=current_trace().run_id, trace_root=trace_root)
    # A local server may start from any directory. Explicit roots avoid changing
    # the process cwd (unsafe while another thread handles HTTP requests).
    root = Path(generated_root).resolve() if generated_root is not None else None
    if not reuse_cache:
        # An exclusive directory, not run_id alone: the same run can be restarted
        # and each fresh invocation must remain independent of its old artifacts.
        executions = (root or Path('tmp').resolve()) / 'executions'
        executions.mkdir(parents=True, exist_ok=True)
        root = Path(mkdtemp(prefix='execution-', dir=executions))
    current_trace().event('pipeline_cache_policy', {
        'reuse_cache': reuse_cache, 'generated_root': root,
    })
    conversion = convert_document(path, use_hierarchy=use_hierarchy,
        **({'output_root': root/'converted'} if root else {}), **options)
    chunks = build_chunks(conversion,
        **({'output_root': root/'stage_b'} if root else {}), **options)
    # Omitting a model must preserve B2's own default; passing None would
    # override that default and fail its explicit model-to-endpoint routing.
    classification_options = ({} if classification_model is None
                              else {'model': classification_model})
    classified = reflect_topics(chunks, conversion=conversion, client=client,
        max_concurrency=classification_max_concurrency,
        reasoning_effort=classification_reasoning_effort, **classification_options, **options)
    topic_map = build_topic_map(chunks, classified, conversion=conversion, **options)
    current_trace().event('topic_map_ready')
    return extract_credit_terms(topic_map, chunks, conversion=conversion, client=client,
        model=model, reasoning_effort=reasoning_effort,
        use_definitions=use_definitions, specialists=specialists,
        definitions_model=classification_model or 'deepseek-v4.1-flash',
        definitions_reasoning_effort=classification_reasoning_effort,
        resume_execution_dir=resume_execution_dir,
        **({'output_root': root/'stage_d'} if root else {}), **options)
