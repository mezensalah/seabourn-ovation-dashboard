"""Reads the optimizer inputs: from Neo4j (query Q5) or from legs.csv (offline test)."""
import os
import pandas as pd
from model import Leg

Q5 = """
MATCH (s:Ship {name:'Seabourn Ovation'})-[:SAILS]->(r:Route)-[h:HAS_LEG]->(l:Leg)
MATCH (l)-[:DEPARTS_FROM]->(a:Port), (l)-[:ARRIVES_AT]->(b:Port)
OPTIONAL MATCH (l)-[c:CROSSES]->(:WeatherZone)
RETURN h.seq AS seq, l.id AS id, a.name AS from_port, b.name AS to_port, c.hs_max_m AS hs_max_m,
       l.sea_distance_nm AS d_nm, l.sea_hours_ref AS t_ref_h,
       s.v_min_kn AS v_min, s.v_max_kn AS v_max, s.sfoc_g_kwh AS sfoc, s.hotel_load_kw AS hotel_kw
ORDER BY seq
"""


def from_neo4j():
    from dotenv import load_dotenv
    from neo4j import GraphDatabase
    load_dotenv()
    uri = os.getenv("NEO4J_URI", "neo4j://127.0.0.1:7687")
    auth = (os.getenv("NEO4J_USER", "neo4j"), os.getenv("NEO4J_PASSWORD", ""))
    with GraphDatabase.driver(uri, auth=auth) as driver:
        driver.verify_connectivity()
        records, _, _ = driver.execute_query(Q5, database_=os.getenv("NEO4J_DATABASE", "neo4j"))
    rows = [r.data() for r in records]
    return _build(rows)


def from_csv(path="legs.csv", weather_path="data/leg_weather.csv"):
    df = pd.read_csv(path)
    hs = {}
    if os.path.exists(weather_path):
        hs = dict(zip(*(pd.read_csv(weather_path)[c] for c in ("leg_id", "hs_max_m"))))
    rows = [dict(seq=int(r.seq), from_port=r.from_port, to_port=r.to_port, d_nm=r.sea_distance_nm,
                 t_ref_h=r.sea_hours_ref, v_min=9.0, v_max=17.9, sfoc=217.0, hotel_kw=3500.0, hs_max_m=hs.get(r.id)) for r in df.itertuples()]
    return _build(rows)


def _num(x):
    return None if x is None or x != x else float(x)


def _build(rows):
    if len(rows) != 9:
        raise ValueError(f"Expected 9 legs, got {len(rows)}")
    legs = [Leg(int(r["seq"]), r["from_port"], r["to_port"], float(r["d_nm"]), float(r["t_ref_h"]),
                float(r["v_min"]), float(r["v_max"]), float(r["sfoc"]), _num(r.get("hs_max_m"))) for r in rows]
    return legs, float(rows[0]["hotel_kw"])


# ---------------------------------------------------------------------------
# Data for the dashboard (graph tabs). Neo4j is the main source; CSV is an offline fallback.
# ---------------------------------------------------------------------------
SHIP_CSV = dict(name="Seabourn Ovation", builder="Fincantieri", delivery_date="2018-04-30", loa_m=210.5, beam_m=28.0,
                gross_tonnage=41700, installed_gen_power_kw=23040, n_generators=4, gen_power_kw=5760,
                service_speed_kn=15.0, service_power_kw=5650, trial_speed_kn=18.6, sfoc_g_kwh=217,
                v_min_kn=9.0, v_max_kn=17.9, hotel_load_kw=3500)

Q_SHIP = "MATCH (s:Ship {name:'Seabourn Ovation'}) RETURN properties(s) AS p"
Q_LEGS = """
MATCH (r:Route)-[h:HAS_LEG]->(l:Leg)
MATCH (l)-[:DEPARTS_FROM]->(a:Port), (l)-[:ARRIVES_AT]->(b:Port), (l)-[c:CROSSES]->(w:WeatherZone)
RETURN h.seq AS seq, l.id AS id, a.name AS from_port, a.lat AS from_lat, a.lon AS from_lon,
       b.name AS to_port, b.lat AS to_lat, b.lon AS to_lon, l.sea_distance_nm AS d_nm,
       l.sea_hours_ref AS t_ref_h, l.speed_ref_kn AS v_ref_kn, l.stay_at_from_port_h AS stay_h,
       w.id AS wz_id, w.lat AS wz_lat, w.lon AS wz_lon, c.hs_max_m AS hs_max_m, c.hs_mean_m AS hs_mean_m
ORDER BY seq
"""
Q_REGS = """
MATCH (g:Regulation) OPTIONAL MATCH (g)-[:APPLIES_TO]->(x)
RETURN g.id AS id, g.name AS name, g.limit_value AS limit_value, g.unit AS unit,
       toString(g.valid_from) AS valid_from, toString(g.valid_to) AS valid_to, g.source AS source, count(x) AS n_targets
ORDER BY id
"""


def _neo4j_query(query):
    from dotenv import load_dotenv
    from neo4j import GraphDatabase
    load_dotenv()
    auth = (os.getenv("NEO4J_USER", "neo4j"), os.getenv("NEO4J_PASSWORD", ""))
    with GraphDatabase.driver(os.getenv("NEO4J_URI", "neo4j://127.0.0.1:7687"), auth=auth) as driver:
        records, _, _ = driver.execute_query(query, database_=os.getenv("NEO4J_DATABASE", "neo4j"))
    return [r.data() for r in records]


def load_all(source, data_dir="data"):
    """Returns dict(ship, legs, regs, source) for the dashboard."""
    if source == "neo4j":
        ship = {k: str(v) if hasattr(v, "iso_format") else v for k, v in _neo4j_query(Q_SHIP)[0]["p"].items()}
        legs = pd.DataFrame(_neo4j_query(Q_LEGS))
        regs = pd.DataFrame(_neo4j_query(Q_REGS))
    else:
        ports = pd.read_csv(f"{data_dir}/ports.csv").set_index("name")
        raw = pd.read_csv(f"{data_dir}/legs.csv"); wz = pd.read_csv(f"{data_dir}/weather_zones.csv").set_index("id")
        legs = pd.DataFrame(dict(seq=raw.seq, id=raw.id, from_port=raw.from_port, to_port=raw.to_port,
                                 from_lat=raw.from_port.map(ports.lat), from_lon=raw.from_port.map(ports.lon),
                                 to_lat=raw.to_port.map(ports.lat), to_lon=raw.to_port.map(ports.lon),
                                 d_nm=raw.sea_distance_nm, t_ref_h=raw.sea_hours_ref, v_ref_kn=raw.speed_ref_kn,
                                 stay_h=raw.stay_at_from_port_h, wz_id=raw.weather_zone,
                                 wz_lat=raw.weather_zone.map(wz.lat), wz_lon=raw.weather_zone.map(wz.lon)))
        wpath = f"{data_dir}/leg_weather.csv"
        if os.path.exists(wpath):
            lw = pd.read_csv(wpath).set_index("leg_id")
            legs["hs_max_m"] = legs["id"].map(lw.hs_max_m); legs["hs_mean_m"] = legs["id"].map(lw.hs_mean_m)
        else:
            legs["hs_max_m"] = None; legs["hs_mean_m"] = None
        regs = pd.read_csv(f"{data_dir}/regulations.csv")[["id", "name", "limit_value", "unit", "valid_from", "valid_to", "source"]]
        regs["n_targets"] = None
        ship = dict(SHIP_CSV)
    return dict(ship=ship, legs=legs, regs=regs, source=source)


def legs_from_df(df, ship):
    return [Leg(int(r.seq), r.from_port, r.to_port, float(r.d_nm), float(r.t_ref_h), float(ship["v_min_kn"]),
                float(ship["v_max_kn"]), float(ship["sfoc_g_kwh"]), _num(getattr(r, "hs_max_m", None))) for r in df.itertuples()]
