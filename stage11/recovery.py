"""Stage 11 H4 dev intervention. No policy calls or public actions here."""
import csv
from math import isclose
from pathlib import Path


def wait_after_release(rt, backend, result):
    world = backend._env.world

    def stamp():
        return int(world.current_time_step_index), float(world.current_time)

    def verify(start, steps):
        index, time = stamp()
        if index - start[0] != steps or not isclose(
                time - start[1], steps / 60, rel_tol=0, abs_tol=1e-6 * steps):
            raise RuntimeError('invalid recovery clock')
        state = rt.pfs1.snapshot(backend, 'stage11_hold_%03d' % steps)
        if any(state[k] for k in ('holding', 'logical_attached',
                                  'command_holding', 'attachment_enabled_any')) or any(
                                      state['enabled_slots']):
            raise RuntimeError('attachment during recovery wait')

    if not isclose(world.get_physics_dt(), 1/60, abs_tol=1e-6):
        raise RuntimeError('expected 60 Hz')
    start = stamp()
    record = dict(name='stage11_wait', start=start, hold_steps=0, complete=False)
    result['events'].append(record)
    backend._settle(240)
    verify(start, 240)
    record['settled'] = stamp()
    for i in range(120):
        before = stamp()
        backend._env.step()
        verify(before, 1)
        record['hold_steps'] = i + 1
    record.update(end=stamp(), complete=True)


def verify_initial(level, hashes, seed=None, archive=None):
    with (archive or Path(__file__).resolve().parent / 'dev.csv').open() as f:
        matches = [r for r in csv.DictReader(f) if r['level'] == level and r['policy'] == 'h4'
                   and (seed is None or int(r['seed']) == seed)
                   and r['initial_result_sha256'] == hashes['result.json']
                   and r['initial_geometry_sha256'] == hashes['initial_geometry.npz']]
    if len(matches) != 1:
        raise ValueError('unknown or mismatched initial state')
    return int(matches[0]['seed'])
