"""Méthode : parcours, modules, points d'attention, clauses et principe de l'arbitre aveugle."""
import streamlit as st

from ui import texts
from ui.components import html

st.title("Méthode")
st.markdown("Comment ClairSinistre passe des pièces d'un dossier à une décision vérifiable.")

st.markdown("### Le parcours d'un dossier")
FLOW = ["Dossier déposé", "Validation", "Lecture des pièces", "Registre de preuves", "Évaluation du risque",
        "Recherche des clauses", "Arbitre", "Contrôle des citations", "Décision ou revue", "Projet de lettre"]
html('<div class="cs-flow" role="list" aria-label="Parcours d\'un dossier">' + '<span class="cs-arrow" aria-hidden="true">→</span>'.join(
    f'<span class="cs-box" role="listitem">{step}</span>' for step in FLOW) + "</div>")
st.caption("Chaque étape est du code déterministe : aucun modèle de langage ne choisit les contrôles à effectuer.")

st.markdown("### Rôle de chaque module")
st.table([
    {"Module": "vericlaim/core.py", "Rôle": "Chaîne de production : validation, extraction des pièces, points "
                                            "d'attention, arbitrage et contrôle des citations."},
    {"Module": "vericlaim/zones.py", "Rôle": "Traduit les zones du véhicule (« portière avant gauche ») en codes "
                                             "communs et teste si deux zones se touchent."},
    {"Module": "vericlaim/retrieval.py", "Rôle": "Recherche les clauses pertinentes du contrat (BM25)."},
    {"Module": "vericlaim/citations.py", "Rôle": "Contrôle des citations en trois niveaux."},
    {"Module": "vericlaim/llm.py", "Rôle": "Projet de lettre (modèle de texte ; ton optionnel via Ollama local)."},
    {"Module": "vericlaim/agents/ + inspect_claim.py", "Rôle": "Outil d'inspection détaillée de l'extraction, "
                                                               "hors chaîne de décision."},
    {"Module": "run.py / evaluate.py", "Rôle": "Exécution des dossiers de référence et des scénarios, métriques."},
    {"Module": "app.py + ui/", "Rôle": "Cette interface."},
], hide_index=True, border="horizontal")

st.markdown("### Les points d'attention et leur poids")
st.markdown(f"Chaque point d'attention ajoute son poids au {texts.term('niveau de risque')} (plafonné à 1). "
            "Ils ne s'appliquent qu'aux collisions accompagnées d'un devis. Un point marqué « contradiction » "
            f"suffit à déclencher une {texts.term('revue de vérification')}.", unsafe_allow_html=True)
st.table([{"Code": code, "Point d'attention": signal["title"], "Règle": signal["rule"],
               "Poids": texts.number(signal["weight"], 2),
               "Contradiction": "oui" if signal["material"] else "non"}
              for code, signal in texts.SIGNALS.items()],
             hide_index=True, border="horizontal")
low, high = texts.RISK_THRESHOLDS
st.markdown(f"Niveau de risque : **faible** sous {texts.number(low, 2)}, **moyen** de {texts.number(low, 2)} à "
            f"{texts.number(high, 2)}, **élevé** à partir de {texts.number(high, 2)}, **non évaluable** sans devis "
            "ni constat. Un dossier à risque élevé ou contradictoire part en revue de vérification ; un risque moyen "
            "part en revue humaine.")
st.markdown("La **fiabilité des preuves** vaut (moyenne + minimum) / 2 des fiabilités des preuves citées, "
            "multipliée par (1 − risque / 2). Elle mesure les preuves, pas la certitude de la décision. "
            "Sous 70 %, aucune décision automatique n'est prise.")

st.markdown("### Les cinq clauses du contrat fictif")
for clause_id, (title, plain) in texts.CLAUSES.items():
    st.markdown(f"**{clause_id} · {title}** — {plain}")

st.markdown("### Contrôle des citations")
for level, label in texts.CITATION_LEVELS.items():
    st.markdown(f"{level}. **{label}**")
st.caption("Exemples de rejet : une décision « couvert » qui cite la clause de vérification (C-04), une décision "
           "« couvert » sans devis, un refus qui cite la franchise (C-05), une clause inexistante (C-09). "
           "Une décision rejetée part en revue humaine.")

st.markdown("### Ce que l'arbitre voit, et ce qu'il ne voit pas")
sees, blind = st.columns(2)
with sees:
    st.markdown("**Il voit** :material/visibility:\n"
                "- le registre de preuves : faits extraits, source et fiabilité de chacun ;\n"
                "- les clauses retrouvées dans le contrat ;\n"
                "- les points d'attention et les incohérences relevées.")
with blind:
    st.markdown("**Il ne voit pas** :material/visibility_off:\n"
                "- les photos, devis et formulaires bruts ;\n"
                "- aucune donnée hors du dossier ;\n"
                "- aucun texte libre généré par un modèle de langage.")
st.caption("Un test rejoue l'arbitre sur le seul registre de preuves et vérifie qu'il produit la même décision.")

st.markdown("### Équipe Data Nomads")
st.markdown(" · ".join(texts.TEAM) + " — prototype réalisé pour le défi VeriClaim (HackShield 2026).")
