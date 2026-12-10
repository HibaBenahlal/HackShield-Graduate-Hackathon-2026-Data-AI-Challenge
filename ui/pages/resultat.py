"""Résultat d'un dossier : décision, montant, raisons, risque, preuves, clauses, parcours et lettre."""
import streamlit as st

from ui import components as ui
from ui import data, texts

st.title("Résultat d'un dossier")

cases = data.all_cases()
options = list(cases)
requested = st.query_params.get("dossier")
if requested in options and requested != st.session_state.get("linked_case"):
    st.session_state["selected_case"] = st.session_state["linked_case"] = requested
selected = st.session_state.get("selected_case")
if selected not in options:
    selected = options[0]


def remember_choice():
    st.session_state["selected_case"] = st.session_state["case_picker"]


picker, origin_column = st.columns([3, 2], vertical_alignment="bottom")
with picker:
    claim_id = st.selectbox("Dossier à consulter", options, index=options.index(selected), key="case_picker",
                            on_change=remember_choice,
                            format_func=lambda item: f"{item} — {cases[item][0].lower()}")
with origin_column:
    st.caption("Les dossiers de démonstration sont fictifs. Les dossiers déposés apparaissent ici après analyse.")

result = data.result_for(claim_id)
if result is None:
    st.error("Ce dossier est introuvable. Il a peut-être été supprimé du poste. Choisissez un autre dossier "
             "ou déposez-le à nouveau depuis la page « Déclarer un sinistre ».", icon=":material/error:")
    st.stop()

decision, store = result["decision"], result["evidence_store"]
report = data.report_for(result)

ui.decision_card(decision)
ui.error_messages(store)

left, right = st.columns([3, 2], gap="large")
with left:
    ui.amount_breakdown(decision, store)
with right:
    ui.risk_gauge(decision)
    ui.confidence_note(decision)

ui.why_section(decision, store)

tabs = ["Preuves", "Clauses citées", "Parcours du dossier", "Projet de lettre"]
if ui.expert_mode():
    tabs.append("Mode expert")
panels = st.tabs(tabs)
with panels[0]:
    st.markdown(f"Faits extraits des pièces et consignés dans le {texts.term('registre de preuves')}. "
                "La décision s'appuie uniquement sur ces éléments.", unsafe_allow_html=True)
    ui.evidence_cards(store, decision)
with panels[1]:
    ui.clause_cards(store, report)
with panels[2]:
    ui.timeline(decision)
with panels[3]:
    ui.letter_block(result, claim_id)
if ui.expert_mode():
    with panels[4]:
        ui.expert_panel(result, report)
