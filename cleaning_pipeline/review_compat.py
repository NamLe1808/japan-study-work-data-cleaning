"""One-version migration for reviewer names; never bypass input/rule validation.

Reconstruct only the exact predecessor whose review field used RV aliases. A
pinned file hash makes this bridge fail closed if any other cleaning code changes.
The old run digest still covers config, Underthesea, all rules and every raw row.
"""
import hashlib
import json
from importlib.metadata import version
from pathlib import Path


PREDECESSOR_SHA256 = '512661d88b453a188091613a3d3713ef1e42777a525ec42721e1574c6aceba5c'


def compatible_review_run_id(inputs, config, entries, decisions, current):
    from clean import read_review_rows
    rows = read_review_rows(decisions)
    claimed = {r.get('run_id') for r in rows if r.get('decision', '').strip()}
    if not claimed or claimed == {current}:
        return current
    directory = Path(__file__).resolve().parent
    source = (directory / 'clean.py').read_bytes().replace(b'\r\n', b'\n')
    start = source.index(b'    # BEGIN reviewer-name compatibility\n')
    end = source.index(b'    # END reviewer-name compatibility\n', start)
    source = source[:start] + source[end + len(b'    # END reviewer-name compatibility\n'):]
    source = source.replace(b'    incoming = read_review_rows(path)',
                            b'    reviewers = Aliases()\n    incoming = read_review_rows(path)', 1)
    source = source.replace(b"reviewer=row['reviewer'].strip(),",
                            b"reviewer=reviewers('RV', row['reviewer'].strip()),", 1)
    source = source.replace(b'\n', b'\r\n')
    if hashlib.sha256(source).hexdigest() != PREDECESSOR_SHA256:
        return current
    digest = hashlib.sha256(json.dumps(config, sort_keys=True, default=str).encode())
    digest.update(version('underthesea').encode())
    digest.update(source)
    for name in ('text_rules.py', 'teencode.py'):
        digest.update((directory / name).read_bytes())
    for entry in entries:
        digest.update(json.dumps([entry.ref, entry.raw], sort_keys=True).encode())
    legacy = digest.hexdigest()
    return legacy if claimed == {legacy} else current
