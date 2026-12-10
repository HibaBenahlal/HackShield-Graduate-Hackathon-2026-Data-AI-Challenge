"""File de revue : dossiers à examiner, triés par priorité, avec actions de démonstration."""
from html import escape

import streamlit as st

from ui import data, texts
from ui.components import html
from ui.theme import TONES

st.title("File de revue")
st.markdown(f"Dossiers qui attendent un gestionnaire : {texts.term('revue humaine')} ou "
            f"{texts.term('revue de vérification')}. Les plus prioritaires sont en haut "
            "(niveau de risque, pièces manquantes).", unsafe_allow_html=True)
st.caption("Démonstration : les actions sont seulement enregistrées sur ce poste "
           "(results/tmp/review_log.json). Aucun message n'est envoyé.")


def reason(result):
    decision, store = result["decision"], result["evidence_store"]
    codes = [signal.split(" ", 1)[0] for signal in decision.get("fraud_signals", [])]
    material = [code for code in codes if texts.SIGNALS.get(code, {}).get("material")]
    if decision["route"] == "fraud_review" and (material or codes):
        main = texts.SIGNALS[(material or codes)[0]]["title"]
        others = len(codes) - 1
        return main + (f" (+ {others} autre{'s' if others > 1 else ''} point{'s' if others > 1 else ''})"
                       if others > 0 else "")
    missing = [texts.MISSING_DOCUMENTS.get(item, item) for item in decision.get("missing_documents", [])]
    if missing:
        return "Pièce manquante : " + " et ".join(missing)
    if any(error["status"] not in ("needs_human_review",) for error in store.get("errors", [])):
        return "Une pièce n'a pas pu être lue ou les informations sont incomplètes"
    return decision.get("rule_fired") or "Examen par un gestionnaire"


def record(claim_id, action):
    entry = data.log_review_action(claim_id, action)
    st.toast(f"{claim_id} : {entry['label'].lower()} (démonstration).", icon=":material/check:")


queue = data.review_queue()
log = data.read_review_log()
if not queue:
    st.success("Aucun dossier en attente. Tous les dossiers analysés ont reçu une décision automatique.",
               icon=":material/inbox:")
    st.stop()

routes = {"human_review": texts.ROUTES["human_review"], "fraud_review": texts.ROUTES["fraud_review"]}
filters = st.columns(3)
with filters[0]:
    chosen_routes = st.multiselect("Type de revue", list(routes), default=list(routes), format_func=routes.get,
                                   key="queue_routes")
with filters[1]:
    risks = st.multiselect("Niveau de risque", list(texts.RISK), default=list(texts.RISK),
                           format_func=lambda key: texts.RISK[key]["label"], key="queue_risks")
with filters[2]:
    hide_done = st.toggle("Masquer les dossiers déjà traités", key="queue_hide_done")

rows = []
for row in queue:
    decision = row["result"]["decision"]
    action = data.last_review_action(row["claim_id"], log)
    if decision["route"] not in chosen_routes or (decision.get("fraud_risk") or "unknown") not in risks:
        continue
    if hide_done and action:
        continue
    rows.append((row, decision, action))

st.markdown(f"**{len(rows)} dossier(s) affiché(s)** sur {len(queue)} en attente.")
if not rows:
    st.info("Aucun dossier ne correspond aux filtres choisis.", icon=":material/filter_alt_off:")
    st.stop()

st.table(
    [{
        "Priorité": row["priority_label"],
        "Dossier": row["claim_id"],
        "Orientation": ("🔍 " if decision["route"] == "fraud_review" else "👤 ") + texts.ROUTES[decision["route"]],
        "Motif": reason(row["result"]),
        "Risque": texts.RISK[decision.get("fraud_risk") or "unknown"]["label"],
        "Pièces manquantes": ", ".join(texts.MISSING_DOCUMENTS.get(item, item)
                                       for item in decision.get("missing_documents", [])) or "aucune",
        "Statut": f"{action['label']} le {action['at'][:10]}" if action else "À traiter",
    } for row, decision, action in rows],
    hide_index=True, border="horizontal",
)

st.markdown("### Traiter un dossier")
for row, decision, action in rows:
    claim_id = row["claim_id"]
    outcome = texts.OUTCOMES[decision["route"]]
    ink, background, border = TONES[outcome["tone"]]
    with st.container(border=True):
        html(f'<div style="display:flex;justify-content:space-between;gap:1rem;flex-wrap:wrap">'
             f'<b style="font-size:1.05rem">{claim_id}</b>'
             f'<span class="cs-pill" style="color:{ink};background:{background};border-color:{border}">'
             f'<span aria-hidden="true">{outcome["icon"]}</span>{outcome["label"]}</span></div>'
             f'<div style="margin:.35rem 0">Motif : {escape(reason(row["result"]))}</div>'
             f'<div class="cs-muted">Priorité {row["priority_label"].lower()} · risque '
             f'{texts.RISK[decision.get("fraud_risk") or "unknown"]["label"].lower()}</div>')
        buttons = st.columns(4)
        labels = {"validate": ("Valider l'orientation", ":material/check:"),
                  "request": ("Demander une pièce", ":material/attach_file_add:"),
                  "expert": ("Transmettre à un expert", ":material/engineering:")}
        for column, (key, (label, icon)) in zip(buttons, labels.items()):
            with column:
                st.button(label, icon=icon, key=f"review_{key}_{claim_id}", width="stretch",
                          on_click=record, args=(claim_id, key))
        with buttons[3]:
            if st.button("Ouvrir le dossier", icon=":material/open_in_new:", key=f"open_{claim_id}",
                         type="tertiary", width="stretch"):
                st.session_state["selected_case"] = claim_id
                st.switch_page("ui/pages/resultat.py")
        if action:
            st.markdown(f":green[**Statut : {action['label']}**] le {action['at'][:10]} à {action['at'][11:16]} "
                        "— enregistré pour la démonstration.")
        else:
            st.caption("Statut : à traiter.")
