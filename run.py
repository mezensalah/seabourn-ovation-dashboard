"""Usage:
  python run.py --source csv                     (offline test, no database)
  python run.py --source neo4j --delta 2         (reads the graph)
  python run.py --source neo4j --sensitivity     (table for several windows and hotel loads)
  python run.py --source neo4j --pareto          (fuel versus total arrival shift)
"""
import argparse, os
import pandas as pd
from data_source import from_csv, from_neo4j
from model import optimize, evaluate, totals


def report(legs, hotel, delta, early=None, weather=None):
    base = evaluate(legs, [l.t_ref_h for l in legs], hotel)
    opt = evaluate(legs, optimize(legs, delta, hotel, early_h=early, weather=weather), hotel)
    tb, to = totals(base), totals(opt)
    df = pd.DataFrame({"seq": [r["seq"] for r in base], "leg": [r["leg"] for r in base],
                       "v_ref_kn": [r["v_kn"] for r in base], "v_opt_kn": [r["v_kn"] for r in opt],
                       "t_ref_h": [r["t_h"] for r in base], "t_opt_h": [r["t_h"] for r in opt],
                       "fuel_ref_t": [r["fuel_total_t"] for r in base], "fuel_opt_t": [r["fuel_total_t"] for r in opt]})
    return df, tb, to


def pct(a, b):
    return (b / a - 1) * 100


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--source", choices=["csv", "neo4j"], default="csv")
    p.add_argument("--delta", type=float, default=2.0, help="arrival tolerance (h)")
    p.add_argument("--hotel", type=float, default=None, help="hotel load (kW); default = value in the graph")
    p.add_argument("--no-early", action="store_true", help="forbid arriving earlier than Table 8")
    p.add_argument("--weather", action="store_true", help="apply the wave-height speed cap")
    p.add_argument("--wave-threshold", type=float, default=2.5, help="wave height (m) above which speed is capped (assumption)")
    p.add_argument("--wave-slope", type=float, default=2.0, help="speed cap reduction (kn per m above the threshold) (assumption)")
    p.add_argument("--sensitivity", action="store_true")
    p.add_argument("--pareto", action="store_true")
    a = p.parse_args()
    legs, hotel_graph = from_csv() if a.source == "csv" else from_neo4j()
    hotel = a.hotel if a.hotel is not None else hotel_graph
    os.makedirs("outputs", exist_ok=True)

    if a.sensitivity:
        rows = []
        for h in (3000, 3500, 4500):
            for d in (0, 1, 2, 3, 6):
                try:
                    _, tb, to = report(legs, h, d)
                except RuntimeError:
                    # e.g. delta = 0: the Table 8 speed of a leg can lie below v_min (leg 4 at 8.3 kn < 9 kn)
                    rows.append(dict(hotel_kw=h, delta_h=d, note="infeasible (a reference speed is outside [v_min, v_max])"))
                    continue
                rows.append(dict(hotel_kw=h, delta_h=d, fuel_ref_t=tb["fuel_total_t"], fuel_opt_t=to["fuel_total_t"],
                                 change_total_pct=pct(tb["fuel_total_t"], to["fuel_total_t"]),
                                 change_prop_pct=pct(tb["fuel_prop_t"], to["fuel_prop_t"])))
        out = pd.DataFrame(rows); print(out.round(2).to_string(index=False)); out.to_csv("outputs/sensitivity.csv", index=False)
        return
    if a.pareto:
        rows = []
        for tau in (-a.delta, -a.delta / 2, 0, a.delta / 2, a.delta):
            try:
                t = optimize(legs, a.delta, hotel, tau_max=tau)
            except RuntimeError:
                rows.append(dict(max_total_shift_h=tau, note="infeasible")); continue
            tt = totals(evaluate(legs, t, hotel))
            rows.append(dict(max_total_shift_h=tau, total_time_h=tt["time_h"], fuel_total_t=tt["fuel_total_t"], co2_t=tt["co2_t"]))
        out = pd.DataFrame(rows); print(out.round(2).to_string(index=False)); out.to_csv("outputs/pareto.csv", index=False)
        return

    wx = (a.wave_threshold, a.wave_slope) if a.weather else None
    df, tb, to = report(legs, hotel, a.delta, early=0.0 if a.no_early else None, weather=wx)
    print(f"Source: {a.source} | arrival tolerance +-{a.delta} h{' (never earlier)' if a.no_early else ''} | hotel load {hotel:.0f} kW\n")
    print(df.round(2).to_string(index=False))
    print(f"\nBaseline (Table 8 speeds): fuel {tb['fuel_total_t']:.1f} t (propulsion {tb['fuel_prop_t']:.1f} t), CO2 {tb['co2_t']:.1f} t, sea time {tb['time_h']:.1f} h")
    print(f"Optimized               : fuel {to['fuel_total_t']:.1f} t (propulsion {to['fuel_prop_t']:.1f} t), CO2 {to['co2_t']:.1f} t, sea time {to['time_h']:.1f} h")
    print(f"Change: total fuel {pct(tb['fuel_total_t'], to['fuel_total_t']):+.1f} %, propulsion fuel {pct(tb['fuel_prop_t'], to['fuel_prop_t']):+.1f} %")
    print("\nModel estimates under stated assumptions (constant SFOC, constant hotel load, no weather); not real savings.")
    df.to_csv("outputs/result.csv", index=False)


if __name__ == "__main__":
    main()
