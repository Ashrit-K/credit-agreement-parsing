"""Offline tests for the credit-extract CLI entry point."""
from __future__ import annotations

import json
from credit_agreement_extractor import __main__ as cli
from credit_agreement_extractor import runner


def test_cli_writes_output_file_and_forwards_flags(tmp_path, monkeypatch, capsys):
    captured = {}

    def fake_run(path, **kwargs):
        captured['path'] = path
        captured['kwargs'] = kwargs
        return {'status': 'completed', 'parties': [], 'covenants': []}

    monkeypatch.setattr(runner, 'run_pipeline', fake_run)
    out = tmp_path / 'nested' / 'out.json'
    code = cli.main([
        'agreement.pdf',
        '-o', str(out),
        '--model', 'deepseek-v4-pro',
        '--reasoning-effort', 'max',
        '--classification-model', 'deepseek-v4.1-flash',
        '--classification-effort', 'low',
        '--specialists', 'core_terms,covenants',
        '--no-hierarchy',
        '--no-definitions',
        '--fresh',
        '--debug',
        '--run-id', 'cli-test',
        '--trace-root', str(tmp_path / 'traces'),
    ])
    assert code == 0
    assert captured['path'] == 'agreement.pdf'
    kw = captured['kwargs']
    assert kw['model'] == 'deepseek-v4-pro'
    assert kw['reasoning_effort'] == 'max'
    assert kw['classification_model'] == 'deepseek-v4.1-flash'
    assert kw['classification_reasoning_effort'] == 'low'
    assert kw['specialists'] == ('core_terms', 'covenants')
    assert kw['use_hierarchy'] is False
    assert kw['use_definitions'] is False
    assert kw['reuse_cache'] is False
    assert kw['debug'] is True
    assert kw['run_id'] == 'cli-test'
    assert json.loads(out.read_text())['status'] == 'completed'
    assert capsys.readouterr().out == ''


def test_cli_stdout_and_error_exit_code(monkeypatch, capsys):
    monkeypatch.setattr(runner, 'run_pipeline', lambda path, **kw: {'ok': True, 'path': path})
    assert cli.main(['sample.pdf']) == 0
    assert json.loads(capsys.readouterr().out) == {'ok': True, 'path': 'sample.pdf'}

    def boom(*args, **kwargs):
        raise ValueError('bad input path')

    monkeypatch.setattr(runner, 'run_pipeline', boom)
    assert cli.main(['missing.pdf']) == 1
    assert 'bad input path' in capsys.readouterr().err
