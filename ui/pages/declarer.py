"""Déclarer un sinistre : formulaire guidé, vérifications en direct, analyse puis redirection."""
from datetime import date
from pathlib import PurePosixPath

import streamlit as st

from ui import data, texts
from ui.components import html

st.title("Déclarer un sinistre")
st.markdown("Saisissez la déclaration et joignez les pièces. Les vérifications s'affichent à droite au fur "
            "et à mesure. Les pièces déposées restent sur ce poste (dossier `data/raw/uploads/`).")

policies, _ = data.engine_resources()


def fill_example():
    example = data.EXAMPLE
    st.session_state.update(f_policy=example["policy"], f_date=example["date"], f_kind=example["kind"],
                            f_desc=example["description"], f_amount=example["amount"], use_example_files=True)


def drop_example_files():
    st.session_state["use_example_files"] = False


def policy_label(policy_id):
    policy = policies[policy_id]
    coverage = ", ".join(texts.COVERAGES.get(item, item) for item in policy["coverage"])
    return f"{policy_id} — {coverage} — franchise {texts.eur(policy['deductible_eur'])}"


st.button("Remplir avec un exemple", icon=":material/auto_fix_high:", on_click=fill_example, key="fill_example",
          help="Remplit le formulaire avec un sinistre fictif et joint une photo et un devis d'exemple.")

form_column, check_column = st.columns([3, 2], gap="large")
with form_column:
    st.markdown("#### 1. Le contrat")
    policy_id = st.selectbox(f"Police d'assurance", list(policies), index=None, key="f_policy",
                             format_func=policy_label, placeholder="Choisir la police de l'assuré",
                             help=texts.GLOSSARY["police"])
    st.markdown("#### 2. Le sinistre")
    left, right = st.columns(2)
    with left:
        incident_date = st.date_input("Date du sinistre", value=None, key="f_date", format="DD/MM/YYYY",
                                      min_value=date(2020, 1, 1), max_value=date.today(),
                                      help="Jour où les dommages se sont produits.")
    with right:
        kind = st.selectbox("Type de sinistre", list(texts.INCIDENT_TYPES), index=None, key="f_kind",
                            format_func=texts.INCIDENT_TYPES.get, placeholder="Choisir un type",
                            help="Les collisions et les pannes mécaniques sont traitées automatiquement ; "
                                 "les autres types sont confiés à un gestionnaire.")
    description = st.text_area("Description des faits", key="f_desc", max_chars=1000,
                               placeholder="Ex. : choc latéral en se garant, portière avant gauche enfoncée.",
                               help="Quelques phrases suffisent : circonstances et parties du véhicule touchées.")
    amount = st.number_input("Montant déclaré (en euros)", min_value=0.0, value=None, step=50.0, key="f_amount",
                             format="%.2f", placeholder="Ex. : 1850",
                             help="Montant estimé par l'assuré. Il est comparé au devis.")
    st.markdown("#### 3. Les pièces")
    photos = st.file_uploader("Photos des dommages", type=data.PHOTO_TYPES, accept_multiple_files=True,
                              key="f_photos",
                              help="Formats SVG, JPG ou PNG. Dans cette démonstration, seules les illustrations "
                                   "SVG annotées sont analysées automatiquement.")
    quote = st.file_uploader("Devis de réparation", type=data.QUOTE_TYPES, key="f_quote",
                             help="Fichier texte ou PDF contenant une ligne « Montant total TTC : … EUR ».")
    if st.session_state.get("use_example_files"):
        names = ", ".join(path.name for path in data.EXAMPLE_FILES)
        st.info(f"Pièces d'exemple jointes : {names}.", icon=":material/attach_file:")
        st.button("Retirer les pièces d'exemple", on_click=drop_example_files, key="drop_example",
                  type="tertiary")

# --- Vérifications en direct ---------------------------------------------------------
use_example = bool(st.session_state.get("use_example_files"))
photo_names = [item.name for item in photos or []] + (["exemple.svg"] if use_example else [])
has_quote = quote is not None or use_example
checks = []  # (niveau, message) ; niveau : ok, warn, error


def check(level, message):
    checks.append((level, message))


if policy_id:
    check("ok", "Police sélectionnée.")
else:
    check("error", "Choisissez la police d'assurance.")
if incident_date is None:
    check("error", "Indiquez la date du sinistre.")
elif incident_date > date.today():
    check("error", "La date du sinistre ne peut pas être dans le futur.")
else:
    check("ok", f"Date du sinistre : {incident_date:%d/%m/%Y}.")
    if policy_id:
        policy = policies[policy_id]
        if not policy["effective_from"] <= incident_date.isoformat() <= policy["effective_to"]:
            check("warn", f"La date est hors de la période de validité de la police "
                          f"({texts.date_fr(policy['effective_from'])} – {texts.date_fr(policy['effective_to'])}) : "
                          "le sinistre ne sera probablement pas couvert.")
if not kind:
    check("error", "Choisissez le type de sinistre.")
elif kind not in ("collision", "mechanical_failure"):
    check("warn", "Ce type de sinistre sera examiné par un gestionnaire.")
else:
    check("ok", f"Type : {texts.INCIDENT_TYPES[kind].lower()}.")
if len((description or "").strip()) < 10:
    check("error", "Décrivez les faits en quelques mots (10 caractères minimum).")
else:
    check("ok", "Description renseignée.")
if amount is None or amount <= 0:
    check("error", "Indiquez un montant déclaré supérieur à 0 €.")
else:
    check("ok", f"Montant déclaré : {texts.eur(amount, 2 if amount % 1 else 0)}.")
if not photo_names:
    check("warn", "Aucune photo : le dossier sera confié à un gestionnaire (pièce obligatoire).")
elif any(PurePosixPath(name).suffix.lower() != ".svg" for name in photo_names):
    check("warn", "Les photos JPG ou PNG ne sont pas analysées dans cette démonstration : "
                  "un gestionnaire les examinera.")
else:
    check("ok", f"{len(photo_names)} photo(s) jointe(s).")
if not has_quote:
    check("warn", "Aucun devis : le dossier sera confié à un gestionnaire (pièce obligatoire).")
else:
    check("ok", "Devis joint.")

ICONS = {"ok": ("✓", "#0F5C2A", "Conforme"), "warn": ("!", "#7A4100", "Attention"),
         "error": ("✕", "#9B1C1F", "À corriger")}
blocking = [message for level, message in checks if level == "error"]
with check_column:
    st.markdown("#### Vérifications en direct")
    html('<div class="cs-card" role="list">' + "".join(
        f'<div role="listitem" style="display:flex;gap:.55rem;margin:.35rem 0">'
        f'<span style="color:{ICONS[level][1]};font-weight:700;width:1rem" aria-hidden="true">{ICONS[level][0]}</span>'
        f'<span><span class="cs-muted" style="font-size:.78rem;color:{ICONS[level][1]}">{ICONS[level][2]} · </span>'
        f'{message}</span></div>' for level, message in checks) + "</div>")
    st.markdown(f"Une pièce manquante n'empêche pas l'envoi : le dossier part alors en "
                f"{texts.term('revue humaine')}.", unsafe_allow_html=True)
    if blocking:
        st.caption(f"{len(blocking)} information(s) à compléter avant l'analyse.")
    submitted = st.button("Analyser le dossier", type="primary", icon=":material/play_arrow:",
                          disabled=bool(blocking), key="submit_claim", width="stretch")

if submitted and not blocking:
    values = dict(policy=policy_id, date=incident_date, kind=kind, description=description, amount=amount)
    try:
        with st.spinner("Analyse du dossier en cours…"):
            claim_id, _ = data.submit_claim(values, photos, quote, use_example)
    except OSError:
        st.error("Les pièces n'ont pas pu être enregistrées sur ce poste. Vérifiez l'espace disque et les droits "
                 "d'écriture du dossier data/raw/uploads, puis réessayez.", icon=":material/error:")
    else:
        st.session_state["selected_case"] = claim_id
        st.session_state["use_example_files"] = False
        st.switch_page("ui/pages/resultat.py")
