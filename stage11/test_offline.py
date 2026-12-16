import contextlib
import importlib.util
import io
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

import numpy as np

import audit
import prepare
import windows


def dataset():
    n = 19
    d = {k: np.arange(n)[:, None] for k in windows.OBS}
    d.update(level=np.array(['flat']*7 + ['perturbed']*12),
             seed=np.repeat([10, 20], [7, 12]), phase=np.array(['test_phase']*n),
             split=np.array(['train']*7 + ['val']*12),
             action=np.zeros((n, 5)), obs_holding=np.zeros(n))
    d['action'][[1, 8, 13], 4] = 1
    return d


class Offline(unittest.TestCase):
    def test_archive(self):
        counts, hard = audit.audit()
        self.assertEqual(sum(counts.values()), 30)
        self.assertEqual(sum(v for (p, _, ok), v in counts.items() if ok and p == 'single'), 0)
        self.assertEqual(counts['h4', 'flat', True], 2)
        self.assertEqual(sum(hard.values()), 10)
        self.assertEqual(sum(v for (_, n, reason), v in hard.items()
                             if n == 12 and reason == 'held'), 5)

    def test_windows(self):
        d = dataset()
        w = windows.build(d)
        self.assertEqual(w['mask'].sum(), 64)
        self.assertEqual(w['source_index'][6].tolist(), [6, -1, -1, -1])
        self.assertEqual(w['role'][7, 1], 'recovery_close')
        self.assertEqual(w['role'][12, 1], 'fold_close')
        np.testing.assert_array_equal(w['obs_vertices_start'], d['obs_vertices'])
        mask = w['mask'].astype(bool)
        np.testing.assert_array_equal(w['action'][mask], d['action'][w['source_index'][mask]])
        self.assertFalse(w['action'][~mask].any())

    def test_leakage(self):
        d = dataset()
        d['split'][8] = 'test'
        with self.assertRaises(ValueError):
            windows.build(d)

    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        runtime = Path(temp.name) / 'runtime'
        prepare.prepare(runtime)
        for file in runtime.glob('*.py'):
            compile(file.read_bytes(), str(file), 'exec')
        spec = importlib.util.spec_from_file_location('scheduler', runtime / 'h4_runner.py')
        cls.runner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.runner)

    def simulate(self, arm, level='perturbed', fault='', k=4):
        world = NS(current_time=0., current_time_step_index=0, get_physics_dt=lambda: 1/60)
        def advance(n=1):
            world.current_time_step_index += n
            world.current_time += n/60 if fault != 'clock' else 0
        b = NS(_env=NS(world=world, step=advance, control=NS(slots=[1], fold_slot=1)),
               _step_count={'n': 0}, _settle=advance, _garment_world_positions=lambda: [0],
               engaged=False)
        def snapshot(*args):
            return dict(holding=False, logical_attached=False, command_holding=False,
                        attachment_enabled_any=False, enabled_slots=[fault == 'attach'])
        rt = NS(LEVEL_BUDGET={level: 7 if level == 'flat' else 12},
                GripperCommand=NS(OPEN=0, CLOSE=1), pfs1=NS(snapshot=snapshot))
        r = dict(actions=[], events=[])
        seq = [0, 1, 2, 2, 2, 2, 0]
        if level != 'flat':
            seq = [0, 1, 2, 2, 0] + seq
        def predict(i):
            return dict(actions=[dict(xyz=[0]*3, yaw=0, gripper=g)
                                 for g in (seq[i:i+4]+[2]*4)[:4]],
                        inference_ms=1, cont_shape=[], gripper_logits_shape=[])
        def execute(rt, backend, result, xyz, yaw, cmd, label, **kw):
            if cmd != 2:
                b.engaged = cmd == 1
            r['actions'].append(cmd)
            return dict(target_pose=[0]*4, step=0, holding=b.engaged)
        base = NS(_observe=lambda b: None, _engaged_state=lambda b: dict(engaged=b.engaged),
                  _execute_action=execute, _terminal_release=lambda *a: r.update(
                      terminal_release=True, actions=r['actions']+[0]),
                  _make_fold_reference=lambda *a: dict(pick_index=0, yaw=0),
                  _slot_label=str)
        base._observe = lambda rt, b: dict(obs=len(r['actions']), sim_time_s=world.current_time,
                                          absolute_step=world.current_time_step_index,
                                          backend_step=0, holding=b.engaged)
        with patch.dict(sys.modules, {'a5_bc_single': base}), contextlib.redirect_stdout(io.StringIO()):
            self.runner.run_policy_h4(rt, b, None, r, None, None, level,
                                      NS(arm=arm, execute_k=k, max_actions=None),
                                      None, NS(predict_chunk=predict), None)
        self.assertEqual(r['actions'], seq)
        return r, world.current_time_step_index

    def test_schedule(self):
        for arm, steps, starts in [('control', 0, [0,4,8]), ('wait', 360, [0,4,8]),
                                   ('refresh', 0, [0,4,5,9]), ('wait-refresh', 360, [0,4,5,9])]:
            r, n = self.simulate(arm)
            self.assertEqual(n, steps)
            self.assertEqual([x['start_action_index'] for x in r['policy_calls']], starts)
            self.assertEqual(r['policy_calls'][2]['observation']['absolute_step'], steps)
            if 'refresh' in arm:
                self.assertEqual(len(r['policy_calls'][1]['discarded']), 3)
        self.assertEqual(self.simulate('wait-refresh', 'flat')[1], 0)
        self.assertEqual(self.simulate('wait', k=2)[1], 360)

    def test_fail_closed(self):
        for fault in ('attach', 'clock'):
            with self.assertRaises(RuntimeError):
                self.simulate('wait', fault=fault)

    def test_pinned_initial(self):
        import csv
        from recovery import verify_initial
        archive = prepare.HERE.parent / 'results/raw_results.csv'
        with archive.open() as f:
            row = next(csv.DictReader(f))
        hashes = {'result.json': row['initial_result_sha256'],
                  'initial_geometry.npz': row['initial_geometry_sha256']}
        self.assertEqual(verify_initial('flat', hashes, archive=archive), 4110)
        hashes['result.json'] = 'mismatch'
        with self.assertRaises(ValueError):
            verify_initial('flat', hashes, archive=archive)

    def test_held_thresholds(self):
        from diagnose import held_reasons
        h = dict(attached=True, active_slot='fold', position_error_m=.03,
                 tolerance_m=.03, arm_speed_rad_s=.1, orientation_reached=True,
                 anchor_gap_max_m=.01, accepted=False)
        self.assertEqual(held_reasons(h), ['position', 'speed'])
        h.update(position_error_m=.029, arm_speed_rad_s=.099, accepted=True)
        self.assertEqual(held_reasons(h), [])

    def test_validation_only(self):
        from diagnose import score
        policy = NS(build_obs=lambda *x: x,
                    predict_chunk=lambda x: dict(actions=[dict(xyz=[0]*3,
                        yaw=2*np.pi, gripper=1)]*4))
        rows = list(score(windows.build(dataset()), policy))
        self.assertEqual([x[:4] for x in rows], [
            ('perturbed', 20, 'recovery_close', 1), ('perturbed', 20, 'fold_close', 2)])
        self.assertLess(rows[-1][5], 1e-10)
