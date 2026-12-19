"""Analyse audio files, in worker processes so one bad file can't crash the app."""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Callable

import os

import librosa

from bpmmonster.analysis.energy import raw_energy
from bpmmonster.analysis.key import estimate_key
from bpmmonster.analysis.tempo import estimate_bpm

SR = 22050
MIN_SECONDS = 2.0
MAX_DEFAULT_WORKERS = 4  # each worker holds librosa + a decoded song; 16 at once ran out of memory
WORKER_CRASHED = "worker crashed"


def default_workers() -> int:
    return max(1, min(MAX_DEFAULT_WORKERS, (os.cpu_count() or 2) - 1))


@dataclass(frozen=True)
class AnalysisResult:
    path: str
    bpm: float | None = None
    bpm_conf: float = 0.0
    key: str | None = None
    key_conf: float = 0.0
    energy_raw: float | None = None
    error: str | None = None


def analyze_file(path: str) -> AnalysisResult:
    try:
        y, sr = librosa.load(path, sr=SR, mono=True)
        if len(y) < SR * MIN_SECONDS:
            raise ValueError("audio shorter than 2 seconds")
        bpm, bpm_conf = estimate_bpm(y, sr)
        key, key_conf = estimate_key(y, sr)
        return AnalysisResult(path, bpm, bpm_conf, str(key), key_conf, raw_energy(y, sr))
    except Exception as exc:
        return AnalysisResult(path, error=f"{type(exc).__name__}: {exc}")


def analyze_many(paths: list[str], workers: int | None = None,
                 on_result: Callable[[AnalysisResult], None] | None = None) -> list[AnalysisResult]:
    results: list[AnalysisResult] = []

    def emit(r: AnalysisResult) -> None:
        results.append(r)
        if on_result:
            on_result(r)

    workers = workers or default_workers()
    if workers == 1 or len(paths) <= 1:
        for p in paths:
            emit(analyze_file(p))
        return results
    with ProcessPoolExecutor(max_workers=workers) as ex:
        futures = {ex.submit(analyze_file, p): p for p in paths}
        for fut in as_completed(futures):
            try:
                emit(fut.result())
            except Exception as exc:  # the worker process itself died
                emit(AnalysisResult(futures[fut], error=f"{WORKER_CRASHED}: {exc}"))
    return results
