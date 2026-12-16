"""Materialize a separate E1 runtime. Never edit the original Stage 6/8 tree."""
import hashlib
from pathlib import Path
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / 'day4-actionchunk-test' / 'stage6'
PIN = {'a5_bc_single.py': 'e0d522baacf76705cc3923f80a16f654cc48ad690c0ba0334fe481659a98f4d7',
       'h4_runner.py': '27b895f28b8b11b310b1bab78a617232221fa9729988f0d7f42065d6bd65d274'}


def prepare(dest, source=SOURCE):
    dest.mkdir()
    for name in (*PIN, 'bc_eval_adapter.py', 'h4_policy.py', 'step_hook.py'):
        data = (source / name).read_bytes()
        if name in PIN and hashlib.sha256(data).hexdigest() != PIN[name]:
            raise ValueError('review changed runner before applying patch')
        (dest / name).write_bytes(data)
    shutil.copyfile(HERE.parent / 'results/raw_results.csv', dest / 'dev.csv')
    shutil.copyfile(HERE / 'recovery.py', dest / 'recovery.py')
    subprocess.run(['patch', '--batch', '--fuzz=0', '-p3', '-i',
                    str(HERE / 'runtime.patch')], cwd=dest, check=True)


if __name__ == '__main__':
    prepare(HERE / 'runtime')
