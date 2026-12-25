"""Downloads hourly wave data for the 9 weather zones and summarises it per leg.
Run from the optimizer folder (needs internet):  python fetch_weather.py
Reads : data/weather_zones.csv, data/legs.csv
Writes: data/leg_weather.csv  (leg_id, zone_id, hs_max_m, hs_mean_m, swell_max_m, n_hours, n_missing)
Source: Open-Meteo Marine API, model era5_ocean (ERA5-Ocean, 0.5 deg, hourly, UTC; covers 1940 to present).
The model must be requested explicitly: the default model selection has no data for 2019. Values are model reanalysis, not ship observations.
"""
import pandas as pd
import requests

zones = pd.read_csv("data/weather_zones.csv").set_index("id")
legs = pd.read_csv("data/legs.csv")
series = {}
for zid, z in zones.iterrows():
    r = requests.get("https://marine-api.open-meteo.com/v1/marine", params={
        "latitude": z.lat, "longitude": z.lon, "start_date": "2019-05-05", "end_date": "2019-05-15",
        "hourly": "wave_height,swell_wave_height", "models": "era5_ocean", "timezone": "UTC"}, timeout=60)
    r.raise_for_status()
    js = r.json()
    df = pd.DataFrame(js["hourly"]); df["time"] = pd.to_datetime(df["time"]); series[zid] = df
    print(f"{zid}: asked ({z.lat}, {z.lon}) -> grid cell ({js['latitude']}, {js['longitude']}), {len(df)} hourly values, {df['wave_height'].isna().sum()} missing")

rows = []
for leg in legs.itertuples():
    df = series[leg.weather_zone]
    t0 = pd.to_datetime(leg.depart_faop_utc).tz_localize(None); t1 = pd.to_datetime(leg.arrive_eop_utc).tz_localize(None)
    w = df[(df["time"] >= t0.floor("h")) & (df["time"] <= t1.ceil("h"))]
    rows.append(dict(leg_id=leg.id, zone_id=leg.weather_zone, hs_max_m=w["wave_height"].max(), hs_mean_m=w["wave_height"].mean(),
                     swell_max_m=w["swell_wave_height"].max(), n_hours=len(w), n_missing=int(w["wave_height"].isna().sum())))
out = pd.DataFrame(rows).round(2)
out.to_csv("data/leg_weather.csv", index=False)
print("\n", out.to_string(index=False))
if out["hs_max_m"].isna().any():
    print("\nWARNING: some legs have no wave data (the sampling point may be on land). Tell me which legs.")
