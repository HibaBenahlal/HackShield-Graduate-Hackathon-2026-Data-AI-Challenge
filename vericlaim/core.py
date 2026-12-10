"""Traitement reproductible des dossiers automobiles synthétiques."""
import json
import re
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from math import isfinite
from pathlib import Path
from xml.etree import ElementTree

from jsonschema import Draft202012Validator

from .agents.document_agent import find_date
from .citations import supports_clause
from .llm import letter_for
from .retrieval import retrieve
from .zones import normalize_zones

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
PACK = DATA / "synthetic-dataset"
IMAGE_TYPES = {".svg", ".jpg", ".jpeg", ".png", ".webp"}


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


STORE_VALIDATOR = Draft202012Validator(load(ROOT / "contracts/evidence-store.schema.json"))


def money(value):
    result = Decimal(str(value))
    if not result.is_finite() or result < 0 or not isfinite(float(result)):
        raise ValueError("Montant invalide")
    return result


def evidence(name, kind, source, statement, confidence=1.0, **attributes):
    return dict(evidence_id=f"ev-{name}", source_type=kind, source_ref=source,
                claim=statement, confidence=confidence, attributes=attributes)


def extract_attachment(path, source, index, detector=None):
    suffix = path.suffix.lower()
    if suffix == ".svg":
        root = ElementTree.parse(path).getroot()
        title = root.findtext("{*}title", "")
        description = root.findtext("{*}desc", "")
        if not description:
            raise ValueError("SVG sans description")
        severity = "none" if "sans dommage" in title.lower() else (
            "moderate" if "zone rouge" in description.lower() else "unknown")
        zones = normalize_zones(f"{title} {description}")
        return [evidence(f"image-{index}", "image", source, description, 0.9,
                         severity=severity, zone=next(iter(zones), None), zones=zones,
                         method="svg_annotation")]
    if suffix in IMAGE_TYPES:
        from PIL import Image
        with Image.open(path) as photo:
            photo.verify()
        if detector is None:
            raise ValueError("Poids YOLO requis pour analyser une photo")
        predictions = detector.predict(str(path), verbose=False)[0]
        return [evidence(f"image-{index}-{n}", "image", source,
                         f"Dommage détecté : {predictions.names[int(box.cls.item())]}.",
                         float(box.conf.item()), damage_type=predictions.names[int(box.cls.item())],
                         bbox_xyxy=box.xyxy[0].tolist(), severity="unknown", method="yolo")
                for n, box in enumerate(predictions.boxes, 1)]
    if suffix == ".txt":
        document = path.read_text(encoding="utf-8-sig")
    elif suffix == ".pdf":
        from pypdf import PdfReader
        from pypdf.errors import PyPdfError
        try:
            document = "\n".join(page.extract_text() or "" for page in PdfReader(path).pages)
        except PyPdfError as error:
            raise ValueError("Devis PDF illisible") from error
    else:
        raise ValueError("Type de pièce non pris en charge")
    match = re.search(r"^\s*Montant total TTC\s*:\s*(\d[\d \u00a0\u202f]*(?:[.,]\d{1,2})?)\s*(?:EUR|€)\s*$",
                      document, re.IGNORECASE | re.MULTILINE)
    if not match:
        raise ValueError("Montant TTC introuvable")
    amount = money(re.sub(r"\s", "", match[1]).replace(",", "."))
    zone = re.search(r"^Zone\s*:\s*(.+)$", document, re.MULTILINE)
    estimate_date = find_date(document)
    return [evidence(f"pdf-estimate-{index}", "pdf", source, f"Devis TTC : {amount} EUR.",
                     0.99, amount_eur=float(amount), zone=zone[1].strip() if zone else None,
                     estimate_date=estimate_date[0].isoformat() if estimate_date else None)]


def index_contract(pack=PACK):
    path = pack / "contracts/auto-policy-synthetic.md"
    text = path.read_text(encoding="utf-8-sig")
    sections = list(re.finditer(r"^## Clause (C-\d+)\b.*$", text, re.MULTILINE))
    return {section[1]: text[section.start():sections[index + 1].start()
                            if index + 1 < len(sections) else len(text)].strip()
            for index, section in enumerate(sections)}


def evidence_for_claim(claim, policies, directory=PACK, detector=None):
    entries, errors = [], []
    claim_id = claim.get("claim_id", "unknown")
    domain = claim.get("domain", "auto")
    try:
        if not isinstance(claim_id, str) or not claim_id.strip() or domain != "auto":
            raise ValueError("Identifiant ou domaine invalide")
        incident = claim["incident"]
        reported = money(incident.get("estimated_amount_eur", claim.get("estimated_amount_eur")))
        incident_date = date.fromisoformat(incident["date"])
        description = incident["description"]
        if not isinstance(description, str) or not description.strip():
            raise ValueError("Description de l'incident invalide")
        kind = incident.get("type") or ("collision" if "choc" in description.lower() else "unknown")
        policy_id = claim.get("policy_id") or claim.get("policy", {}).get("policy_id")
        policy = policies[policy_id]
        start = date.fromisoformat(policy["effective_from"])
        end = date.fromisoformat(policy["effective_to"])
        deductible = money(policy["deductible_eur"])
        attachments = claim["attachments"]
        if not isinstance(attachments, list) or start > end or not isinstance(policy["coverage"], list):
            raise ValueError("Police ou pièces invalides")
    except (ValueError, KeyError, TypeError, AttributeError, ArithmeticError) as error:
        errors.append(dict(status="invalid_input", message=str(error)))
        return entries, errors
    form_source = f"claims.json#{claim_id}/incident" if directory == PACK else f"{claim_id}#/incident"
    entries.append(evidence("form-incident", "form", form_source, description,
                            date=str(incident_date), incident_type=kind, amount_eur=float(reported),
                            declared_at=claim.get("declared_at")))
    report, witness = claim.get("police_report_filed"), claim.get("witness_present")
    if any(isinstance(value, bool) for value in (report, witness)):
        entries.append(evidence("form-fraud-context", "form", form_source.rsplit("/", 1)[0],
                                "Contexte déclaré : rapport de police et présence d'un témoin.",
                                police_report_filed=report, witness_present=witness))
    entries.append(evidence("policy-coverage", "contract", f"policies.json#{policy_id}",
                            f"Garanties et franchise de la police {policy_id}.", coverage=policy["coverage"],
                            start=str(start), end=str(end), deductible_eur=float(deductible)))
    for index, attachment in enumerate(attachments, 1):
        source = attachment.get("path") if isinstance(attachment, dict) else attachment
        if not isinstance(source, str) or not source:
            errors.append(dict(status="invalid_input", message="Référence de pièce invalide"))
            continue
        path = (directory / source).resolve()
        if not path.is_relative_to(DATA.resolve()):
            errors.append(dict(status="invalid_input", message="Pièce hors du dossier data"))
            continue
        try:
            entries.extend(extract_attachment(path, source, index, detector))
        except (OSError, ValueError, ImportError, ElementTree.ParseError) as error:
            status = "low_quality" if path.suffix.lower() in IMAGE_TYPES else "extraction_failed"
            errors.append(dict(status=status, source_ref=source, message=str(error)))
    return entries, errors


def assess(entries, errors):
    indexed = {entry["evidence_id"]: entry for entry in entries}
    form = indexed.get("ev-form-incident", {}).get("attributes", {})
    policy = indexed.get("ev-policy-coverage", {}).get("attributes", {})
    estimates = [entry for entry in entries if entry["source_type"] == "pdf"]
    images = [entry for entry in entries if entry["source_type"] == "image"]
    signals, issues, references = [], [], []
    score = 0.0
    if estimates and form.get("incident_type") == "collision" and policy:
        estimate = estimates[0]["attributes"]["amount_eur"]
        declared = form["amount_eur"]
        description = indexed["ev-form-incident"]["claim"].lower()
        if declared > estimate * 1.3:
            score += 0.35
            signals.append(f"S1 : montant déclaré {declared:g} EUR contre un devis de {estimate:g} EUR.")
            references.extend(["ev-form-incident", estimates[0]["evidence_id"]])
            issues.append("Écart important entre déclaration et devis.")
        if "major" in description and any(image["attributes"]["severity"] == "moderate" for image in images):
            score += 0.20
            signals.append("S2 : dommage déclaré majeur et illustration décrivant un dommage modéré.")
            references.extend(image["evidence_id"] for image in images if image["attributes"]["severity"] == "moderate")
            references.append("ev-form-incident")
        if any(word in description for word in ("overnight", "alleged", "sans témoin")):
            score += 0.10
            signals.append("S4 : déclaration nocturne ou incertaine.")
            references.append("ev-form-incident")
        age = (date.fromisoformat(form["date"]) - date.fromisoformat(policy["start"])).days
        if 0 <= age < 183:
            score += 0.10
            signals.append("S5 : incident moins de 183 jours après le début de la garantie.")
            references.extend(["ev-policy-coverage", "ev-form-incident"])
        if form["declared_at"]:
            try:
                delay = (date.fromisoformat(form["declared_at"][:10]) - date.fromisoformat(form["date"])).days
            except (ValueError, TypeError):
                delay = 0
            if delay > 7:
                score += 0.10
                signals.append("S6 : déclaration plus de sept jours après l'incident.")
                references.append("ev-form-incident")
        early_estimates = [item for item in estimates
                           if (estimate_date := item["attributes"].get("estimate_date"))
                           and estimate_date < form["date"]]
        if early_estimates:
            score += 0.25
            issues.append("Un devis est daté avant le sinistre.")
            references.append("ev-form-incident")
            for item in early_estimates:
                estimate_date = item["attributes"]["estimate_date"]
                signals.append(f"S7 : devis du {estimate_date} ({item['source_ref']}) "
                               f"antérieur au sinistre du {form['date']} "
                               f"({indexed['ev-form-incident']['source_ref']}).")
                references.append(item["evidence_id"])
    if len({item["attributes"]["amount_eur"] for item in estimates}) > 1:
        issues.append("Plusieurs devis indiquent des montants différents.")
        references.extend(item["evidence_id"] for item in estimates)
    if not estimates:
        issues.append("Devis exploitable manquant.")
    if not images:
        issues.append("Image avec constat exploitable manquante.")
    status = "inconsistent" if estimates and len(issues) > int(not images) else (
        "ambiguous" if issues or errors else "consistent")
    return {"score": round(min(score, 1), 2), "signals": signals, "evidence_ids": list(dict.fromkeys(references)),
            "assessable": bool(estimates and form and policy), "method": "rules"}, {"status": status, "issues": issues}


def arbitrate(store):
    entries = {entry["evidence_id"]: entry for entry in store["evidences"]}
    form = entries.get("ev-form-incident", {}).get("attributes", {})
    policy = entries.get("ev-policy-coverage", {}).get("attributes", {})
    estimates = [entry for entry in entries.values() if entry["source_type"] == "pdf"]
    images = [entry for entry in entries.values() if entry["source_type"] == "image"]
    fraud = store["fraud"]
    score = fraud["score"] if fraud["assessable"] else None
    risk = "unknown" if score is None else "high" if score >= .5 else "medium" if score >= .3 else "low"
    decision, route, amount = "undetermined", "human_review", None
    identifiers = [key for key in ("ev-form-incident", "ev-policy-coverage") if key in entries]
    clauses = []
    if not form or not policy or any(error["status"] == "invalid_input" for error in store["errors"]):
        explanation = "Dossier invalide. Le gestionnaire doit vérifier les données d'entrée."
    elif form["incident_type"] == "mechanical_failure" or (
        form["incident_type"] == "collision" and "collision_damage" not in policy["coverage"]
    ):
        decision, route, amount = "not_covered", "automatic", 0
        clauses = ["C-02"] if form["incident_type"] == "mechanical_failure" else ["C-01"]
        explanation = "L'incident ne relève pas de la garantie collision."
    elif not policy["start"] <= form["date"] <= policy["end"]:
        decision, route, amount = "not_covered", "automatic", 0
        clauses = ["C-01"]
        explanation = "L'incident est hors période de garantie."
    elif form["incident_type"] != "collision":
        explanation = "Type d'incident à vérifier par le gestionnaire."
    elif not estimates or not images:
        clauses = ["C-03"]
        explanation = "Une pièce obligatoire manque ou ne permet pas d'établir un constat."
    elif score >= .5 or store["consistency"]["status"] == "inconsistent":
        route = "fraud_review"
        clauses = ["C-01", "C-04"]
        identifiers.extend(fraud["evidence_ids"])
        explanation = "Des contradictions doivent être vérifiées par un gestionnaire."
    elif score >= .3 or store["errors"] or max(image["confidence"] for image in images) < .70:
        clauses = ["C-03"]
        explanation = "Les signaux ou la qualité des pièces nécessitent une vérification."
        identifiers.extend(fraud["evidence_ids"])
    else:
        decision, route = "covered", "automatic"
        eligible = min(money(form["amount_eur"]), money(estimates[0]["attributes"]["amount_eur"]))
        amount = float(max(Decimal(0), eligible - money(policy["deductible_eur"])))
        clauses = ["C-01", "C-05"]
        identifiers.extend([estimates[0]["evidence_id"], images[0]["evidence_id"]])
        explanation = f"Collision couverte. Montant éligible après franchise : {amount:g} EUR."
    missing = [label for label, found in (("repair_estimate", estimates), ("damage_image", images)) if not found]
    citations = list(dict.fromkeys(identifiers + clauses))
    confidence = min((entries[key]["confidence"] for key in identifiers if key in entries), default=0.0)
    return dict(claim_id=store["claim_id"], decision=decision, route=route, fraud_score=score,
                fraud_risk=risk, fraud_signals=fraud["signals"], eligible_amount_eur=amount,
                citations=citations, confidence=confidence, needs_human_review=route != "automatic",
                missing_documents=missing, explanation=explanation)


def validate_citations(decision, store):
    evidence_ids = {entry["evidence_id"] for entry in store["evidences"]}
    if len(evidence_ids) != len(store["evidences"]):
        return False
    clause_ids = {entry["attributes"]["clause_id"] for entry in store["evidences"]
                  if "clause_id" in entry["attributes"]
                  and supports_clause(entry["attributes"]["clause_id"], entry["claim"])}
    citations = set(decision["citations"])
    if not citations <= evidence_ids | clause_ids:
        return False
    if any(error["status"] == "citation_invalid" for error in store["errors"]):
        return (decision["decision"], decision["route"], decision["eligible_amount_eur"], citations) == (
            "undetermined", "human_review", None, set())
    # Replay the deterministic rules on structured evidence to require the support
    # used for this decision, including the specific estimate used for the amount.
    supported = arbitrate(store)
    return (citations == set(supported["citations"])
            and all(decision[key] == supported[key] for key in
                    ("decision", "route", "eligible_amount_eur")))


def process(claim, policies, contract, directory=PACK, detector=None, ollama_model=None,
            ranker=None, router=None, fraud_model=None):
    if not isinstance(claim, Mapping):
        claim = {}
    entries, errors = evidence_for_claim(claim, policies, directory, detector)
    if router and entries:
        form = next((entry for entry in entries if entry["source_type"] == "form"), None)
        if form and router(form["claim"]) is not True:
            errors.append(dict(status="invalid_input", message="Domaine automobile à confirmer."))
    fraud, consistency = assess(entries, errors)
    if fraud_model and fraud["assessable"]:
        form = next(entry["attributes"] for entry in entries if entry["source_type"] == "form")
        policy = next(entry["attributes"] for entry in entries if entry["evidence_id"] == "ev-policy-coverage")
        declared_at = form["declared_at"]
        try:
            days = (date.fromisoformat(declared_at[:10]) - date.fromisoformat(policy["start"])).days
        except (TypeError, ValueError):
            days = -1
        context = next((entry["attributes"] for entry in entries
                        if entry["evidence_id"] == "ev-form-fraud-context"), {})
        probability = fraud_model(context, days if days >= 0 else None)
        if probability is not None:
            fraud.update(method="rules+xgboost", rules_score=fraud["score"], model_score=probability)
            fraud["score"] = round(.5 * fraud["rules_score"] + .5 * probability, 2)
            fraud["evidence_ids"] = list(dict.fromkeys(fraud["evidence_ids"] + [
                "ev-form-fraud-context", "ev-form-incident", "ev-policy-coverage"]))
    clauses = retrieve(contract, entries, fraud, consistency, ranker=ranker)
    entries.extend(evidence(f"contract-{key.lower()}", "contract", f"auto-policy-synthetic.md#{key}",
                            value, clause_id=key) for key, value in clauses.items())
    store = dict(claim_id=str(claim.get("claim_id", "unknown")), domain="auto", evidences=entries,
                 fraud=fraud, consistency=consistency, errors=errors)
    schema_errors = list(STORE_VALIDATOR.iter_errors(store))
    if schema_errors:
        errors.extend(dict(status="invalid_input", reason="schema_invalid", message=error.message,
                           path=list(error.absolute_path)) for error in schema_errors)
        fraud, consistency = assess([], errors)
        store.update(evidences=[], fraud=fraud, consistency=consistency)
        STORE_VALIDATOR.validate(store)
    decision = arbitrate(store)
    if not validate_citations(decision, store):
        errors.append(dict(status="citation_invalid", message="Décision rejetée par le contrôle des citations."))
        decision.update(decision="undetermined", route="human_review", eligible_amount_eur=None,
                        needs_human_review=True, citations=[], confidence=0.0,
                        explanation="Citations invalides. Le dossier doit être vérifié.")
    letter, letter_mode = letter_for(decision, ollama_model)
    return {"evidence_store": store, "decision": decision, "letter": letter, "letter_mode": letter_mode}


def cases():
    return load(PACK / "claims.json")


def policy_index():
    return {item["policy_id"]: item for item in load(PACK / "policies.json")}
