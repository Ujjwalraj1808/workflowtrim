"""Agreement statistics for the independent validation (no project dependencies, unit-tested)."""
import math
from collections import Counter

Z = 1.959964


def raw_agreement(a, b):
    return sum(x == y for x, y in zip(a, b)) / len(a)


def cohen_kappa(a, b):
    """Cohen's kappa for two raters; None when chance agreement is 1 (a single label used)."""
    n = len(a)
    po = raw_agreement(a, b)
    ca, cb = Counter(a), Counter(b)
    pe = sum((ca[c] / n) * (cb[c] / n) for c in set(ca) | set(cb))
    return None if pe == 1 else (po - pe) / (1 - pe)


def gwet_ac1(a, b):
    """Gwet's AC1 for two raters: stable when one label dominates (where kappa collapses)."""
    n = len(a)
    cats = sorted(set(a) | set(b))
    q = len(cats)
    po = raw_agreement(a, b)
    if q < 2:
        return 1.0
    pi = {c: (sum(x == c for x in a) + sum(y == c for y in b)) / (2 * n) for c in cats}
    pe = sum(p * (1 - p) for p in pi.values()) / (q - 1)
    return None if pe == 1 else (po - pe) / (1 - pe)


def fleiss_kappa(rows):
    """rows: list of tuples with the labels of the raters for each item (same number of raters)."""
    n_items = len(rows)
    m = len(rows[0])
    cats = sorted({x for r in rows for x in r})
    counts = [[sum(x == c for x in r) for c in cats] for r in rows]
    p_i = [(sum(c * c for c in row) - m) / (m * (m - 1)) for row in counts]
    p_bar = sum(p_i) / n_items
    p_j = [sum(row[k] for row in counts) / (n_items * m) for k in range(len(cats))]
    pe = sum(p * p for p in p_j)
    return None if pe == 1 else (p_bar - pe) / (1 - pe)


def wilson(k, n):
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    c = (p + Z * Z / (2 * n)) / (1 + Z * Z / n)
    h = Z * math.sqrt(p * (1 - p) / n + Z * Z / (4 * n * n)) / (1 + Z * Z / n)
    return c - h, c + h


def clopper_pearson_upper(k, n, alpha=0.05):
    """One-sided upper bound of a proportion k/n (exact); with k = 0 it is about 3/n."""
    from scipy.stats import beta
    return 1.0 if k >= n else float(beta.ppf(1 - alpha, k + 1, n - k))


def majority(labels):
    """Majority of an odd number of labels, or None on a tie."""
    c = Counter(labels).most_common()
    return c[0][0] if len(c) == 1 or c[0][1] > c[1][1] else None
