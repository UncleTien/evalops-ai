"""T08 pure agreement measures between two raters on an ordinal scale.

Every function returns None when the measure is undefined (no pairs, chance agreement of one, constant ranks).
With one human reviewer the result is judge-reviewer agreement, not inter-human reliability.
"""

import hashlib
import math
from statistics import fmean

METHOD_VERSION = "agreement-v1"


def exact_agreement(pairs: list[tuple[int, int]]) -> float | None:
    return sum(a == b for a, b in pairs) / len(pairs) if pairs else None


def confusion(pairs: list[tuple[int, int]], labels: list[int]) -> list[list[int]]:
    matrix = [[0 for _ in labels] for _ in labels]
    position = {label: i for i, label in enumerate(labels)}
    for a, b in pairs:
        matrix[position[a]][position[b]] += 1
    return matrix


def cohen_kappa(pairs: list[tuple[int, int]], labels: list[int], *, weighted: bool = False) -> float | None:
    """Nominal kappa, or linearly weighted kappa with agreement weight 1 - |i-j| / (k-1)."""
    n, k = len(pairs), len(labels)
    if not n or k < 2:
        return None
    matrix = confusion(pairs, labels)
    rows = [sum(r) for r in matrix]
    columns = [sum(matrix[i][j] for i in range(k)) for j in range(k)]

    def weight(i: int, j: int) -> float:
        if not weighted:
            return 1.0 if i == j else 0.0
        return 1 - abs(i - j) / (k - 1)

    observed = sum(weight(i, j) * matrix[i][j] for i in range(k) for j in range(k)) / n
    expected = sum(weight(i, j) * rows[i] * columns[j] for i in range(k) for j in range(k)) / (n * n)
    if math.isclose(expected, 1.0):
        return None
    return (observed - expected) / (1 - expected)


def mean_absolute_error(pairs: list[tuple[int, int]]) -> float | None:
    return fmean(abs(a - b) for a, b in pairs) if pairs else None


def _midranks(values: list[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    start = 0
    while start < len(order):
        end = start
        while end + 1 < len(order) and values[order[end + 1]] == values[order[start]]:
            end += 1
        for index in order[start:end + 1]:
            ranks[index] = (start + end) / 2 + 1
        start = end + 1
    return ranks


def spearman(pairs: list[tuple[int, int]]) -> float | None:
    if len(pairs) < 2:
        return None
    x, y = _midranks([a for a, _ in pairs]), _midranks([b for _, b in pairs])
    mx, my = fmean(x), fmean(y)
    sx = sum((v - mx) ** 2 for v in x)
    sy = sum((v - my) ** 2 for v in y)
    if sx == 0 or sy == 0:
        return None
    return sum((a - mx) * (b - my) for a, b in zip(x, y, strict=True)) / math.sqrt(sx * sy)


def agreement(pairs: list[tuple[int, int]], scale_min: int, scale_max: int, *, planned: int) -> dict:
    labels = list(range(scale_min, scale_max + 1))
    return {
        "n_pairs": len(pairs), "planned": planned, "coverage": len(pairs) / planned if planned else None,
        "exact_agreement": exact_agreement(pairs), "cohen_kappa": cohen_kappa(pairs, labels),
        "weighted_kappa_linear": cohen_kappa(pairs, labels, weighted=True), "mae": mean_absolute_error(pairs),
        "spearman": spearman(pairs), "labels": labels, "confusion": confusion(pairs, labels) if pairs else None,
    }


def split_of(source_family: str, seed: int, held_out_percent: int) -> str:
    """Deterministic split by source family, so related cases never fall on both sides."""
    bucket = int(hashlib.sha256(f"{seed}:{source_family}".encode()).hexdigest()[:8], 16) % 100
    return "held_out" if bucket < held_out_percent else "calibration"


def blind_order(item_ids: list[str], seed: int, reviewer: str) -> list[str]:
    """A stable per-reviewer shuffle that carries no information about the run or the judge."""
    return sorted(item_ids, key=lambda item: hashlib.sha256(f"{seed}:{reviewer}:{item}".encode()).hexdigest())
