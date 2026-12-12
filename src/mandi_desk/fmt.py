"""Number formatting shared by the tools and the number check (no data access)."""
from __future__ import annotations

EPS = 1e-6


def num(x):
    if x is None:
        return None
    if isinstance(x, (int,)) and not isinstance(x, bool):
        return x
    r = round(float(x), 2)
    return int(round(r)) if abs(r - round(r)) < EPS else r


def rs(x) -> str:
    """Indian grouping: 350964 -> 3,50,964."""
    neg = x < 0
    v = num(abs(x))
    s = f"{v}" if isinstance(v, int) else f"{v:.2f}"
    whole, _, frac = s.partition(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        whole = ",".join(parts + [tail])
    return ("−" if neg else "") + "₹" + whole + (("." + frac) if frac else "")
