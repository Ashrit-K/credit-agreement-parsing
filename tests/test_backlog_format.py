"""The registry must remain one valid Markdown table."""
from pathlib import Path


def test_backlog_registry_is_contiguous_with_six_columns():
    text = (Path(__file__).parents[1] / 'docs/build_backlog.md').read_text()
    registry = text.split('## Registry\n', 1)[1].split('\nCurrent registry', 1)[0].strip()
    rows = registry.splitlines()
    assert all(row.startswith('|') and row.endswith('|') for row in rows)
    assert all(len(row.split('|')[1:-1]) == 6 for row in rows)
