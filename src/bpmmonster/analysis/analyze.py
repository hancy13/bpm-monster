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
OUT_OF_MEMORY = "MemoryError"
GB_PER_WORKER = 1.0  # rough peak for one long song in librosa
# Long tracks: analyse a 4-minute window after the intro. Enough for BPM/key/energy, far less memory.
LONG_TRACK_S, WINDOW_OFFSET_S, WINDOW_S = 300.0, 30.0, 240.0


def available_memory_gb() -> float | None:
    """Free physical memory right now, or None if we can't tell."""
    try:
        if os.name == "nt":
            import ctypes

            class MemoryStatus(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            st = MemoryStatus()
            st.dwLength = ctypes.sizeof(MemoryStatus)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
                return st.ullAvailPhys / 1024 ** 3
        elif hasattr(os, "sysconf") and "SC_AVPHYS_PAGES" in os.sysconf_names:
            return os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 1024 ** 3
    except (OSError, ValueError, AttributeError):
        pass
    return None


def default_workers(free_gb: float | None = None) -> int:
    n = max(1, min(MAX_DEFAULT_WORKERS, (os.cpu_count() or 2) - 1))
    free_gb = available_memory_gb() if free_gb is None else free_gb
    if free_gb is not None:  # don't start more songs than there's memory for
        n = max(1, min(n, int(free_gb / GB_PER_WORKER)))
    return n


def is_transient(error: str | None) -> bool:
    """Failures that say nothing about the file itself: try again next time."""
    return bool(error) and (error.startswith(WORKER_CRASHED) or error.startswith(OUT_OF_MEMORY))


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
        try:
            total = librosa.get_duration(path=path)
        except Exception:
            total = 0.0
        if total > LONG_TRACK_S:
            y, sr = librosa.load(path, sr=SR, mono=True, offset=WINDOW_OFFSET_S, duration=WINDOW_S)
        else:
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


def analyze_many_retrying(paths: list[str], workers: int | None = None,
                          on_result: Callable[[AnalysisResult], None] | None = None) -> list[AnalysisResult]:
    """Like analyze_many, but songs that ran out of memory get a second go, one at a time."""
    first: list[AnalysisResult] = []

    def keep(r: AnalysisResult) -> None:
        first.append(r)
        if on_result and not (r.error and r.error.startswith(OUT_OF_MEMORY)):
            on_result(r)

    analyze_many(paths, workers=workers, on_result=keep)
    done = [r for r in first if not (r.error and r.error.startswith(OUT_OF_MEMORY))]
    for r in first:
        if r.error and r.error.startswith(OUT_OF_MEMORY):
            again = analyze_file(r.path)
            done.append(again)
            if on_result:
                on_result(again)
    return done
