"""The exact assignment equals brute force (every assignment) on random small cases."""
import itertools, random
import pytest
from mandi_desk.solver import solve, split_loads

def brute(loads, value, mandis, origin, cap, km):
    best = None
    for combo in itertools.product(mandis, repeat=len(loads)):
        if cap is not None and any(combo.count(m) > cap for m in set(combo) if m != origin):
            continue
        vals = [value(m, q) for m, q in zip(combo, loads)]
        if any(v is None for v in vals):
            continue
        total = round(sum(vals), 6)
        if best is None or total > best[0]:
            best = (total, [combo])
        elif total == best[0]:
            best[1].append(combo)
    return best

def test_split_loads():
    assert split_loads(230, 100) == [100, 100, 30]
    assert split_loads(160, 70) == [70, 70, 20]
    assert split_loads(140, 70) == [70, 70]
    assert split_loads(20, 70) == [20]

@pytest.mark.parametrize("seed", range(200))
def test_exact_equals_brute_force(seed):
    rnd = random.Random(seed)
    names = ["H"] + [f"M{i}" for i in range(rnd.randint(1, 5))]
    cap = rnd.choice([1, 2, None])
    cap_q = rnd.choice([50, 70, 100])
    n_full = rnd.randint(0, 3)
    rem = rnd.choice([0, 0, rnd.randint(1, cap_q - 1)])
    if n_full == 0 and rem == 0:
        rem = rnd.randint(1, cap_q)
    loads = [cap_q] * n_full + ([rem] if rem else [])
    price = {m: rnd.randint(1800, 2400) for m in names}
    km = {m: (0 if m == "H" else rnd.randint(5, 150)) for m in names}
    inelig = {(m, q) for m in names[1:] for q in set(loads) if rnd.random() < 0.15}
    def value(m, q):
        if (m, q) in inelig:
            return None
        return q * price[m] - (0 if m == "H" else 80 * km[m])
    total, assign = solve(loads, value, names, "H", cap, km)
    bt, bcombos = brute(loads, value, names, "H", cap, km)
    assert round(total, 6) == bt
    if len(bcombos) == 1:
        assert tuple(assign) == bcombos[0]

def test_greedy_trap():
    """The review's hand case: two 70 q loads and a 20 q tail, one load per outside yard."""
    gain70 = {"H": 0, "A": 6600, "B": 6500, "C": 6420}
    gain20 = {"H": 0, "A": 1600, "B": 1000, "C": 920}
    value = lambda m, q: (gain70 if q == 70 else gain20)[m]
    km = {"H": 0, "A": 5, "B": 15, "C": 16}
    total, assign = solve([70, 70, 20], value, ["H", "A", "B", "C"], "H", 1, km)
    assert total == 14520 and assign == ["B", "C", "A"]      # greedy (A, B, then C for the tail) gives 14,020
    total_uncapped, _ = solve([70, 70, 20], value, ["H", "A", "B", "C"], "H", None, km)
    assert total_uncapped == 14800                             # the cap costs 280


@pytest.mark.parametrize("seed", range(150))
def test_runner_up_and_drop_margin_against_brute_force(seed):
    from mandi_desk.solver import solve_all, drop_margin
    rnd = random.Random(1000 + seed)
    names = ["H"] + [f"M{i}" for i in range(rnd.randint(1, 4))]
    cap = rnd.choice([1, 2, None])
    cap_q = 70
    loads = [cap_q] * rnd.randint(0, 3)
    rem = rnd.choice([0, 20, 35])
    if rem or not loads:
        loads.append(rem or 20)
    price = {m: rnd.randint(1900, 2300) for m in names}
    km = {m: (0 if m == "H" else rnd.randint(5, 150)) for m in names}
    def make_value(drop_m=None, d=0.0):
        def value(m, q):
            p = price[m] - (d if m == drop_m else 0.0)
            return q * p - (0 if m == "H" else 80 * km[m])
        return value
    value = make_value()
    sol = solve_all(loads, value, names, "H", cap, km)
    # runner-up equals the best brute-force plan whose multiset of (mandi, qty) differs
    allp = []
    for combo in itertools.product(names, repeat=len(loads)):
        if cap is not None and any(combo.count(m) > cap for m in set(combo) if m != "H"):
            continue
        allp.append((round(sum(value(m, q) for m, q in zip(combo, loads)), 6), tuple(sorted(zip(combo, loads)))))
    allp.sort(key=lambda t: -t[0])
    best_pairs = tuple(sorted(zip(sol.best.assign, loads)))
    others = [t for t in allp if t[1] != best_pairs]
    if others:
        assert sol.runner_up is not None and abs(sol.runner_up.total - others[0][0]) < 1e-6
    # drop margin: just below it the plan keeps its quantity there, just above it sends less
    for m in set(sol.best.assign) - {"H"}:
        d = drop_margin(loads, value, names, "H", cap, km, m)
        if d is None:
            continue
        q_star = sum(q for mm, q in zip(sol.best.assign, loads) if mm == m)
        above = solve_all(loads, make_value(m, d + 0.01), names, "H", cap, km).best
        assert sum(q for mm, q in zip(above.assign, loads) if mm == m) < q_star
        if d > 0.02:
            below_v = make_value(m, d - 0.01)
            below_best = max(round(sum(below_v(mm, q) for mm, q in zip(c, loads)), 6)
                             for c in itertools.product(names, repeat=len(loads))
                             if cap is None or all(c.count(x) <= cap for x in set(c) if x != "H"))
            kept = round(sum(below_v(mm, q) for mm, q in zip(sol.best.assign, loads)), 6)
            assert abs(kept - below_best) < 1e-6
