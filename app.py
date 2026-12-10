"""Démo Streamlit des dossiers synthétiques."""
import streamlit as st

from vericlaim.core import cases, index_contract, policy_index, process


st.set_page_config(page_title="VeriClaim", page_icon="🚘")
st.title("VeriClaim")
claims = {claim["claim_id"]: claim for claim in cases()}
choice = st.selectbox("Dossier de démonstration", list(claims))
if st.button("Analyser le dossier", type="primary") or st.session_state.get("result_id") == choice:
    st.session_state["result_id"] = choice
    result = process(claims[choice], policy_index(), index_contract())
    decision = result["decision"]
    st.subheader({"covered": "Couvert", "not_covered": "Non couvert",
                  "undetermined": "À vérifier"}[decision["decision"]])
    st.write(decision["explanation"])
    st.write("Traitement", {"automatic": "Automatique", "human_review": "Revue humaine",
                            "fraud_review": "Revue fraude"}[decision["route"]])
    score = decision["fraud_score"]
    st.metric("Score de risque", "Non évaluable" if score is None else f"{score:.2f} / 1")
    for signal in decision["fraud_signals"]:
        st.write(signal)
    overview, proof, letter = st.tabs(["Dossier", "Preuves et clauses", "Projet de lettre"])
    overview.json(claims[choice])
    for entry in result["evidence_store"]["evidences"]:
        if entry["evidence_id"] in decision["citations"] or entry["attributes"].get("clause_id") in decision["citations"]:
            proof.markdown(f"**{entry['evidence_id']}**")
            proof.write(entry["claim"])
            proof.caption(entry["source_ref"])
    with proof.expander("EvidenceStore complet"):
        st.json(result["evidence_store"])
    letter.text(result["letter"])
