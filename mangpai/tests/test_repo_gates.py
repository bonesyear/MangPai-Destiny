import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize('script', [
    'check_layering.py', 'check_typing_imports.py', 'check_doc_links.py',
])
def test_repo_static_gates(script):
    result = subprocess.run(
        [sys.executable, str(ROOT / 'scripts' / script)],
        cwd=ROOT, capture_output=True, text=True, encoding='utf-8', timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr


def test_doc_links_skips_deleted_source_but_keeps_checking(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT / 'scripts'))
    from check_doc_links import find_dead_links

    docs = tmp_path / 'docs'
    docs.mkdir()
    (docs / 'present.md').write_text('[missing](missing.md)\n', encoding='utf-8')

    class Result:
        stdout = 'docs/deleted.md\ndocs/present.md\n'

    monkeypatch.setattr(subprocess, 'run', lambda *args, **kwargs: Result())
    assert find_dead_links(tmp_path) == [('docs/present.md', 1, 'missing.md')]
