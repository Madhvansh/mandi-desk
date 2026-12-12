"""A small evaluator for the formulas our workbooks use, so tests can check the live sheet against the tool
without LibreOffice. Supports cell refs, ranges, + - * /, comparisons, and the functions below."""
import re
import statistics

REF = r"(?:(\w+)!)?\$?([A-Z]{1,2})\$?(\d+)"


class Book:
    def __init__(self, wb):
        self.wb, self.memo = wb, {}

    def value(self, sheet: str, col: str, row: int):
        key = (sheet, col, row)
        if key not in self.memo:
            v = self.wb[sheet][f"{col}{row}"].value
            self.memo[key] = self.eval(sheet, v[1:]) if isinstance(v, str) and v.startswith("=") else v
        return self.memo[key]

    def rng(self, sheet, c, r1, r2):
        return [self.value(sheet, c, r) for r in range(r1, r2 + 1)]

    def eval(self, sheet: str, f: str):
        expr = re.sub(REF + r":\$?([A-Z]{1,2})\$?(\d+)",
                      lambda m: f"_rng({(m.group(1) or sheet)!r}, {m.group(2)!r}, {m.group(3)}, {m.group(5)})", f)
        expr = re.sub(r"(?<![\w'\"])" + REF + r"(?![\w(])",
                      lambda m: f"_val({(m.group(1) or sheet)!r}, {m.group(2)!r}, {m.group(3)})", expr)
        expr = expr.replace("<>", "!=")
        expr = re.sub(r"(?<![<>!=])=(?!=)", "==", expr)
        env = {"_val": self.value, "_rng": self.rng,
               "SUM": lambda *a: sum(_flat(a)), "MEDIAN": lambda *a: statistics.median(_flat(a)),
               "AVERAGE": lambda *a: statistics.mean(_flat(a)), "COUNT": lambda *a: sum(1 for x in _flat(a) if isinstance(x, (int, float))),
               "COUNTIF": lambda r, v: sum(1 for x in r if x == v), "INT": lambda x: int(x // 1),
               "LARGE": lambda r, k: sorted((x for x in r if isinstance(x, (int, float))), reverse=True)[k - 1],
               "IF": lambda c, a, b: a if c else b, "NA": lambda: float("nan")}
        return eval(expr, {"__builtins__": {}}, env)


def _flat(a):
    out = []
    for x in a:
        out += _flat(x) if isinstance(x, (list, tuple)) else [x]
    return [x for x in out if isinstance(x, (int, float))]
