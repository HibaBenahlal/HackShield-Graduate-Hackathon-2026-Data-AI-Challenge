"""Composants réutilisables de l'interface (HTML léger + widgets Streamlit)."""
import json
from html import escape
from pathlib import PurePosixPath

import streamlit as st

from . import texts
from .theme import TONES


def html(markup):
    st.markdown(markup, unsafe_allow_html=True)


def expert_mode():
    return bool(st.session_state.get("expert_mode"))


# --- Indicateurs ----------------------------------------------------------------------
def kpi(value, label, help_text=None):
    title = f' title="{escape(help_text)}"' if help_text else ""
    html(f'<div class="cs-kpi"{title}><div class="cs-kpi-value">{escape(str(value))}</div>'
         f'<div class="cs-kpi-label">{label}</div></div>')


def kpi_row(items):
    for column, item in zip(st.columns(len(items)), items, strict=True):
        with column:
            kpi(*item)


# --- Décision -------------------------------------------------------------------------
def decision_card(decision):
    key = texts.outcome_key(decision)
    outcome = texts.OUTCOMES[key]
    ink, background, border = TONES[outcome["tone"]]
    route = texts.ROUTES.get(decision.get("route"), "")
    label = outcome["label"] if route == outcome["label"] else f"{outcome['label']} · {route}"
    extra = ""
    if key == "fraud_review":
        extra = f'<div class="cs-route">{escape(texts.VERIFY_EXPLANATION)}</div>'
    html(
        f'<section class="cs-decision" role="status" aria-label="Décision : {escape(outcome["label"])}" '
        f'style="background:{background};border-color:{border}">'
        f'<div class="cs-icon" aria-hidden="true" style="color:{ink};border-color:{border}">{outcome["icon"]}</div>'
        f'<div><div class="cs-label" style="color:{ink}">{escape(label)}</div>'
        f'<div class="cs-sentence">{escape(texts.decision_sentence(decision))}</div>{extra}</div></section>'
    )


def _attributes(store, evidence_id):
    return next((entry["attributes"] for entry in store["evidences"] if entry["evidence_id"] == evidence_id), {})


def _estimates(store):
    return [entry for entry in store["evidences"] if entry["source_type"] == "pdf"]


def amount_breakdown(decision, store):
    form = _attributes(store, "ev-form-incident")
    policy = _attributes(store, "ev-policy-coverage")
    estimates = _estimates(store)
    quote = estimates[0]["attributes"].get("amount_eur") if estimates else None
    declared = form.get("amount_eur")
    deductible = policy.get("deductible_eur")
    kept = min(quote, declared) if quote is not None and declared is not None else None
    proposed = decision.get("eligible_amount_eur")
    rows = [
        ("Devis de réparation (TTC)", texts.eur(quote) if quote is not None else "non fourni"),
        ("Montant déclaré", texts.eur(declared) if declared is not None else "—"),
        (texts.term("montant retenu", "Montant retenu"), texts.eur(kept) if kept is not None else "—"),
        (texts.term("franchise", "Franchise"), f"− {texts.eur(deductible)}" if deductible is not None else "—"),
    ]
    if proposed is None:
        total = "aucun montant pour l'instant"
    else:
        total = texts.eur(proposed)
    body = "".join(f"<tr><td>{label}</td><td>{escape(value)}</td></tr>" for label, value in rows)
    html(f'<div class="cs-card"><h4>Détail du montant</h4><table class="cs-amounts">{body}'
         f'<tr class="cs-total"><td>Montant proposé</td><td>{escape(total)}</td></tr></table>'
         f'<div class="cs-muted" style="margin-top:.5rem">Montant proposé = montant retenu − franchise, '
         f'uniquement si le sinistre est couvert.</div></div>')


def risk_gauge(decision):
    risk = texts.RISK[decision.get("fraud_risk") or "unknown"]
    ink, background, border = TONES[risk["tone"]]
    score = decision.get("fraud_score")
    low, high = texts.RISK_THRESHOLDS
    segments = (f'<span style="width:{low * 100}%;background:#9BD3A9"></span>'
                f'<span style="width:{(high - low) * 100}%;background:#F5C67A"></span>'
                f'<span style="width:{(1 - high) * 100}%;background:#EE9A9A"></span>')
    if score is None:
        gauge = '<div class="cs-gauge" aria-hidden="true"><span style="width:100%;background:#D5DBE1"></span></div>'
        detail = "Score non calculé"
    else:
        position = min(max(score, 0), 1) * 100
        gauge = (f'<div class="cs-gauge" aria-hidden="true">{segments}'
                 f'<div class="cs-marker" style="left:calc({position}% - 2px)"></div></div>'
                 '<div class="cs-gauge-scale" aria-hidden="true"><span>Faible</span><span>Moyen</span>'
                 '<span>Élevé</span></div>')
        detail = f"score {texts.number(score, 2)} / 1"
    html(f'<div class="cs-card"><h4>{texts.term("niveau de risque", "Niveau de risque")}</h4>'
         f'<span class="cs-pill" style="color:{ink};background:{background};border-color:{border}">'
         f'<span aria-hidden="true">{risk["icon"]}</span>{escape(risk["label"])}</span>'
         f'{gauge}<div class="cs-muted">{escape(risk["help"])} <span style="font-size:.8rem">({detail})</span></div>'
         f'<div class="cs-muted" style="margin-top:.35rem">Un niveau de risque oriente le dossier ; '
         f'il ne prouve rien à lui seul.</div></div>')


def confidence_note(decision):
    value = decision.get("confidence")
    if value is None:
        return
    label = "élevée" if value >= 0.85 else "suffisante" if value >= 0.70 else "insuffisante"
    automatic = decision.get("route") == "automatic"
    rule = " En dessous de 70 %, aucune décision automatique n'est prise." if automatic else ""
    handed_over = ("" if automatic else
                   ' <span class="cs-chip"><span aria-hidden="true">👤</span> '
                   'Décision confiée à un gestionnaire</span>')
    html(f'<div class="cs-muted" style="margin-top:.6rem">'
         f'{texts.term("fiabilité des preuves", "Fiabilité des preuves")} : <b>{label}</b> '
         f'({texts.percent(value)}).{handed_over}{rule}</div>')


# --- Pourquoi ? ------------------------------------------------------------------------
def signal_evidence(code, store):
    """Preuves qui fondent un point d'attention, selon les sources de la règle."""
    ids = []
    for source in texts.SIGNALS[code]["sources"]:
        if source == "form":
            ids.append("ev-form-incident")
        elif source == "policy":
            ids.append("ev-policy-coverage")
        elif source == "pdf":
            ids.extend(entry["evidence_id"] for entry in _estimates(store)[:1])
        elif source == "image":
            ids.extend(entry["evidence_id"] for entry in store["evidences"]
                       if entry["source_type"] == "image" and entry["attributes"].get("severity") != "none")
    known = {entry["evidence_id"] for entry in store["evidences"]}
    return [identifier for identifier in dict.fromkeys(ids) if identifier in known]


def signal_detail(code, store):
    form = _attributes(store, "ev-form-incident")
    policy = _attributes(store, "ev-policy-coverage")
    estimates = _estimates(store)
    quote = estimates[0]["attributes"] if estimates else {}
    if code == "S1":
        return f"Déclaré : {texts.eur(form.get('amount_eur'))} · devis : {texts.eur(quote.get('amount_eur'))}."
    if code == "S7":
        return (f"Devis du {texts.date_fr(quote.get('estimate_date'))} · "
                f"sinistre du {texts.date_fr(form.get('date'))}.")
    if code == "S3":
        images = [entry["attributes"] for entry in store["evidences"] if entry["source_type"] == "image"]
        seen = {key for image in images for key in image.get("zone_keys") or []}
        return (f"Devis : {', '.join(texts.zone_label(k) for k in quote.get('zone_keys') or [])} · "
                f"photo : {', '.join(texts.zone_label(k) for k in seen)}.")
    if code == "S5":
        return (f"Contrat débuté le {texts.date_fr(policy.get('start'))} · "
                f"sinistre du {texts.date_fr(form.get('date'))}.")
    return texts.SIGNALS[code]["rule"]


def evidence_chip(evidence_id, store):
    entry = next((item for item in store["evidences"] if item["evidence_id"] == evidence_id), None)
    if entry is None:
        return ""
    label, icon = texts.SOURCE_TYPES.get(entry["source_type"], ("Pièce", "📎"))
    if evidence_id == "ev-policy-coverage":
        label = "Police"
    suffix = f" · <code>{escape(evidence_id)}</code>" if expert_mode() else ""
    return f'<span class="cs-chip"><span aria-hidden="true">{icon}</span> {escape(label)}{suffix}</span>'


def why_section(decision, store):
    st.markdown("### Pourquoi cette décision ?")
    html(f'<div class="cs-card"><h4>Règle appliquée</h4><p style="margin:0">'
         f'{escape(decision.get("rule_fired") or decision.get("explanation", ""))}</p></div>')
    codes = [signal.split(" ", 1)[0] for signal in decision.get("fraud_signals", [])]
    points = []
    for code in codes:
        if code not in texts.SIGNALS:
            continue
        chips = "".join(evidence_chip(identifier, store) for identifier in signal_evidence(code, store))
        points.append(f'<div class="cs-point"><b>{escape(texts.SIGNALS[code]["title"])}</b>'
                      f'<div class="cs-muted">{escape(signal_detail(code, store))}</div>'
                      f'<div>Appuyé sur : {chips}</div></div>')
    covered_issues = {"Écart important entre déclaration et devis.", "Devis daté avant la date du sinistre."}
    for issue in store["consistency"].get("issues", []):
        if issue in covered_issues:
            continue
        points.append(f'<div class="cs-point"><b>{escape(texts.ISSUES.get(issue, issue))}</b></div>')
    st.markdown("#### Points à vérifier")
    if points:
        html("".join(points))
        st.caption("Ces points décrivent des faits constatés dans les pièces. Ils servent à orienter le dossier "
                   "et ne constituent pas une conclusion sur l'assuré.")
    else:
        st.success("Aucun point d'attention relevé dans les pièces.", icon=":material/check_circle:")
    if expert_mode() and decision.get("fraud_signals"):
        with st.expander("Signaux bruts du moteur (mode expert)"):
            for signal in decision["fraud_signals"]:
                st.code(signal, language=None)


def error_messages(store):
    shown = set()
    for error in store.get("errors", []):
        status = error["status"]
        if status == "needs_human_review" or (status, error.get("source_ref")) in shown:
            continue
        shown.add((status, error.get("source_ref")))
        problem, action = texts.ERRORS.get(status, ("Un problème est survenu pendant l'analyse.",
                                                    "Un gestionnaire doit vérifier le dossier."))
        source = error.get("source_ref")
        where = f" Pièce concernée : {PurePosixPath(source).name}." if source else ""
        technical = f"  \n`{status}` : {error.get('message', '')}" if expert_mode() else ""
        st.warning(f"**{problem}**{where}  \nÀ faire : {action}{technical}", icon=":material/info:")


# --- Preuves ---------------------------------------------------------------------------
def describe_evidence(entry):
    attributes = entry.get("attributes", {})
    kind = entry["source_type"]
    if entry["evidence_id"] == "ev-form-incident":
        incident = texts.INCIDENT_TYPES.get(attributes.get("incident_type"), "type à préciser")
        return (f"Sinistre du {texts.date_fr(attributes.get('date'))}, {incident.lower()}, montant déclaré "
                f"{texts.eur(attributes.get('amount_eur'))}. Description : « {entry['claim']} »")
    if entry["evidence_id"] == "ev-form-fraud-context":
        yes_no = {True: "oui", False: "non", None: "non précisé"}
        return (f"Rapport de police : {yes_no[attributes.get('police_report_filed')]} · "
                f"témoin présent : {yes_no[attributes.get('witness_present')]}.")
    if entry["evidence_id"] == "ev-policy-coverage":
        coverage = ", ".join(texts.COVERAGES.get(item, item) for item in attributes.get("coverage", []))
        return (f"Police valable du {texts.date_fr(attributes.get('start'))} au "
                f"{texts.date_fr(attributes.get('end'))}. Garanties : {coverage}. "
                f"Franchise : {texts.eur(attributes.get('deductible_eur'))}.")
    if kind == "image":
        severity = texts.SEVERITY.get(attributes.get("severity"), "dommage à préciser")
        zones = [texts.zone_label(key) for key in attributes.get("zone_keys") or []]
        if attributes.get("severity") == "none":
            return "Aucun dommage notable visible sur la photo."
        where = f" Zone : {', '.join(zones)}." if zones else ""
        return f"Photo montrant un {severity}.{where}"
    if kind == "pdf":
        parts = [f"Devis de {texts.eur(attributes.get('amount_eur'))} TTC"]
        if attributes.get("estimate_date"):
            parts.append(f"daté du {texts.date_fr(attributes['estimate_date'])}")
        text = ", ".join(parts) + "."
        if attributes.get("zone"):
            text += f" Zone : {attributes['zone']}."
        return text
    return entry["claim"]


def source_label(reference):
    """Nom du fichier source, suivi de l'emplacement dans ce fichier s'il y en a un."""
    path, _, anchor = reference.partition("#")
    name = PurePosixPath(path).name or path
    return f"{name} · {anchor}" if anchor else name


def evidence_cards(store, decision):
    cited = set(decision.get("citations", []))
    entries = [entry for entry in store["evidences"] if "clause_id" not in entry.get("attributes", {})]
    if not entries:
        st.info("Aucune preuve n'a pu être extraite de ce dossier.", icon=":material/info:")
        return
    columns = st.columns(2)
    for index, entry in enumerate(entries):
        label, icon = texts.SOURCE_TYPES.get(entry["source_type"], ("Pièce", "📎"))
        if entry["evidence_id"] == "ev-policy-coverage":
            label = "Police d'assurance"
        source = source_label(entry.get("source_ref", ""))
        confidence = entry.get("confidence", 0)
        badge = ('<span class="cs-badge-ok"><span aria-hidden="true">✓</span>Utilisée pour la décision</span>'
                 if entry["evidence_id"] in cited else '<span class="cs-muted">Non citée</span>')
        expert = (f'<div class="cs-muted"><code>{escape(entry["evidence_id"])}</code></div>'
                  if expert_mode() else "")
        with columns[index % 2]:
            html(f'<article class="cs-ev"><div class="cs-ev-head"><span><span aria-hidden="true">{icon}</span> '
                 f'{escape(label)}</span>{badge}</div>'
                 f'<p><b>Constaté :</b> {escape(describe_evidence(entry))}</p>'
                 f'<div class="cs-muted">{texts.term("fiabilité", "Fiabilité")} : {texts.percent(confidence)}</div>'
                 f'<div class="cs-bar" role="img" aria-label="Fiabilité {texts.percent(confidence)}">'
                 f'<span style="width:{confidence * 100:.0f}%"></span></div>'
                 f'<div class="cs-muted">Source : {escape(source)}</div>{expert}</article>')
            if expert_mode():
                with st.expander("Attributs", expanded=False):
                    st.json(entry.get("attributes", {}))


# --- Clauses ---------------------------------------------------------------------------
def clause_cards(store, report):
    items = [item for item in report["citations"] if item["kind"] == "clause"]
    clause_text = {entry["attributes"]["clause_id"]: entry["claim"] for entry in store["evidences"]
                   if "clause_id" in entry.get("attributes", {})}
    if not items:
        st.info("Aucune clause n'est citée : la décision repose sur l'examen d'un gestionnaire.",
                icon=":material/info:")
        return
    for item in items:
        title, plain = texts.CLAUSES.get(item["citation"], (item["citation"], ""))
        badge = (f'<span class="cs-badge-ok"><span aria-hidden="true">✓</span>Citation vérifiée · '
                 f'niveau {item["level"]}/3</span>' if item["valid"] else
                 f'<span class="cs-badge-ko"><span aria-hidden="true">✕</span>Citation rejetée · '
                 f'niveau {item["level"]}/3</span>')
        levels = "".join(
            f'<span class="{"on" if item["level"] >= level else "off"}">'
            f'{"✓" if item["level"] >= level else "✕"} {level}. {escape(label)}</span>'
            for level, label in texts.CITATION_LEVELS.items())
        html(f'<article class="cs-ev"><div class="cs-ev-head"><span>📜 {escape(item["citation"])} · '
             f'{escape(title)}</span>{badge}</div><p>{escape(plain)}</p>'
             f'<div class="cs-levels" aria-label="Niveaux de contrôle">{levels}</div></article>')
        with st.expander(f"Texte original de la clause {item['citation']} (contrat fictif, en anglais)"):
            st.markdown(clause_text.get(item["citation"], "").split("\n", 1)[-1].strip())
    st.caption(f"Les trois niveaux de contrôle : {texts.term('citation vérifiée', 'citation vérifiée')} "
               "si la référence existe, si son sens est vérifié et si elle est compatible avec la décision.",
               unsafe_allow_html=True)


# --- Parcours --------------------------------------------------------------------------
def timeline(decision):
    latency = decision.get("latency_ms") or {}
    steps = [key for key in texts.STAGES if key in latency]
    if not steps:
        st.info("Les durées d'étape ne sont pas disponibles pour ce dossier.", icon=":material/info:")
        return
    blocks = "".join(
        f'<div class="cs-step"><div class="cs-dot" aria-hidden="true">{index}</div>'
        f'<div class="cs-step-name">{escape(texts.STAGES[key])}</div>'
        f'<div class="cs-step-time">{texts.ms(latency[key])}</div></div>'
        for index, key in enumerate(steps, 1))
    html(f'<div class="cs-timeline" role="list" aria-label="Parcours du dossier">{blocks}</div>')
    st.caption(f"Durée totale de l'analyse : {texts.ms(sum(latency.values()))}, mesurée lors du dernier "
               "traitement de ce dossier (hors démarrage de l'application).")


# --- Lettre ----------------------------------------------------------------------------
def letter_block(result, claim_id):
    st.caption("Projet à relire, compléter et signer par un gestionnaire avant tout envoi.")
    html(f'<div class="cs-letter">{escape(result["letter"])}</div>')
    st.download_button("Télécharger le projet de lettre (.txt)", data=result["letter"].encode("utf-8"),
                       file_name=f"projet-lettre-{claim_id}.txt", mime="text/plain",
                       icon=":material/download:", key=f"letter_{claim_id}")


def expert_panel(result, report):
    st.markdown("#### Contrôle des citations")
    st.dataframe([{"Citation": item["citation"], "Niveau": item["level"], "Valide": item["valid"],
                   "Raison": item["reason"]} for item in report["citations"]],
                 hide_index=True, width="stretch")
    st.markdown("#### Décision (JSON)")
    st.json(result["decision"], expanded=False)
    st.markdown("#### Registre de preuves — EvidenceStore (JSON)")
    st.json(result["evidence_store"], expanded=False)
    st.download_button("Télécharger le résultat complet (JSON)",
                       data=json.dumps(result, indent=2, ensure_ascii=False).encode("utf-8"),
                       file_name=f"{result['decision']['claim_id']}.json", mime="application/json",
                       icon=":material/data_object:", key=f"json_{result['decision']['claim_id']}")
