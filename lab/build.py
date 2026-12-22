"""Build incident folders in parallel."""
import importlib
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from .workbench import Workbench


def load(which):
    found = {}
    for name in ("dev", "heldout") if which == "all" else (which,):
        found.update({key: name for key in importlib.import_module(f"lab.scenarios_{name}").SCENARIOS})
    return found


def build_one(job):
    name, module, out = job
    scenario = importlib.import_module(f"lab.scenarios_{module}").SCENARIOS[name]
    started = time.perf_counter()
    scenario(Workbench(out, name, seed=f"parcelflow-{name}"))
    return name, time.perf_counter() - started


def build(which="all", out="incidents", workers=6):
    jobs = [(name, module, str(Path(out).resolve())) for name, module in load(which).items()]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for name, seconds in pool.map(build_one, jobs):
            print(f"  built {name} in {seconds:.1f}s", flush=True)
    return [name for name, _, _ in jobs]
