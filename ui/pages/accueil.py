"""Accueil : ce que fait ClairSinistre et les chiffres clés de la dernière exécution."""
import streamlit as st

from ui import data, texts, theme
from ui.components import html, kpi_row

st.title("Des sinistres auto analysés, des décisions expliquées")
st.markdown("ClairSinistre lit les pièces d'un dossier (déclaration, photos, devis), applique les règles "
            f"du contrat et propose une décision ou oriente le dossier vers une {texts.term('revue humaine')}. "
            "Chaque conclusion renvoie aux pièces qui la justifient.", unsafe_allow_html=True)
theme.disclaimer()

ICONS = {
    "deposit": ('<svg viewBox="0 0 48 48" width="44" height="44" aria-hidden="true"><rect x="9" y="6" width="26" '
                'height="34" rx="3" fill="#EEF3F8" stroke="#1F4E79" stroke-width="2.5"/><path d="M15 16h14M15 22h14'
                'M15 28h8" stroke="#1F4E79" stroke-width="2.5" stroke-linecap="round"/><circle cx="35" cy="35" r="8" '
                'fill="#1F4E79"/><path d="M35 31v8M31 35h8" stroke="#fff" stroke-width="2.5" stroke-linecap="round"/>'
                '</svg>'),
    "analyse": ('<svg viewBox="0 0 48 48" width="44" height="44" aria-hidden="true"><circle cx="21" cy="21" r="12" '
                'fill="#EEF3F8" stroke="#1F4E79" stroke-width="2.5"/><path d="M30 30l10 10" stroke="#1F4E79" '
                'stroke-width="3.5" stroke-linecap="round"/><path d="M15 22l4 4 8-9" fill="none" stroke="#1F4E79" '
                'stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/></svg>'),
    "decide": ('<svg viewBox="0 0 48 48" width="44" height="44" aria-hidden="true"><path d="M24 6v12" stroke="#1F4E79" '
               'stroke-width="2.5" stroke-linecap="round"/><path d="M24 18L11 30M24 18l13 12" stroke="#1F4E79" '
               'stroke-width="2.5" stroke-linecap="round"/><circle cx="11" cy="35" r="6" fill="#E7F4EA" '
               'stroke="#2E8B47" stroke-width="2.5"/><circle cx="37" cy="35" r="6" fill="#FFF3DF" stroke="#D9822B" '
               'stroke-width="2.5"/></svg>'),
}
STEPS = [
    ("deposit", "Déposer", "Le gestionnaire saisit la déclaration et joint les photos et le devis."),
    ("analyse", "Analyser", "Les pièces sont lues, les faits consignés dans un "
                            f"{texts.term('registre de preuves')}, les {texts.term('clause', 'clauses')} "
                            "du contrat recherchées et les points d'attention relevés."),
    ("decide", "Décider ou orienter", "Décision automatique si tout concorde ; sinon, revue humaine ou "
                                      f"{texts.term('revue de vérification')}, avec les preuves à l'appui."),
]
st.markdown("### Comment ça marche")
html('<div class="cs-how">' + "".join(
    f'<div class="cs-card">{ICONS[key]}<h4><span class="cs-num">{index}</span>{title}</h4>'
    f'<div class="cs-muted" style="font-size:.95rem">{body}</div></div>'
    for index, (key, title, body) in enumerate(STEPS, 1)) + "</div>")

st.markdown("### Chiffres clés de la dernière exécution")
metrics = data.read_result("metrics.json")
scenarios = data.read_result("scenario-evaluation.json")
if not metrics:
    st.info("Aucun résultat publié pour l'instant. Lancez `python run.py --all` pour les produire.",
            icon=":material/info:")
else:
    total = metrics["cases"]
    reviews = metrics["human_reviews"]
    valid = 1 - metrics["invalid_citations"] / total if total else 0
    kpi_row([
        (total, "dossiers de référence traités", "Les quatre dossiers fictifs du kit VeriClaim."),
        (texts.percent((total - reviews) / total), "décidés automatiquement", None),
        (texts.percent(reviews / total), "orientés vers une revue", None),
        (texts.percent(valid), "citations valides", "Aucune décision publiée ne cite une référence invalide."),
    ])
    if scenarios:
        st.caption(f"{metrics['matching_expected']}/{total} dossiers de référence conformes au résultat attendu · "
                   f"{scenarios['passed']}/{scenarios['total']} scénarios complémentaires conformes · "
                   f"temps moyen d'analyse {texts.ms(metrics['mean_ms'])} par dossier.")

st.markdown("### Pour commencer")
columns = st.columns(4)
links = [
    ("ui/pages/declarer.py", "Déclarer un sinistre", ":material/edit_document:"),
    ("ui/pages/resultat.py", "Voir un dossier analysé", ":material/fact_check:"),
    ("ui/pages/revue.py", "Ouvrir la file de revue", ":material/inbox:"),
    ("ui/pages/performance.py", "Performance et limites", ":material/monitoring:"),
]
for column, (target, label, icon) in zip(columns, links, strict=True):
    with column:
        st.page_link(target, label=label, icon=icon, width="stretch")
