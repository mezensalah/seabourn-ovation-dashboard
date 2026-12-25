# Seabourn Ovation : aide à la décision pour la vitesse par étape

Projet de recherche opérationnelle (ESSAI, Université de Carthage), Mohamed Mezen Salah.

Tableau de bord Streamlit qui relie un graphe de connaissances Neo4j (navire, ports, étapes, zones météo, réglementations)
à un modèle d'optimisation de la vitesse par étape (OR-Tools). Cas d'étude : croisière Barcelone–Lisbonne, mai 2019.

- `dashboard.py` : interface (navire, itinéraire, contraintes, optimisation, sensibilité)
- `model.py` : modèle mathématique (puissance, consommation, optimisation linéaire par morceaux)
- `data_source.py` : lecture des données (Neo4j ou fichiers CSV du dossier `data`)
- `run.py` : version en ligne de commande
- `fetch_weather.py` : téléchargement des vagues (ERA5-Ocean via Open-Meteo)

Lancer en local : `pip install -r requirements.txt` puis `streamlit run dashboard.py`.
Sans mot de passe Neo4j (fichier `.env`), l'application utilise les fichiers CSV de `data`.

Les résultats sont des estimations du modèle sous hypothèses explicites (consommation spécifique et charge hôtelière constantes) ; ce ne sont pas des économies réelles.
