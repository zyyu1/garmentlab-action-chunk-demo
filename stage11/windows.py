"""Rebuild stride-one H4 from the hash-pinned holdingfix single archive."""
import argparse
import hashlib
import io
import json
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
OBS = ('obs_vertices', 'obs_ee', 'obs_quat', 'obs_joints', 'obs_holding')


def build(d):
    n = len(d['seed'])
    keys = ('seed', 'level', 'split', 'phase', 'action', *OBS)
    if any(len(d[k]) != n for k in keys) or d['action'].shape != (n, 5):
        raise ValueError('inconsistent arrays')
    if not all(np.isfinite(d[k]).all() for k in (*OBS, 'action')):
        raise ValueError('nonfinite observation/action')
    if not np.isin(d['obs_holding'], [0, 1]).all() or not np.isin(
            d['action'][:, 4], [0, 1, 2]).all():
        raise ValueError('invalid holding/command')
    groups = {}
    for i, key in enumerate(zip(d['level'], d['seed'])):
        groups.setdefault(key, []).append(i)
    index = np.full((n, 4), -1, dtype=int)
    start = np.zeros(n, dtype=int)
    role = np.full(n, 'other', dtype='<U14')
    for (level, seed), rows in groups.items():
        size = {'flat': 7, 'perturbed': 12, 'crumpled': 12}[level]
        if rows != list(range(rows[0], rows[0]+size)):
            raise ValueError('episode not contiguous or wrong length')
        split = set(d['split'][rows])
        if len(split) != 1 or not split <= {'train', 'val', 'test'}:
            raise ValueError('invalid episode split')
        closes = [i for i in rows if d['action'][i, 4] == 1]
        if len(closes) != (1 if level == 'flat' else 2):
            raise ValueError('unexpected expert CLOSE sequence')
        role[closes[0]] = 'recovery_close'
        role[closes[-1]] = 'fold_close'
        for j, i in enumerate(rows):
            start[i] = j
            future = rows[j:j+4]
            index[i, :len(future)] = future
    mask = index >= 0
    out = {k + '_start': d[k].copy() for k in OBS}
    out.update({k: d[k].copy() for k in ('level', 'seed', 'split', 'obs_holding')})
    out.update(chunk_start_index=start, source_index=index, mask=mask.astype('i1'))
    for k, values, pad in [('action', d['action'], 0),
                           ('phase', np.asarray(d['phase'], dtype=str), 'PAD'),
                           ('role', role, 'PAD')]:
        dtype = values.dtype if k == 'action' else np.promote_types(values.dtype, '<U3')
        target = np.full(index.shape + values.shape[1:], pad, dtype=dtype)
        target[mask] = values[index[mask]]
        out[k] = target
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('single', type=Path)
    args = parser.parse_args()
    raw = args.single.read_bytes()
    config = json.loads((HERE / 'config.json').read_text())
    if hashlib.sha256(raw).hexdigest() != config['single_data']:
        raise ValueError('unexpected source archive')
    with np.load(io.BytesIO(raw), allow_pickle=True) as data:
        out = build(dict(data))
    if (len(out['seed']), int(out['mask'].sum()), int((out['chunk_start_index'] == 0).sum())) != (590, 1940, 70):
        raise ValueError('invalid window counts')
    if [int((out['split'] == s).sum()) for s in ('train', 'val', 'test')] != [385, 94, 111]:
        raise ValueError('split changed')
    dest = HERE / 'data' / 'stride1'
    dest.mkdir(parents=True, exist_ok=False)
    np.savez_compressed(dest / 'dataset_h4.npz', **out)


if __name__ == '__main__':
    main()
