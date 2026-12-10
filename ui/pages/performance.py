"""Performance et limites : résultats mesurés, latence, benchmarks et limites connues."""
from statistics import mean

import altair as alt
import streamlit as st

from ui import data, texts
from ui.components import kpi_row

BLUE = "#2370cd"
TEXT = "#1B2733"
MUTED = "#52606D"

st.title("Performance et limites")
st.markdown("Chiffres issus des fichiers de `results/`, produits par `python run.py --all` et "
            "`python evaluate.py`. Ils portent sur des données fictives et ne mesurent pas la performance "
            "sur un portefeuille réel.")

metrics = data.read_result("metrics.json")
scenarios = data.read_result("scenario-evaluation.json")
published = {key: value for key, value in data.published_cases().items() if value}
if not metrics or not published:
    st.info("Aucun résultat publié. Lancez `python run.py --all` puis `python evaluate.py`.", icon=":material/info:")
    st.stop()

scenario_reviews = sum(row["actual"][1] != "automatic" for row in scenarios["scenarios"]) if scenarios else 0
kpi_row([
    (f"{metrics['matching_expected']}/{metrics['cases']}", "dossiers de référence conformes", None),
    (f"{scenarios['passed']}/{scenarios['total']}" if scenarios else "—", "scénarios conformes", "Scénarios complémentaires de evaluate.py."),
    (texts.percent(metrics["human_reviews"] / metrics["cases"]), "taux de revue", "Part des dossiers de référence confiés à un gestionnaire."),
    (texts.ms(metrics["mean_ms"]), "temps moyen par dossier", f"p95 : {texts.ms(metrics['p95_ms'])}"),
    ("0 €", "coût d'exécution (local)", "Aucune API payante n'est appelée."),
])

# --- 4 dossiers --------------------------------------------------------------------------
st.markdown("### Les quatre dossiers de référence")
expected = data.expected_results()
LABEL = {"covered": "Couvert", "not_covered": "Non couvert", "undetermined": "Non tranché"}


def outcome(decision_value, route):
    return f"{LABEL.get(decision_value, decision_value)} · {texts.ROUTES.get(route, route)}"


rows = []
for claim_id, result in published.items():
    decision, target = result["decision"], expected[claim_id]
    ok = (decision["decision"] == target["coverage_decision"] and decision["route"] == target["route"]
          and decision["fraud_risk"] == target["fraud_risk"]
          and set(target["required_citations"]) <= set(decision["citations"]))
    rows.append({
        "Dossier": claim_id,
        "Attendu": outcome(target["coverage_decision"], target["route"]),
        "Obtenu": outcome(decision["decision"], decision["route"]),
        "Risque attendu / obtenu": f"{texts.RISK[target['fraud_risk']]['label']} / "
                                   f"{texts.RISK[decision['fraud_risk']]['label']}",
        "Clauses exigées": ", ".join(target["required_citations"]),
        "Montant proposé": texts.eur(decision["eligible_amount_eur"]) if decision["eligible_amount_eur"] is not None else "—",
        "Conforme": "✓ oui" if ok else "✕ non",
    })
st.table(rows, hide_index=True, border="horizontal")

# --- Scénarios ---------------------------------------------------------------------------
SCENARIOS = {
    "date-debut": "Sinistre le premier jour de la garantie",
    "date-fin": "Sinistre le dernier jour de la garantie (devis de test daté après le sinistre)",
    "avant-periode": "Sinistre la veille du début de la garantie",
    "apres-periode": "Sinistre le lendemain de la fin de la garantie",
    "franchise-plafonnee": "Montant déclaré inférieur à la franchise",
    "devis-seul": "Devis fourni, photo absente",
    "devis-absent": "Photo fournie, devis absent",
    "piece-introuvable": "Une pièce référencée est introuvable",
    "ecart-montant": "Montant déclaré très supérieur au devis",
    "panne-sans-piece": "Panne mécanique sans pièce jointe",
    "devis-anterieur": "Devis daté avant le sinistre",
}
if scenarios:
    st.markdown("### Scénarios complémentaires (`evaluate.py`)")
    st.caption("Cas de robustesse construits avec les pièces fictives du kit ; l'attendu est fixé avant l'exécution.")
    st.table([{
        "Scénario": SCENARIOS.get(row["id"], row["id"]),
        "Attendu": outcome(row["expected"][0], row["expected"][1]),
        "Obtenu": outcome(row["actual"][0], row["actual"][1]),
        "Montant attendu / obtenu": f"{texts.eur(row['expected'][2]) if row['expected'][2] is not None else '—'} / "
                                    f"{texts.eur(row['actual'][2]) if row['actual'][2] is not None else '—'}",
        "Citations valides": "✓" if row["valid_citations"] else "✕",
        "Conforme": "✓ oui" if row["matches"] and row["valid_citations"] else "✕ non",
    } for row in scenarios["scenarios"]], hide_index=True, border="horizontal")
    st.caption(f"Taux de revue sur les scénarios : {texts.percent(scenario_reviews / scenarios['total'])} "
               f"({scenario_reviews} sur {scenarios['total']}).")

# --- Latence -----------------------------------------------------------------------------
st.markdown("### Temps de traitement")
stages = [key for key in texts.STAGES if all(key in r["decision"].get("latency_ms", {}) for r in published.values())]
if stages:
    latency = [{"Étape": texts.STAGES[key], "ordre": index,
                "Moyenne (ms)": round(mean(r["decision"]["latency_ms"][key] for r in published.values()), 3),
                "Maximum (ms)": round(max(r["decision"]["latency_ms"][key] for r in published.values()), 3)}
               for index, key in enumerate(stages)]
    left, right = st.columns([3, 2], gap="large")
    with left:
        base = alt.Chart(alt.Data(values=latency)).encode(
            y=alt.Y("Étape:N", sort=alt.SortField("ordre"), title=None,
                    axis=alt.Axis(labelColor=TEXT, labelFontSize=12, labelLimit=220, ticks=False,
                                  domain=False)),
            x=alt.X("Moyenne (ms):Q", title="Durée moyenne (ms)",
                    axis=alt.Axis(labelColor=MUTED, titleColor=MUTED, gridColor="#E4E9EE", domain=False,
                                  tickCount=5)),
            tooltip=[alt.Tooltip("Étape:N"), alt.Tooltip("Moyenne (ms):Q", format=".3f"),
                     alt.Tooltip("Maximum (ms):Q", format=".3f")],
        )
        bars = base.mark_bar(color=BLUE, cornerRadiusEnd=4, size=16)
        labels = base.mark_text(align="left", dx=5, color=TEXT, fontSize=12).encode(
            text=alt.Text("Moyenne (ms):Q", format=".2f"))
        chart = (bars + labels).properties(
            height=260, title=alt.Title("Durée moyenne par étape, 4 dossiers de référence (ms)",
                                        color=TEXT, fontSize=14, anchor="start"))
        st.altair_chart(chart.configure_view(stroke=None), width="stretch")
    with right:
        st.markdown(f"- Moyenne par dossier : **{texts.ms(metrics['mean_ms'])}**\n"
                    f"- p95 : **{texts.ms(metrics['p95_ms'])}**\n"
                    f"- Maximum : **{texts.ms(metrics['max_ms'])}**")
        st.caption("La lecture des pièces domine : le premier dossier lit les fichiers à froid. Les temps excluent "
                   "le démarrage de l'application et l'écriture des fichiers de résultats.")
        with st.expander("Tableau des durées par étape"):
            st.table([{k: v for k, v in row.items() if k != "ordre"} for row in latency],
                         hide_index=True, border="horizontal")

# --- XGBoost -----------------------------------------------------------------------------
bench = data.read_result("fraud-benchmark.json")
if bench:
    st.markdown("### Modèle de risque XGBoost (jeu public Fraud Oracle)")
    (tn, fp), (fn, tp) = bench["confusion_matrix"]
    cells = [
        {"Classe réelle": "Négative", "Prédiction": "Prédit négatif", "Dossiers": tn},
        {"Classe réelle": "Négative", "Prédiction": "Prédit positif", "Dossiers": fp},
        {"Classe réelle": "Positive", "Prédiction": "Prédit négatif", "Dossiers": fn},
        {"Classe réelle": "Positive", "Prédiction": "Prédit positif", "Dossiers": tp},
    ]
    for cell in cells:
        cell["Nombre"] = texts.number(cell["Dossiers"])
    left, right = st.columns([2, 3], gap="large")
    with left:
        peak = max(cell["Dossiers"] for cell in cells)
        heat = alt.Chart(alt.Data(values=cells)).encode(
            x=alt.X("Prédiction:N", title=None, axis=alt.Axis(labelAngle=0, labelColor=TEXT, ticks=False, domain=False)),
            y=alt.Y("Classe réelle:N", title="Classe réelle", axis=alt.Axis(labelColor=TEXT, titleColor=MUTED,
                                                                            ticks=False, domain=False)),
            tooltip=[alt.Tooltip("Classe réelle:N"), alt.Tooltip("Prédiction:N"), alt.Tooltip("Nombre:N", title="Dossiers")],
        )
        rects = heat.mark_rect(stroke="#FFFFFF", strokeWidth=2, cornerRadius=4).encode(
            color=alt.Color("Dossiers:Q", scale=alt.Scale(range=["#cce3fd", "#0e3d7e"], domain=[0, peak]),
                            legend=None))
        values = heat.mark_text(fontSize=16, fontWeight="bold").encode(
            text=alt.Text("Nombre:N"),
            color=alt.condition(alt.datum.Dossiers > peak / 2, alt.value("#FFFFFF"), alt.value(TEXT)))
        st.altair_chart((rects + values).properties(
            height=220, title=alt.Title(f"Matrice de confusion, {texts.number(bench['test'])} dossiers de test",
                                        color=TEXT, fontSize=14, anchor="start")).configure_view(stroke=None),
            width="stretch")
        st.caption("Positif : sinistre étiqueté « fraude » dans le jeu public. Variables : rapport de police, "
                   "témoin, délai entre souscription et déclaration.")
    with right:
        st.markdown(
            f"- ROC-AUC : **{texts.number(bench['roc_auc'], 3)}**, soit l'équivalent d'un tirage au hasard (0,5).\n"
            f"- Rappel : **{texts.percent(bench['recall'], 1)}**, obtenu en signalant presque tout : "
            f"**{texts.number(fp)} faux positifs** sur {texts.number(tn + fp)} dossiers négatifs.\n"
            f"- Précision : **{texts.percent(bench['precision'], 1)}** ; F1 : **{texts.number(bench['f1'], 3)}**.\n"
            f"- Découpage : {texts.number(bench['train'])} dossiers d'apprentissage, "
            f"{texts.number(bench['validation'])} pour choisir le seuil, {texts.number(bench['test'])} de test.")
        st.info("Lecture honnête : avec ces trois variables, le modèle ne distingue pas les dossiers. Il n'est "
                "donc pas utilisé par défaut ; l'orientation repose sur des règles explicables, et un point "
                "d'attention déclenche une vérification, jamais une conclusion.", icon=":material/info:")

# --- Vision ------------------------------------------------------------------------------
vision = data.read_result("vision-comparison.json")
if vision:
    st.markdown("### Analyse des photos (VehiDE)")
    names = {"yolov8": "YOLOv8n, ajusté une époque (64 images)", "yolo_world": "YOLO-World, sept invites"}
    st.table([{"Détecteur": names.get(key, key), "mAP@50": texts.number(value["map50"], 6),
                   "mAP@50–95": texts.number(value["map50_95"], 6)} for key, value in vision.items()],
                 hide_index=True, border="horizontal")
    st.caption("Mesures sur les mêmes 16 photos de validation locale (échelle 0 à 1). Les deux détecteurs restent "
               "très loin d'un usage réel : les photos JPG ou PNG sont donc confiées à un gestionnaire. "
               "Les illustrations SVG du kit sont lues à partir de leur description.")

# --- Coût et limites ---------------------------------------------------------------------
st.markdown("### Coût")
st.markdown("**0 € par dossier en mode de base** : tout s'exécute en local (règles, recherche BM25, lettre "
            "par modèle de texte), sans API payante. Le coût machine d'une exécution avec les modèles optionnels "
            "n'a pas été mesuré.")
st.markdown("### Limites connues")
st.markdown("""
- **Données fictives** : quatre dossiers de référence et onze scénarios construits avec les mêmes pièces ;
  aucune conclusion possible sur les faux positifs en production.
- **Contrat de cinq clauses** : le contrôle du sens des clauses est adapté à ce contrat fictif et ne se
  généralise pas sans corpus annoté.
- **Photos réelles** : la détection de dommages n'est pas assez fiable ; les photos sont confiées à un gestionnaire.
- **Niveau de risque** : score de règles, non calibré ; il oriente un dossier et ne prouve rien.
- **Lettre** : modèle de texte simple, à relire et compléter par un gestionnaire.
- **Dates des devis** : seule la ligne « Date du devis » est lue ; un devis sans date ne déclenche pas le contrôle S7.
""")
