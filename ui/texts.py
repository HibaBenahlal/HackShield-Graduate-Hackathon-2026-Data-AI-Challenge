"""Textes de l'interface ClairSinistre : vocabulaire métier, libellés et formats français."""
from datetime import date
from html import escape

from vericlaim.core import SIGNAL_WEIGHTS
from vericlaim.zones import ZONES

PRODUCT = "ClairSinistre"
SUBTITLE = "Analyse explicable des sinistres auto"
BRAND_LINE = "VeriClaim · Data Nomads"
DISCLAIMER = ("Prototype sur données fictives : ne constitue pas une décision d'assurance réelle.")
TEAM = ["Hiba Benahlal", "Hafsa Benabou"]

# --- Formats ------------------------------------------------------------------------
NNBSP = " "  # espace fine insécable, séparateur de milliers en français


def eur(value, decimals=0):
    if value is None:
        return "—"
    text = f"{float(value):,.{decimals}f}".replace(",", NNBSP).replace(".", ",")
    return f"{text}{NNBSP}€"


def number(value, decimals=0):
    return f"{float(value):,.{decimals}f}".replace(",", NNBSP).replace(".", ",")


def percent(value, decimals=0):
    return f"{number(value * 100, decimals)}{NNBSP}%"


def ms(value):
    return f"{number(value, 2 if value < 10 else 1)}{NNBSP}ms"


def date_fr(value):
    if not value:
        return "—"
    try:
        return date.fromisoformat(str(value)[:10]).strftime("%d/%m/%Y")
    except ValueError:
        return str(value)


# --- Glossaire (infobulles) --------------------------------------------------------
GLOSSARY = {
    "franchise": "Somme qui reste à la charge de l'assuré. Elle est déduite du montant des réparations.",
    "clause": "Article du contrat d'assurance qui fixe une règle de prise en charge.",
    "revue humaine": "Le dossier est confié à un gestionnaire, qui prend la décision. Aucune décision automatique n'est prise.",
    "revue de vérification": ("Des éléments du dossier ne concordent pas. Un gestionnaire vérifie les pièces "
                              "avant toute décision. Ce n'est pas une accusation."),
    "devis": "Estimation chiffrée des réparations, établie par un garage.",
    "police": "Contrat d'assurance du véhicule : garanties, période de validité et franchise.",
    "citation vérifiée": ("Chaque élément cité par la décision a été contrôlé automatiquement : il existe, "
                          "son sens est vérifié et il est compatible avec la décision."),
    "registre de preuves": ("Liste des faits extraits des pièces du dossier, chacun avec sa source et sa fiabilité. "
                            "La décision est prise uniquement à partir de ce registre."),
    "niveau de risque": ("Indicateur calculé à partir de points d'attention. Il sert à orienter le dossier, "
                         "il ne prouve rien à lui seul."),
    "fiabilité": "Degré de confiance dans les éléments utilisés pour décider (100 % = certain).",
    "fiabilité des preuves": ("Mesure la fiabilité des preuves citées par la décision (lecture des pièces, "
                              "concordance), pondérée par le niveau de risque. Ce n'est pas la certitude de "
                              "la décision : un dossier aux preuves fiables peut quand même être confié à "
                              "un gestionnaire, par exemple si une pièce manque."),
    "montant retenu": "Le plus petit montant entre la déclaration et le devis.",
}


def term(word, label=None):
    """Terme métier souligné en pointillés, avec définition au survol."""
    definition = GLOSSARY.get(word.lower())
    shown = escape(label or word)
    if not definition:
        return shown
    return f'<abbr class="cs-term" title="{escape(definition)}">{shown}</abbr>'


# --- Issues de décision ------------------------------------------------------------
OUTCOMES = {
    "covered": dict(label="Couvert", icon="✓", tone="covered",
                    headline="Ce sinistre est couvert."),
    "not_covered": dict(label="Non couvert", icon="✕", tone="not-covered",
                        headline="Ce sinistre n'est pas couvert."),
    "human_review": dict(label="Revue humaine", icon="👤", tone="human",
                         headline="Ce dossier est confié à un gestionnaire."),
    "fraud_review": dict(label="Revue de vérification", icon="🔍", tone="verify",
                         headline="Ce dossier demande une vérification avant décision."),
    "undetermined": dict(label="À examiner", icon="👤", tone="human",
                         headline="Ce dossier est confié à un gestionnaire."),
}
ROUTES = {"automatic": "Décision automatique", "human_review": "Revue humaine",
          "fraud_review": "Revue de vérification"}
VERIFY_EXPLANATION = ("La revue de vérification est déclenchée quand des éléments du dossier se contredisent "
                      "ou quand le niveau de risque est élevé. Un gestionnaire contrôle alors les pièces. "
                      "Ce n'est ni un refus ni une accusation : un point d'attention n'est pas une preuve.")


def outcome_key(decision):
    route = decision.get("route")
    return route if route in ("human_review", "fraud_review") else decision.get("decision", "undetermined")


def decision_sentence(decision):
    key = outcome_key(decision)
    if key == "covered":
        return f"Ce sinistre est couvert. Montant proposé : {eur(decision.get('eligible_amount_eur'))}."
    if key == "not_covered":
        return "Ce sinistre n'est pas couvert. Aucun montant n'est proposé."
    if key == "fraud_review":
        return ("Certains éléments du dossier ne concordent pas. Un gestionnaire les vérifie "
                "avant toute décision.")
    missing = [MISSING_DOCUMENTS.get(item, item) for item in decision.get("missing_documents", [])]
    if missing:
        return f"Il manque {' et '.join(missing)}. Un gestionnaire reprend le dossier."
    return "Un gestionnaire reprend le dossier avant toute décision."


# --- Risque --------------------------------------------------------------------------
RISK = {
    "low": dict(label="Faible", icon="●", tone="low", help="Peu ou pas de points d'attention."),
    "medium": dict(label="Moyen", icon="▲", tone="medium", help="Quelques points d'attention à regarder."),
    "high": dict(label="Élevé", icon="◆", tone="high", help="Plusieurs points d'attention importants."),
    "unknown": dict(label="Non évaluable", icon="○", tone="unknown",
                    help="Les pièces disponibles ne permettent pas de calculer le niveau de risque."),
}
RISK_THRESHOLDS = (0.30, 0.50)

# --- Points d'attention (signaux) -----------------------------------------------------
# Formulations neutres : un point d'attention décrit un fait, jamais une intention.
SIGNALS = {
    "S1": dict(title="Le montant déclaré dépasse nettement le devis",
               rule="Montant déclaré supérieur de plus de 30 % au devis.", sources=("form", "pdf"),
               material=True),
    "S2": dict(title="La description évoque un dommage important, la photo un dommage modéré",
               rule="Dommage déclaré « majeur » alors que l'image montre un dommage modéré.",
               sources=("form", "image"), material=False),
    "S3": dict(title="La zone indiquée sur le devis ne correspond pas à celle visible sur la photo",
               rule="Aucune zone commune ou voisine entre le devis et l'image.", sources=("pdf", "image"),
               material=False),
    "S4": dict(title="Les circonstances déclarées sont imprécises",
               rule="Faits survenus de nuit ou présentés comme non confirmés.", sources=("form",),
               material=False),
    "S5": dict(title="Le sinistre survient moins de 6 mois après le début du contrat",
               rule="Moins de 183 jours entre le début de la garantie et le sinistre.",
               sources=("form", "policy"), material=False),
    "S6": dict(title="Le sinistre a été déclaré plus de 7 jours après les faits",
               rule="Délai de déclaration supérieur à 7 jours.", sources=("form",), material=False),
    "S7": dict(title="Le devis est daté avant le sinistre",
               rule="La date du devis précède la date du sinistre déclarée.", sources=("form", "pdf"),
               material=True),
}
for _code, _signal in SIGNALS.items():
    _signal["weight"] = SIGNAL_WEIGHTS[_code]

ISSUES = {
    "Écart important entre déclaration et devis.": "Le montant déclaré et le devis sont très différents.",
    "Plusieurs devis indiquent des montants différents.": "Plusieurs devis indiquent des montants différents.",
    "Devis exploitable manquant.": "Aucun devis de réparation exploitable n'a été fourni.",
    "Image avec constat exploitable manquante.": "Aucune photo exploitable des dommages n'a été fournie.",
    "Devis daté avant la date du sinistre.": "Le devis est daté avant le sinistre.",
}
MISSING_DOCUMENTS = {"repair_estimate": "le devis de réparation", "damage_image": "une photo des dommages"}

# --- Clauses du contrat de démonstration (traduction en clair) ------------------------
CLAUSES = {
    "C-01": ("Garantie collision",
             "Les dommages dus à une collision sont couverts si le sinistre a lieu pendant la période de "
             "validité de la police et si les dommages correspondent à l'événement déclaré."),
    "C-02": ("Panne mécanique",
             "Une panne mécanique sans collision assurée est exclue de la garantie collision."),
    "C-03": ("Pièces justificatives",
             "L'assuré doit fournir une description du sinistre et des preuves raisonnables des dommages. "
             "Une pièce manquante ne prouve rien : elle entraîne une revue humaine."),
    "C-04": ("Vérification des contradictions",
             "Des contradictions importantes entre la date déclarée, la description des dommages, le devis "
             "et l'historique entraînent une vérification approfondie. Un point d'attention n'est pas, "
             "à lui seul, une preuve."),
    "C-05": ("Franchise",
             "Quand un sinistre couvert est accepté, la franchise prévue par la police est déduite "
             "du montant de réparation retenu."),
}
CITATION_LEVELS = {
    1: "La référence existe dans le dossier",
    2: "Le sens du texte est vérifié",
    3: "Compatible avec la décision",
}

# --- Sources, étapes, erreurs ---------------------------------------------------------
SOURCE_TYPES = {
    "form": ("Déclaration", "📝"), "image": ("Photo", "📷"), "pdf": ("Devis", "📄"),
    "contract": ("Contrat", "📜"), "audio": ("Enregistrement", "🎙️"),
}
STAGES = {
    "validation": "Validation du dossier", "extraction": "Lecture des pièces",
    "risk": "Évaluation du risque", "clauses": "Recherche des clauses", "decision": "Décision",
    "citations": "Contrôle des citations", "letter": "Projet de lettre",
}
ERRORS = {
    "invalid_input": ("Les informations du dossier sont incomplètes ou incorrectes "
                      "(police inconnue, date ou montant invalide, pièce non prise en charge).",
                      "Vérifiez la police, la date et le montant, puis relancez l'analyse."),
    "low_quality": ("Une photo est illisible ou ne peut pas être analysée dans cette démonstration.",
                    "Demandez une photo nette des dommages. Les photos JPG ou PNG nécessitent le module "
                    "de vision, non activé ici : un gestionnaire les examinera."),
    "extraction_failed": ("Une pièce n'a pas pu être lue (par exemple, montant introuvable dans le devis).",
                          "Vérifiez que le devis contient une ligne « Montant total TTC : … EUR », "
                          "puis déposez-le à nouveau."),
    "citation_invalid": ("Le contrôle des citations a rejeté la décision automatique.",
                         "Un gestionnaire doit vérifier le dossier avant toute réponse."),
}
INCIDENT_TYPES = {
    "collision": "Collision (choc, accrochage)",
    "mechanical_failure": "Panne mécanique",
    "theft": "Vol",
    "glass": "Bris de glace",
}
COVERAGES = {"collision_damage": "dommages collision", "theft": "vol", "glass": "bris de glace",
             "third_party_liability": "responsabilité civile"}
SEVERITY = {"none": "aucun dommage notable", "minor": "dommage léger", "moderate": "dommage modéré",
            "severe": "dommage important", "unknown": "dommage à préciser"}


def zone_label(key):
    expressions = ZONES.get(key)
    return expressions[0] if expressions else key.replace("_", " ")
