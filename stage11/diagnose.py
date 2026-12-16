"""Read archived held failures or score frozen H4 on original validation starts."""
import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

from recovery import verify_initial
from windows import HERE, OBS, build


def held_reasons(h):
    # Mirror _held_check for diagnosis only. Preserve simultaneous violations.
    checks = {'attached': h['attached'], 'active_slot': h['active_slot'] is not None,
              'position': h['position_error_m'] < h['tolerance_m'],
              'speed': h['arm_speed_rad_s'] < .1, 'orientation': h['orientation_reached'],
              'anchor': h['anchor_gap_max_m'] <= .01}
    if all(checks.values()) != h['accepted']:
        raise ValueError('inconsistent held record')
    return [k for k, ok in checks.items() if not ok]


def held(root):
    failures = json.loads((HERE.parent / 'results/summary.json').read_text())['failures']
    with (HERE.parent / 'results/raw_results.csv').open() as f:
        paths = {r['run_id']: Path(r['result_dir']).name for r in csv.DictReader(f)}
    config = json.loads((HERE / 'config.json').read_text())
    for x in failures:
        if x['policy'] != 'h4' or 'pre-release held check failed' not in x['reasons']:
            continue
        path = root / paths[x['run_id']] / 'result.json'
        r = json.loads(path.read_text())
        if (r['policy']['checkpoint_sha256'] != config['h4_checkpoint']
                or r['policy']['stats_sha256'] != config['h4_stats']):
            raise ValueError('unexpected policy')
        verify_initial(r['initial_case']['level'], r['initial_files'], x['seed'],
                       HERE.parent / 'results/raw_results.csv')
        print(x['seed'], held_reasons(r['held_check']), r['held_check'])


def score(w, policy):
    for i in np.flatnonzero((w['split'] == 'val') & (w['chunk_start_index'] % 4 == 0)):
        obs = policy.build_obs(*(w[k + '_start'][i] for k in OBS))
        actions = policy.predict_chunk(obs)['actions']
        for j, a in enumerate(actions):
            if not w['mask'][i, j] or w['role'][i, j] == 'other':
                continue
            target = w['action'][i, j]
            delta = a['yaw'] - target[3]
            yield (str(w['level'][i]), int(w['seed'][i]), str(w['role'][i,j]), j,
                   float(np.linalg.norm(np.asarray(a['xyz']) - target[:3])),
                   float(abs(np.arctan2(np.sin(delta), np.cos(delta)))), a['gripper'] == 1)


def validate(single, checkpoint, stats):
    config = json.loads((HERE / 'config.json').read_text())
    for path, key in [(single, 'single_data'), (checkpoint, 'h4_checkpoint'), (stats, 'h4_stats')]:
        if hashlib.sha256(path.read_bytes()).hexdigest() != config[key]:
            raise ValueError('unexpected ' + key)
    source = HERE.parent / 'day4-actionchunk-test'
    sys.path[:0] = [str(source / 'stage6'), str(source / 'training')]
    from h4_policy import H4Policy
    with np.load(single, allow_pickle=True) as d:
        windows = build(dict(d))
    rows = list(score(windows, H4Policy(checkpoint, stats, device='cpu')))
    if len(rows) != 14:
        raise ValueError('expected 14 validation CLOSE targets')
    writer = csv.writer(sys.stdout)
    writer.writerow(['level','seed','role','offset','xyz_m','yaw_rad','predicted_close'])
    writer.writerows(rows)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    args = parser.add_subparsers(dest='task', required=True)
    args.add_parser('held').add_argument('root', type=Path)
    val = args.add_parser('validate')
    for key in ('single', 'checkpoint', 'stats'):
        val.add_argument(key, type=Path)
    a = parser.parse_args()
    if a.task == 'held':
        held(a.root)
    else:
        validate(a.single, a.checkpoint, a.stats)
