"""Traitement reproductible des dossiers automobiles synthétiques."""
import json
import re
from collections.abc import Mapping
from datetime import date, datetime
from decimal import Decimal
from math import isfinite
from pathlib import Path
from time import perf_counter
from xml.etree import ElementTree

from jsonschema import Draft202012Validator

from .citations import citation_report
from .llm import letter_for
from .retrieval import retrieve
from .zones import BROAD_ZONES, normalize_zones, zones_overlap

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
PACK = DATA / "synthetic-dataset"
IMAGE_TYPES = {".svg", ".jpg", ".jpeg", ".png", ".webp"}
CONFIDENCE_THRESHOLD = 0.70
# Poids des signaux de risque (règles). S7 est une contradiction matérielle, S3 ne l'est pas.
SIGNAL_WEIGHTS = {"S1": 0.35, "S2": 0.20, "S3": 0.15, "S4": 0.10, "S5": 0.10, "S6": 0.10, "S7": 0.35}
ERROR_STATES = ("invalid_input", "low_quality", "extraction_failed", "citation_invalid", "needs_human_review")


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
        raw = path.read_bytes()
        if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
            raise ValueError("SVG refusé : DOCTYPE ou entités non autorisés")
        root = ElementTree.fromstring(raw)
        title = root.findtext("{*}title", "")
        description = root.findtext("{*}desc", "")
        if not description:
            raise ValueError("SVG sans description")
        severity = "none" if "sans dommage" in title.lower() else (
            "moderate" if "zone rouge" in description.lower() else "unknown")
        texts = [description, *(node.text or "" for node in root.iter()
                                if node.tag.rsplit("}", 1)[-1] == "text"), title]
        zone_keys = normalize_zones(" ; ".join(texts))
        zone = next((key for text in texts for key in normalize_zones(text) if key not in BROAD_ZONES),
                    zone_keys[0] if zone_keys else None)
        return [evidence(f"image-{index}", "image", source, description, 0.9,
                         severity=severity, zone=zone, zone_keys=zone_keys, method="svg_annotation")]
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
    zone_text = zone[1].strip() if zone else None
    return [evidence(f"pdf-estimate-{index}", "pdf", source, f"Devis TTC : {amount} EUR.",
                     0.99, amount_eur=float(amount), zone=zone_text, zone_keys=normalize_zones(zone_text),
                     estimate_date=estimate_date(document))]


def estimate_date(document):
    """Date du devis (ISO ou jj/mm/aaaa), ou None si absente ou invalide."""
    match = re.search(r"^\s*Date du devis\s*:\s*(\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4})\s*$",
                      document, re.IGNORECASE | re.MULTILINE)
    if not match:
        return None
    for layout in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(match[1], layout).date().isoformat()
        except ValueError:
            continue
    return None


def index_contract(pack=PACK):
    path = pack / "contracts/auto-policy-synthetic.md"
    text = path.read_text(encoding="utf-8-sig")
    sections = list(re.finditer(r"^## Clause (C-\d+)\b.*$", text, re.MULTILINE))
    return {section[1]: text[section.start():sections[index + 1].start()
                            if index + 1 < len(sections) else len(text)].strip()
            for index, section in enumerate(sections)}


def evidence_for_claim(claim, policies, directory=PACK, detector=None, timings=None):
    timings = {} if timings is None else timings
    started = perf_counter()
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
        timings["validation"] = elapsed(started)
        return entries, errors
    timings["validation"] = elapsed(started)
    started = perf_counter()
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
    timings["extraction"] = elapsed(started)
    return entries, errors


def elapsed(started):
    return round((perf_counter() - started) * 1000, 3)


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
            score += SIGNAL_WEIGHTS["S1"]
            signals.append(f"S1 : montant déclaré {declared:g} EUR contre un devis de {estimate:g} EUR.")
            references.extend(["ev-form-incident", estimates[0]["evidence_id"]])
            issues.append("Écart important entre déclaration et devis.")
        if "major" in description and any(image["attributes"]["severity"] == "moderate" for image in images):
            score += SIGNAL_WEIGHTS["S2"]
            signals.append("S2 : dommage déclaré majeur et illustration décrivant un dommage modéré.")
            references.extend(image["evidence_id"] for image in images if image["attributes"]["severity"] == "moderate")
            references.append("ev-form-incident")
        damaged = [image for image in images if image["attributes"].get("severity") != "none"]
        quote_zones = estimates[0]["attributes"].get("zone_keys") or []
        seen_zones = [key for image in damaged for key in image["attributes"].get("zone_keys") or []]
        if quote_zones and seen_zones and not zones_overlap(quote_zones, seen_zones):
            score += SIGNAL_WEIGHTS["S3"]
            signals.append("S3 : la zone du devis ne correspond pas à la zone visible sur l'image.")
            references.extend([estimates[0]["evidence_id"], *(image["evidence_id"] for image in damaged)])
        if any(word in description for word in ("overnight", "alleged", "sans témoin")):
            score += SIGNAL_WEIGHTS["S4"]
            signals.append("S4 : déclaration nocturne ou incertaine.")
            references.append("ev-form-incident")
        age = (date.fromisoformat(form["date"]) - date.fromisoformat(policy["start"])).days
        if 0 <= age < 183:
            score += SIGNAL_WEIGHTS["S5"]
            signals.append("S5 : incident moins de 183 jours après le début de la garantie.")
            references.extend(["ev-policy-coverage", "ev-form-incident"])
        if form["declared_at"]:
            try:
                delay = (date.fromisoformat(form["declared_at"][:10]) - date.fromisoformat(form["date"])).days
            except (ValueError, TypeError):
                delay = 0
            if delay > 7:
                score += SIGNAL_WEIGHTS["S6"]
                signals.append("S6 : déclaration plus de sept jours après l'incident.")
                references.append("ev-form-incident")
        quote_date = estimates[0]["attributes"].get("estimate_date")
        if quote_date and quote_date < form["date"]:
            score += SIGNAL_WEIGHTS["S7"]
            signals.append(f"S7 : devis daté du {quote_date}, avant le sinistre déclaré le {form['date']}.")
            references.extend(["ev-form-incident", estimates[0]["evidence_id"]])
            issues.append("Devis daté avant la date du sinistre.")
    if len({item["attributes"]["amount_eur"] for item in estimates}) > 1:
        issues.append("Plusieurs devis indiquent des montants différents.")
        references.extend(item["evidence_id"] for item in estimates)
    if not estimates:
        issues.append("Devis exploitable manquant.")
    if not images:
        issues.append("Image avec constat exploitable manquante.")
    status = "inconsistent" if estimates and len(issues) > int(not images) else (
        "ambiguous" if issues or errors else "consistent")
    return {"score": round(min(score, 1.0), 2), "signals": signals, "evidence_ids": list(dict.fromkeys(references)),
            "assessable": bool(estimates and form and policy), "method": "rules"}, {"status": status, "issues": issues}


def arbitrate(store):
    entries = {entry["evidence_id"]: entry for entry in store["evidences"]}
    form = entries.get("ev-form-incident", {}).get("attributes", {})
    policy = entries.get("ev-policy-coverage", {}).get("attributes", {})
    estimates = [entry for entry in entries.values() if entry["source_type"] == "pdf"]
    images = [entry for entry in entries.values() if entry["source_type"] == "image"]
    fraud = store["fraud"]
    blocking = [error for error in store["errors"] if error["status"] != "needs_human_review"]
    score = fraud["score"] if fraud["assessable"] else None
    risk = "unknown" if score is None else "high" if score >= .5 else "medium" if score >= .3 else "low"
    decision, route, amount = "undetermined", "human_review", None
    identifiers = [key for key in ("ev-form-incident", "ev-policy-coverage") if key in entries]
    clauses = []
    if not form or not policy or any(error["status"] == "invalid_input" for error in blocking):
        rule = "Données d'entrée invalides ou incomplètes : le dossier ne peut pas être analysé."
        explanation = "Dossier invalide. Le gestionnaire doit vérifier les données d'entrée."
    elif form["incident_type"] == "mechanical_failure" or (
        form["incident_type"] == "collision" and "collision_damage" not in policy["coverage"]
    ):
        decision, route, amount = "not_covered", "automatic", 0
        clauses = ["C-02"] if form["incident_type"] == "mechanical_failure" else ["C-01"]
        rule = ("Une panne mécanique sans collision est exclue de la garantie collision (clause C-02)."
                if form["incident_type"] == "mechanical_failure" else
                "La police ne comporte pas de garantie collision (clause C-01).")
        explanation = "L'incident ne relève pas de la garantie collision."
    elif not policy["start"] <= form["date"] <= policy["end"]:
        decision, route, amount = "not_covered", "automatic", 0
        clauses = ["C-01"]
        rule = "Le sinistre a eu lieu en dehors de la période de validité de la police (clause C-01)."
        explanation = "L'incident est hors période de garantie."
    elif form["incident_type"] != "collision":
        rule = "Ce type de sinistre n'est pas traité automatiquement : un gestionnaire doit l'examiner."
        explanation = "Type d'incident à vérifier par le gestionnaire."
    elif not estimates or not images:
        clauses = ["C-03"]
        rule = "Une pièce obligatoire (devis ou photo des dommages) manque : examen par un gestionnaire (clause C-03)."
        explanation = "Une pièce obligatoire manque ou ne permet pas d'établir un constat."
    elif score >= .5 or store["consistency"]["status"] == "inconsistent":
        route = "fraud_review"
        clauses = ["C-01", "C-04"]
        identifiers.extend(fraud["evidence_ids"])
        rule = ("Des éléments du dossier se contredisent ou le niveau de risque est élevé : "
                "vérification approfondie avant toute décision (clause C-04).")
        explanation = "Des contradictions doivent être vérifiées par un gestionnaire."
    elif score >= .3 or blocking or max(image["confidence"] for image in images) < CONFIDENCE_THRESHOLD:
        clauses = ["C-03"]
        identifiers.extend(fraud["evidence_ids"])
        rule = "Des points d'attention ou une pièce de qualité insuffisante demandent un examen (clause C-03)."
        explanation = "Les signaux ou la qualité des pièces nécessitent une vérification."
    else:
        decision, route = "covered", "automatic"
        eligible = min(money(form["amount_eur"]), money(estimates[0]["attributes"]["amount_eur"]))
        amount = float(max(Decimal(0), eligible - money(policy["deductible_eur"])))
        clauses = ["C-01", "C-05"]
        identifiers.extend([estimates[0]["evidence_id"], images[0]["evidence_id"]])
        rule = ("Collision pendant la période de garantie, pièces cohérentes : prise en charge du plus "
                "petit montant entre déclaration et devis, moins la franchise (clauses C-01 et C-05).")
        explanation = f"Collision couverte. Montant éligible après franchise : {amount:g} EUR."
    missing = [label for label, found in (("repair_estimate", estimates), ("damage_image", images)) if not found]
    citations = list(dict.fromkeys(identifiers + clauses))
    confidence = decision_confidence(citations, entries, score)
    if route == "automatic" and confidence < CONFIDENCE_THRESHOLD:
        decision, route, amount = "undetermined", "human_review", None
        indexed_clauses = {entry["attributes"].get("clause_id") for entry in entries.values()}
        citations = [item for item in citations if item.startswith("ev-")]
        citations += ["C-03"] if "C-03" in indexed_clauses else []
        rule = f"Confiance {confidence:.2f} inférieure au seuil {CONFIDENCE_THRESHOLD:.2f} : examen par un gestionnaire."
        explanation = "La confiance dans les preuves est insuffisante pour une décision automatique."
    return dict(claim_id=store["claim_id"], decision=decision, route=route, fraud_score=score,
                fraud_risk=risk, fraud_signals=fraud["signals"], eligible_amount_eur=amount,
                citations=citations, confidence=confidence, needs_human_review=route != "automatic",
                missing_documents=missing, explanation=explanation, rule_fired=rule)


def decision_confidence(citations, entries, score):
    """(moyenne + minimum) / 2 des confiances des preuves citées, pondérée par (1 - score / 2)."""
    values = [entries[identifier]["confidence"] for identifier in citations
              if identifier in entries and "clause_id" not in entries[identifier]["attributes"]]
    base = (sum(values) / len(values) + min(values)) / 2 if values else 0.5
    return round(base * (1 - (score or 0) / 2), 3)


def validate_citations(decision, store):
    return citation_report(decision, store)["valid"]


def process(claim, policies, contract, directory=PACK, detector=None, ollama_model=None,
            ranker=None, router=None, fraud_model=None):
    if not isinstance(claim, Mapping):
        claim = {}
    latency = {}
    entries, errors = evidence_for_claim(claim, policies, directory, detector, latency)
    started = perf_counter()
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
    latency["risk"] = elapsed(started)
    started = perf_counter()
    clauses = retrieve(contract, entries, fraud, consistency, ranker=ranker)
    entries.extend(evidence(f"contract-{key.lower()}", "contract", f"auto-policy-synthetic.md#{key}",
                            value, clause_id=key) for key, value in clauses.items())
    store = dict(claim_id=str(claim.get("claim_id", "unknown")), domain="auto", evidences=entries,
                 fraud=fraud, consistency=consistency, errors=errors)
    schema_errors = list(STORE_VALIDATOR.iter_errors(store))
    if schema_errors:
        errors.extend(dict(status="extraction_failed",
                           message=f"Registre de preuves non conforme au schéma : {error.message}",
                           path=list(error.absolute_path)) for error in schema_errors)
        fraud, consistency = assess([], errors)
        store.update(evidences=[], fraud=fraud, consistency=consistency)
        STORE_VALIDATOR.validate(store)
    latency["clauses"] = elapsed(started)
    started = perf_counter()
    decision = arbitrate(store)
    latency["decision"] = elapsed(started)
    started = perf_counter()
    report = citation_report(decision, store)
    if not report["valid"]:
        errors.append(dict(status="citation_invalid", message="Décision rejetée par le contrôle des citations : "
                           + " ".join(report["problems"])))
        decision.update(decision="undetermined", route="human_review", eligible_amount_eur=None,
                        needs_human_review=True, citations=[],
                        rule_fired="Une citation n'a pas passé le contrôle : la décision automatique est rejetée.",
                        explanation="Citations invalides. Le dossier doit être vérifié.")
    latency["citations"] = elapsed(started)
    if decision["route"] != "automatic":
        errors.append(dict(status="needs_human_review", route=decision["route"], message=decision["rule_fired"]))
    started = perf_counter()
    letter, letter_mode = letter_for(decision, ollama_model)
    latency["letter"] = elapsed(started)
    decision["latency_ms"] = latency
    return {"evidence_store": store, "decision": decision, "letter": letter, "letter_mode": letter_mode}


def cases():
    return load(PACK / "claims.json")


def policy_index():
    return {item["policy_id"]: item for item in load(PACK / "policies.json")}
