"""Command-line entry point for the credit agreement parser pipeline."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from uuid import uuid4

from . import runner
from .tracing import summarize_run


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='credit-extract',
        description='Convert a credit agreement (PDF/HTML/HTM) into cited structured JSON.',
    )
    parser.add_argument('path', help='Path to the credit agreement PDF, HTML, or HTM file.')
    parser.add_argument('-o', '--output', help='Write formatted JSON result to this file path instead of stdout.')
    parser.add_argument('--provider', default=None, choices=['opencode', 'openrouter'],
                        help='LLM gateway provider override (default: LLM_PROVIDER env or opencode).')
    parser.add_argument('--model', default='deepseek-v4-pro',
                        help='Stage 4 (S4.2) extraction model (default: deepseek-v4-pro).')
    parser.add_argument('--reasoning-effort', default='high',
                        choices=['none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max'],
                        help='Stage 4 (S4.2) reasoning effort (default: high).')
    parser.add_argument('--classification-model', default='deepseek-v4.1-flash',
                        help='Stage 2 (S2.2) / Stage 3 (S3.1) model (default: deepseek-v4.1-flash).')
    parser.add_argument('--classification-effort', default='medium',
                        choices=['none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max'],
                        help='Stage 2 (S2.2) / Stage 3 (S3.1) reasoning effort (default: medium).')
    parser.add_argument('--specialists', default=None,
                        help='Comma-separated Stage 4 specialists (default: all 4). '
                             'Options: core_terms,maturity_repayment,covenants,security_defaults.')
    parser.add_argument('--no-hierarchy', action='store_true',
                        help='Disable the Stage 1 (S1.10) hierarchy sidecar.')
    parser.add_argument('--no-definitions', action='store_true',
                        help='Disable Stage 3 (S3.1–S3.4) definitions index and lookup.')
    parser.add_argument('--fresh', action='store_true',
                        help='Bypass Stage 1/2 caches into a fresh isolated execution directory.')
    parser.add_argument('--debug', action='store_true',
                        help='Persist debug snapshots alongside basic JSONL traces.')
    parser.add_argument('--run-id', default=None,
                        help='Explicit run identifier for telemetry traces.')
    parser.add_argument('--trace-root', default='tmp/runs',
                        help='Directory for local JSONL telemetry and debug snapshots.')
    parser.add_argument('--generated-root', default=None,
                        help='Optional root directory for generated pipeline artifacts.')
    parser.add_argument('--summary', action='store_true',
                        help='Print a compact run-telemetry summary to stderr after completion.')
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    specialists = None
    if args.specialists is not None:
        specialists = tuple(s.strip() for s in args.specialists.split(',') if s.strip())
    run_id = args.run_id or (f'cli-{uuid4().hex[:10]}' if args.summary else None)
    try:
        provider_options = {'provider': args.provider} if args.provider is not None else {}
        result = runner.run_pipeline(
            args.path,
            **provider_options,
            model=args.model,
            reasoning_effort=args.reasoning_effort,
            classification_model=args.classification_model,
            classification_reasoning_effort=args.classification_effort,
            use_hierarchy=not args.no_hierarchy,
            use_definitions=not args.no_definitions,
            reuse_cache=not args.fresh,
            specialists=specialists,
            debug=args.debug,
            run_id=run_id,
            trace_root=args.trace_root,
            generated_root=args.generated_root,
        )
    except Exception as error:
        print(f'credit-extract error ({type(error).__name__}): {error}', file=sys.stderr)
        return 1

    serialized = json.dumps(result, indent=2, ensure_ascii=False)
    if args.output:
        destination = Path(args.output)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(serialized + '\n', encoding='utf-8')
    else:
        print(serialized)

    if args.summary and run_id:
        try:
            summary = summarize_run(run_id, trace_root=args.trace_root)
            print(json.dumps({'run_id': run_id, 'summary': summary}, indent=2), file=sys.stderr)
        except Exception as error:
            print(f'credit-extract summary warning: {error}', file=sys.stderr)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
