"""Offline one-class calibration for numeric time-series anomalies.

The shipped calibration profile is learned from normal Parcelflow simulator traffic.
It is an empirical tail model, not a classifier trained on incident labels.
"""
import json
import math
import re
import statistics
from bisect import bisect_left
from functools import lru_cache
from pathlib import Path

_RATE = re.compile(r"rate|ratio|share|pct|percent|fraction", re.I)
MIN_BASELINE = 3
MIN_CALIBRATION = 100


def _group(metric):
    if not isinstance(metric, str) or not metric.strip():
        return None
    return "absolute" if _RATE.search(metric) else "relative"


def _time_value(point):
    if isinstance(point, (tuple, list)) and len(point) == 2:
        return point[0], point[1]
    return point.time, point.value


def reference_values(history, current_time):
    """Use prior same-weekday observations when available, otherwise the latest 14.

    This lets a learned profile distinguish a routine weekly cycle from a change.
    It returns an empty list rather than inventing a baseline when context is thin.
    """
    if current_time is None or len(history) < MIN_BASELINE:
        return []
    try:
        weekday = current_time.weekday()
        same_day = [value for point in history for stamp, value in [_time_value(point)]
                    if stamp is not None and stamp.weekday() == weekday]
    except (AttributeError, TypeError):
        return []
    if len(same_day) >= MIN_BASELINE:
        return same_day[-8:]
    recent = history[-14:]
    try:
        return [_time_value(point)[1] for point in recent]
    except (AttributeError, TypeError, IndexError):
        return []


def nonconformity(metric, value, baseline):
    """Score the magnitude of a change in the units learned for its metric group."""
    group = _group(metric)
    if group is None or len(baseline) < MIN_BASELINE:
        return None
    try:
        current = float(value)
        values = [float(item) for item in baseline]
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(current) or any(not math.isfinite(item) for item in values):
        return None
    center = statistics.median(values)
    gap = abs(current - center)
    if group == "relative":
        if abs(center) <= 1e-12:
            return None
        return gap / abs(center)
    return gap


@lru_cache(maxsize=1)
def _profile():
    """Load the shipped calibration table. Missing or invalid weights mean abstain."""
    path = Path(__file__).with_name("metric_model.json")
    try:
        data = json.loads(path.read_text("utf-8"))
        calibration = data["calibration"]
        alpha = float(data["alpha"])
        if data.get("format") != "faultline-normal-empirical-v1" or not 0 < alpha < 0.5:
            return None
        groups = {}
        for name in ("relative", "absolute"):
            values = [float(value) for value in calibration[name]]
            if len(values) < MIN_CALIBRATION or any(not math.isfinite(value) for value in values):
                return None
            groups[name] = values
        return alpha, groups
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
        return None


def is_anomaly(metric, value, baseline):
    """Return True/False from the learned profile, or None when it cannot decide.

    The empirical upper-tail probability is finite-sample corrected. A 1% alpha
    targets a low false-alert rate on data drawn like the normal calibration set.
    """
    group = _group(metric)
    score = nonconformity(metric, value, baseline)
    model = _profile()
    if group is None or score is None or model is None:
        return None
    alpha, groups = model
    reference = groups.get(group)
    if reference is None or len(reference) < MIN_CALIBRATION:
        return None
    # The profile is sorted at training time; count ties as at least as unusual.
    tail = len(reference) - bisect_left(reference, score)
    p_value = (tail + 1) / (len(reference) + 1)
    return p_value <= alpha
