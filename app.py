"""ClairSinistre — interface Streamlit de VeriClaim (point d'entrée : streamlit run app.py)."""
import streamlit as st

from ui import texts, theme

st.set_page_config(page_title=texts.PRODUCT, page_icon="🛡️", layout="wide",
                   initial_sidebar_state="expanded")

PAGES = {
    "": [
        st.Page("ui/pages/accueil.py", title="Accueil", icon=":material/home:", default=True),
    ],
    "Dossiers": [
        st.Page("ui/pages/declarer.py", title="Déclarer un sinistre", icon=":material/edit_document:"),
        st.Page("ui/pages/resultat.py", title="Résultat d'un dossier", icon=":material/fact_check:"),
        st.Page("ui/pages/revue.py", title="File de revue", icon=":material/inbox:"),
    ],
    "Comprendre": [
        st.Page("ui/pages/performance.py", title="Performance et limites", icon=":material/monitoring:"),
        st.Page("ui/pages/methode.py", title="Méthode", icon=":material/account_tree:"),
    ],
}

page = st.navigation(PAGES)
theme.inject_css()
theme.header()

with st.sidebar:
    st.toggle("Mode expert", key="expert_mode",
              help="Affiche les identifiants techniques, les scores bruts, le contrôle détaillé des "
                   "citations et le registre de preuves au format JSON.")
    st.caption(texts.DISCLAIMER)

page.run()
