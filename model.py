"""Speed-optimization model for a fixed itinerary (Seabourn Ovation).

Units: distance NM, time h, speed kn, power kW, SFOC g/kWh, fuel t.
Propulsion power P(v): Eq.(2) of Piispa (2020), valid 8.9-18.0 kn (input data).
Fuel on leg i: F_i(t) = SFOC * (P(d/t) + H) * t / 1e6   (H = constant hotel load, an assumption).
F_i is convex in t on the allowed range, so the problem is solved as a linear program
by replacing F_i with the maximum of tangent lines (exact in the limit, tiny error with 60 tangents).
"""
from dataclasses import dataclass, replace
import numpy as np
from ortools.linear_solver import pywraplp

EF_DIESEL = 3.206  # t CO2 per t fuel, IMO (diesel/gasoil); HFO = 3.114
_A, _B, _C, _E = 4.06, -8.2, -810.0, 5978.9


@dataclass
class Leg:
    seq: int
    from_port: str
    to_port: str
    d_nm: float      # sea distance
    t_ref_h: float   # reference sea time (Table 8)
    v_min: float
    v_max: float
    sfoc: float      # g/kWh
    hs_max_m: float = None  # maximum significant wave height during the leg (m), None if unknown


def power_kw(v):
    """Propulsion power (kW). Eq.(1) up to 8.8 kn, Eq.(2) from 8.9 to 18 kn."""
    v = np.asarray(v, dtype=float)
    return np.where(v <= 8.8, 172.0 * v ** 0.8, _A * v**3 + _B * v**2 + _C * v + _E)


def fuel_t(leg, t, hotel_kw, propulsion_only=False):
    v = leg.d_nm / t
    h = 0.0 if propulsion_only else hotel_kw
    return float(leg.sfoc * (power_kw(v) + h) * t / 1e6)


def _tangents(leg, hotel_kw, n=60):
    s = leg.sfoc / 1e6
    ts = np.linspace(leg.d_nm / leg.v_max, leg.d_nm / leg.v_min, n)
    d = leg.d_nm
    f = s * (_A * d**3 / ts**2 + _B * d**2 / ts + _C * d + (_E + hotel_kw) * ts)
    df = s * (-2 * _A * d**3 / ts**3 - _B * d**2 / ts**2 + _E + hotel_kw)
    return df, f - df * ts  # slope a, intercept b


def weather_vmax(leg, h0_m, slope_kn_per_m):
    """Weather speed cap (modelling ASSUMPTION): above a wave height h0 the maximum speed falls by
    `slope` knots per metre, never below v_min. No wave data -> no cap."""
    h = leg.hs_max_m
    if h is None or h != h or h <= h0_m:
        return leg.v_max
    return max(leg.v_min, leg.v_max - slope_kn_per_m * (h - h0_m))


def with_weather(legs, h0_m, slope_kn_per_m):
    return [replace(l, v_max=weather_vmax(l, h0_m, slope_kn_per_m)) for l in legs]


def optimize(legs, delta_h, hotel_kw, tau_max=None, early_h=None, weather=None):
    """Minimise total sea fuel. Arrival at port k may shift by at most +-delta_h
    (port stays are kept, so shift_k = cumulative sum of (t_i - t_ref_i)).
    early_h: how early an arrival may be (default = delta_h; 0 = never earlier than Table 8).
    tau_max: optional bound on the total shift at the last port (epsilon-constraint)."""
    early = delta_h if early_h is None else early_h
    if weather:
        legs = with_weather(legs, *weather)  # weather = (h0_m, slope_kn_per_m)
    for l in legs:
        if l.v_min < 8.9:
            raise ValueError("Eq.(2) is only valid from 8.9 kn: raise v_min")
    solver = pywraplp.Solver.CreateSolver("GLOP")
    t = [solver.NumVar(l.d_nm / l.v_max, l.d_nm / l.v_min, f"t{l.seq}") for l in legs]
    f = [solver.NumVar(0, solver.infinity(), f"f{l.seq}") for l in legs]
    for l, ti, fi in zip(legs, t, f):
        a, b = _tangents(l, hotel_kw)
        for ak, bk in zip(a, b):
            solver.Add(fi >= ak * ti + bk)
    for k in range(len(legs)):
        shift = sum(t[j] - legs[j].t_ref_h for j in range(k + 1))
        solver.Add(shift <= delta_h); solver.Add(shift >= -early)
    if tau_max is not None:
        solver.Add(sum(t[j] - legs[j].t_ref_h for j in range(len(legs))) <= tau_max)
    solver.Minimize(sum(f))
    status = solver.Solve()
    if status != pywraplp.Solver.OPTIMAL:
        raise RuntimeError(f"No optimal solution (status {status}); the window may be infeasible")
    return [ti.solution_value() for ti in t]


def evaluate(legs, times, hotel_kw):
    """Exact (non-linearised) fuel, time and CO2 for given leg times."""
    rows = []
    for l, ti in zip(legs, times):
        rows.append(dict(seq=l.seq, leg=f"{l.from_port} - {l.to_port}", d_nm=l.d_nm, t_h=ti, v_kn=l.d_nm / ti,
                         fuel_total_t=fuel_t(l, ti, hotel_kw), fuel_prop_t=fuel_t(l, ti, hotel_kw, True)))
    return rows


def totals(rows):
    ft = sum(r["fuel_total_t"] for r in rows); fp = sum(r["fuel_prop_t"] for r in rows)
    return dict(time_h=sum(r["t_h"] for r in rows), fuel_total_t=ft, fuel_prop_t=fp, co2_t=ft * EF_DIESEL)


def run_scenarios(legs, hotel_kw, delta_h, weather=None):
    """Reference (Table 8) and two optimised scenarios, as {name: leg times in h}."""
    out = {"Référence (Table 8)": [l.t_ref_h for l in legs],
           f"Optimisé (±{delta_h:g} h)": optimize(legs, delta_h, hotel_kw)}
    try:
        out["Optimisé, sans arrivée en avance"] = optimize(legs, delta_h, hotel_kw, early_h=0.0)
    except RuntimeError:
        pass  # infeasible for this delta
    if weather and any(l.hs_max_m is not None and l.hs_max_m == l.hs_max_m for l in legs):
        try:
            out[f"Optimisé + météo (±{delta_h:g} h)"] = optimize(legs, delta_h, hotel_kw, weather=weather)
        except RuntimeError:
            pass  # the weather caps make this window infeasible
    return out
