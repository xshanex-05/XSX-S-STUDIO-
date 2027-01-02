"""Original multi-shot benchmark project generator.

The generator lives in :mod:`benchmark.build_benchmark` and is
runnable as a script::

    python benchmark/build_benchmark.py --out /tmp/signal-garden
"""
from .build_benchmark import TITLE, build_benchmark, build_project

__all__ = ["TITLE", "build_benchmark", "build_project"]
