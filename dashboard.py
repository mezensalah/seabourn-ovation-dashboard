"""Streamlit dashboard: ship, itinerary, constraints, optimization, sensitivity.
Run:  streamlit run dashboard.py
"""
import os
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from dotenv import load_dotenv
from data_source import load_all, legs_from_df
from model import optimize, evaluate, totals, run_scenarios, with_weather

PHOTO = "assets/seabourn_ovation.jpg"
load_dotenv()
HAS_NEO4J = bool(os.getenv("NEO4J_PASSWORD"))  # False on a public deployment: the app then runs on the exported CSV files
st.set_page_config(page_title="Seabourn Ovation – aide à la décision", layout="wide")
st.title("Seabourn Ovation : aide à la décision pour la vitesse par étape")
st.caption("Croisière Barcelone–Lisbonne, mai 2019. Données : graphe Neo4j, construit à partir de la thèse de Piispa (2020).")


@st.cache_data(show_spinner="Chargement des données…")
def get_data(source):
    return load_all(source)


with st.sidebar:
    st.header("Paramètres")
    source = st.radio("Source des données", ["neo4j", "csv"] if HAS_NEO4J else ["csv"],
                      format_func=lambda s: "Neo4j" if s == "neo4j" else "CSV (export du graphe)")
    if not HAS_NEO4J:
        st.caption("Version en ligne : les données sont l’export du graphe Neo4j (mêmes valeurs, même schéma).")
    try:
        data = get_data(source)
    except Exception as e:  # connection or query problem
        st.error(f"Impossible de charger les données ({source}) : {e}")
        st.stop()
    ship, legs_df, regs = data["ship"], data["legs"], data["regs"]
    delta = st.slider("Tolérance d’arrivée ±Δ (h)", 0.5, 6.0, 2.0, 0.5)
    hotel = st.slider("Charge hôtelière (kW)", 2000, 5000, int(ship["hotel_load_kw"]), 250)
    st.caption("Δ et la charge hôtelière sont des hypothèses de modélisation.")
    st.subheader("Météo (hypothèses)")
    use_wx = st.checkbox("Appliquer le plafond de vitesse lié aux vagues", value=True)
    h0 = st.slider("Seuil de hauteur de vagues (m)", 1.0, 4.0, 2.5, 0.25)
    slope = st.slider("Réduction de vitesse (nœuds par m au-dessus du seuil)", 0.0, 4.0, 2.0, 0.5)
    st.caption("Règle illustrative, non issue d’une source : au-delà du seuil, la vitesse maximale baisse linéairement.")

legs = legs_from_df(legs_df, ship)
has_wx = "hs_max_m" in legs_df and legs_df["hs_max_m"].notna().any()
weather = (h0, slope) if (use_wx and has_wx) else None
tab1, tab2, tab3, tab4, tab5 = st.tabs(["Navire", "Itinéraire", "Contraintes", "Optimisation", "Sensibilité"])

with tab1:
    left, right = st.columns([3, 2])
    if os.path.exists(PHOTO):
        left.image(PHOTO, caption="Le Seabourn Ovation. Photo : cruisemapper.com", width="stretch")
    m1, m2 = right.columns(2)
    m1.metric("Longueur", f"{ship['loa_m']} m"); m2.metric("Vitesse de service", f"{ship['service_speed_kn']} nœuds")
    m1.metric("Puissance installée", f"{ship['installed_gen_power_kw']:,} kW".replace(",", " ")); m2.metric("Jauge brute", f"{ship['gross_tonnage']:,} GRT".replace(",", " "))
    labels = {"name": "Nom", "builder": "Chantier", "delivery_date": "Livraison", "loa_m": "Longueur (m)", "beam_m": "Largeur coque (m)",
              "gross_tonnage": "Jauge brute (GRT)", "installed_gen_power_kw": "Puissance installée (kW)", "n_generators": "Nombre de générateurs",
              "gen_power_kw": "Puissance par générateur (kW)", "service_speed_kn": "Vitesse de service (nœuds)", "service_power_kw": "Puissance à la vitesse de service (kW)",
              "trial_speed_kn": "Vitesse d’essai (nœuds)", "sfoc_g_kwh": "Consommation spécifique (g/kWh)", "v_min_kn": "Vitesse minimale du modèle (nœuds)",
              "v_max_kn": "Vitesse maximale du modèle (nœuds)", "hotel_load_kw": "Charge hôtelière supposée (kW)"}
    st.dataframe(pd.DataFrame([(labels[k], str(ship[k])) for k in labels if k in ship], columns=["Paramètre", "Valeur"]), hide_index=True, width="stretch")
    st.caption("Valeurs de la thèse de Piispa (2020). La charge hôtelière et les bornes de vitesse sont des hypothèses du modèle.")

with tab2:
    fig = go.Figure()
    fig.add_trace(go.Scattergeo(lon=list(legs_df.from_lon) + [legs_df.to_lon.iloc[-1]], lat=list(legs_df.from_lat) + [legs_df.to_lat.iloc[-1]],
                                mode="lines+markers", line=dict(width=2, dash="dash", color="#0B7A7A"), marker=dict(size=8, color="#0F2A43"),
                                text=list(legs_df.from_port) + [legs_df.to_port.iloc[-1]], hoverinfo="text", name="Ports"))
    fig.update_geos(lonaxis_range=[-11, 4], lataxis_range=[32, 43], showland=True, landcolor="#EFEFE8", showocean=True, oceancolor="#DCEBF5", showcountries=True)
    fig.update_layout(height=520, margin=dict(l=0, r=0, t=0, b=0), showlegend=False)
    st.plotly_chart(fig, width="stretch")
    st.caption("Lignes droites entre ports (positions approximatives), pas les routes réelles.")
    st.dataframe(legs_df[["seq", "from_port", "to_port", "d_nm", "t_ref_h", "v_ref_kn", "stay_h"]].rename(columns={
        "seq": "Étape", "from_port": "De", "to_port": "À", "d_nm": "Distance en mer (NM)", "t_ref_h": "Durée de référence (h)",
        "v_ref_kn": "Vitesse de référence (nœuds)", "stay_h": "Séjour au port de départ (h)"}), hide_index=True, width="stretch")

with tab3:
    st.subheader("Réglementation")
    st.dataframe(regs, hide_index=True, width="stretch")
    st.caption("Seules les règles en vigueur en mai 2019 s’appliquent à ce voyage : la limite de 3,5 % de soufre. Les règles de 2020 et de 2025 figurent dans le graphe mais ne sont pas appliquées. Aucune limite de vitesse sourcée n’a été trouvée pour cet itinéraire.")
    st.subheader("Zones météo traversées")
    st.dataframe(legs_df[["seq", "wz_id", "wz_lat", "wz_lon"]].rename(columns={"seq": "Étape", "wz_id": "Zone", "wz_lat": "Latitude", "wz_lon": "Longitude"}), hide_index=True)
    if has_wx:
        st.subheader("Vagues pendant chaque étape")
        wdf = legs_df[["seq", "hs_max_m", "hs_mean_m"]].melt("seq", var_name="Mesure", value_name="Hauteur (m)")
        wdf["Mesure"] = wdf["Mesure"].map({"hs_max_m": "Maximale", "hs_mean_m": "Moyenne"})
        fw = px.bar(wdf, x="seq", y="Hauteur (m)", color="Mesure", barmode="group", labels={"seq": "Étape"}, height=340)
        fw.add_hline(y=h0, line_dash="dash", annotation_text="seuil du modèle")
        st.plotly_chart(fw, width="stretch")
        capped = [(l.seq, l.v_max, c.v_max) for l, c in zip(legs, with_weather(legs, h0, slope)) if c.v_max < l.v_max]
        if capped and use_wx:
            for seq, v0, v1 in capped:
                st.warning(f"Étape {seq} : plafond de vitesse météo de {v1:.1f} nœuds (au lieu de {v0:.1f}).")
        elif use_wx:
            st.success("Avec ces hypothèses, aucune étape n’est limitée par les vagues.")
        st.caption("Source : Open-Meteo Marine (ERA5-Ocean, 0,5°), point proche de la route, pendant le passage du navire. Ce sont des données de réanalyse, pas des mesures de bord.")
    else:
        st.info("Les vagues ne sont pas encore chargées. Lance `python fetch_weather.py`, puis charge le fichier dans Neo4j (load_weather.cypher).")
    low = [l for l in legs if l.d_nm / l.t_ref_h < l.v_min]
    for l in low:
        st.warning(f"Étape {l.seq} ({l.from_port} – {l.to_port}) : la vitesse de référence ({l.d_nm / l.t_ref_h:.1f} nœuds) est sous le minimum du modèle ({l.v_min:g} nœuds).")

with tab4:
    try:
        scen = run_scenarios(legs, hotel, delta, weather)
    except RuntimeError as e:
        st.error(f"Pas de solution pour Δ = {delta} h : {e}"); st.stop()
    if weather and not any(n.startswith("Optimisé + météo") for n in scen):
        st.warning("Avec ces plafonds météo, le scénario optimisé n’a pas de solution pour cette tolérance : augmente Δ ou assouplis les hypothèses météo.")
    rows, kpi = {}, []
    for name, times in scen.items():
        ev = evaluate(legs, times, hotel); rows[name] = ev; tt = totals(ev)
        kpi.append(dict(Scénario=name, **{"Carburant total (t)": tt["fuel_total_t"], "dont propulsion (t)": tt["fuel_prop_t"], "CO₂ (t)": tt["co2_t"], "Temps de mer (h)": tt["time_h"]}))
    kdf = pd.DataFrame(kpi); ref = kdf.iloc[0]
    kdf["Variation du carburant"] = (kdf["Carburant total (t)"] / ref["Carburant total (t)"] - 1) * 100
    st.dataframe(kdf.style.format({"Carburant total (t)": "{:.1f}", "dont propulsion (t)": "{:.1f}", "CO₂ (t)": "{:.1f}", "Temps de mer (h)": "{:.1f}", "Variation du carburant": "{:+.1f} %"}), hide_index=True, width="stretch")
    sp = pd.DataFrame([dict(Étape=f"{r['seq']} {r['leg']}", Scénario=n, **{"Vitesse (nœuds)": r["v_kn"]}) for n, ev in rows.items() for r in ev])
    st.plotly_chart(px.bar(sp, x="Étape", y="Vitesse (nœuds)", color="Scénario", barmode="group", height=420), width="stretch")
    ref_t = [l.t_ref_h for l in legs]; first = list(scen)[1]
    shift = pd.DataFrame({"Étape": [l.seq for l in legs], "Arrivée au port suivant, décalage (h)": pd.Series([a - b for a, b in zip(scen[first], ref_t)]).cumsum().round(2)})
    st.caption(f"Décalage d’arrivée du scénario « {first} » par rapport à la Table 8 :")
    st.dataframe(shift.T, width="stretch")
    st.caption("Estimations du modèle (consommation spécifique et charge hôtelière constantes, sans météo, port exclu). Ce ne sont pas des économies réelles.")

with tab5:
    st.subheader("Effet de Δ et de la charge hôtelière sur l’économie de carburant")

    @st.cache_data(show_spinner="Calcul…")
    def sens(_legs, hotels, deltas, key):
        out = []
        for h in hotels:
            for d in deltas:
                try:
                    base = totals(evaluate(_legs, [l.t_ref_h for l in _legs], h)); opt = totals(evaluate(_legs, optimize(_legs, d, h), h))
                    out.append({"Charge hôtelière (kW)": h, "Δ (h)": d, "Carburant total (variation %)": (opt["fuel_total_t"] / base["fuel_total_t"] - 1) * 100,
                                "Carburant propulsion (variation %)": (opt["fuel_prop_t"] / base["fuel_prop_t"] - 1) * 100})
                except RuntimeError:
                    pass
        return pd.DataFrame(out)

    sdf = sens(legs, (3000, 3500, 4500), (1.0, 2.0, 3.0, 6.0), source)
    st.dataframe(sdf.style.format({"Carburant total (variation %)": "{:+.1f}", "Carburant propulsion (variation %)": "{:+.1f}"}), hide_index=True, width="stretch")
    st.caption("Cette analyse ne tient pas compte de la météo. Δ = 0 n’a pas de solution : la vitesse de référence de l’étape 4 est sous le minimum du modèle.")
    st.subheader("Compromis carburant / heure d’arrivée à Lisbonne")
    pts = []
    for tau in [-delta + i * delta / 2 for i in range(5)]:
        try:
            tt = totals(evaluate(legs, optimize(legs, delta, hotel, tau_max=tau), hotel)); pts.append({"Décalage max. à Lisbonne (h)": tau, "Carburant total (t)": tt["fuel_total_t"]})
        except RuntimeError:
            pass
    st.plotly_chart(px.line(pd.DataFrame(pts), x="Décalage max. à Lisbonne (h)", y="Carburant total (t)", markers=True, height=380), width="stretch")
