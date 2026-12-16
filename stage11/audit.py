"""Read-only Stage 8 audit. Action count is a prefix length, not a phase label."""
import csv
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent


def audit():
    config = json.loads((HERE / 'config.json').read_text())
    root = HERE.parent / 'results'
    with (root / 'raw_results.csv').open() as f:
        rows = list(csv.DictReader(f))
    summary = json.loads((root / 'summary.json').read_text())
    failures = {x['run_id']: x for x in summary['failures']}
    expected = {(level, seed, policy) for level, seeds in config['dev'].items()
                for seed in seeds for policy in ('single', 'h4')}
    hashes, counts, hard = {}, Counter(), Counter()
    for r in rows:
        level, seed, policy = r['level'], int(r['seed']), r['policy']
        expected.remove((level, seed, policy))
        identity = (r['initial_geometry_sha256'], r['initial_result_sha256'])
        if hashes.setdefault((level, seed), identity) != identity:
            raise ValueError('initial state mismatch')
        success = r['status'] == 'accepted'
        if str(success) != r['success']:
            raise ValueError('status mismatch')
        counts[policy, level, success] += 1
        if policy == 'h4' and (r['checkpoint_sha256'], r['stats_sha256']) != (
                config['h4_checkpoint'], config['h4_stats']):
            raise ValueError('wrong H4 identity')
        if success:
            continue
        x = failures.pop(r['run_id'])
        n = int(r['action_count'])
        if (x['level'], x['seed'], x['policy'], x['action_count'], x['status']) != (
                level, seed, policy, n, r['status']):
            raise ValueError('summary mismatch')
        if policy == 'h4' and level != 'flat':
            reason = ('held' if 'pre-release held check failed' in x['reasons']
                      else ' '.join(x['errors']))
            hard[level, n, reason] += 1
    if expected or failures:
        raise ValueError('missing or unmatched episodes')
    return counts, hard


if __name__ == '__main__':
    for table in audit():
        for key, count in sorted(table.items()):
            print(*key, count)
