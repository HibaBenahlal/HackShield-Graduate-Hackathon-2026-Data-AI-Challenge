"""Document agent: reads repair estimates (.txt / .pdf) and extracts key fields.

Deterministic (regex only). `llm_fallback_extract` is the extension point for
the LLM step.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Any

from vericlaim.agents.base import fmt_amount, unique_id
from vericlaim.zones import normalize_zones
from vericlaim.schemas import AgentError, Attachment, Claim, ErrorState, Evidence, EvidenceStore, SourceType

AGENT = "document_agent"

TEXT_EXTENSIONS = {".txt"}
PDF_EXTENSIONS = {".pdf"}


class DocumentReadError(Exception):
    """The document exists but its text cannot be read."""


# --- Reading -----------------------------------------------------------------


def read_document_text(path: str | Path) -> str:
    """Return the text of a .txt or .pdf file. Raises DocumentReadError if unreadable."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in TEXT_EXTENSIONS:
        raw = path.read_bytes()
        if b"\x00" in raw:
            raise DocumentReadError("fichier texte binaire ou corrompu")
        for encoding in ("utf-8-sig", "cp1252"):
            try:
                return raw.decode(encoding)
            except UnicodeDecodeError:
                continue
        return raw.decode("latin-1")
    if suffix in PDF_EXTENSIONS:
        try:
            from pypdf import PdfReader

            reader = PdfReader(str(path))
            return "\n".join((page.extract_text() or "") for page in reader.pages)
        except Exception as exc:  # pypdf raises many exception types
            raise DocumentReadError(f"PDF illisible : {type(exc).__name__}: {exc}") from exc
    raise DocumentReadError(f"extension non supportée : {suffix or '(aucune)'}")


# --- Parsing helpers ---------------------------------------------------------

# 1850 | 1 850 | 1.850 | 1,850.00 | 1 850,50 | 1850.5 (thin/no-break spaces allowed)
_NUMBER = r"\d{1,3}(?:[   .,']\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?"
_CURRENCY = r"(?:EUR|€|euros?)"
_SEP = r"\s*[:=]?\s*"

# Labels by priority: the most specific first.
_AMOUNT_LABELS = [
    r"Montant\s+total\s+TTC",
    r"Total\s+TTC",
    r"Montant\s+TTC",
    r"Total\s+amount(?:\s+incl\.?\s+VAT)?",
    r"Grand\s+total",
    r"Montant\s+total",
    r"Total",
    r"Amount(?:\s+due)?",
    r"Montant",
]
_STRONG_LABELS = {0, 1, 2, 3, 4}


def parse_amount(text: str) -> float | None:
    """Parse a number with thousands separators and ',' or '.' decimals."""
    s = re.sub(r"[   ']", "", text.strip())
    if not s:
        return None
    if "," in s and "." in s:
        decimal = "," if s.rfind(",") > s.rfind(".") else "."
        thousands = "." if decimal == "," else ","
        s = s.replace(thousands, "").replace(decimal, ".")
    elif "," in s or "." in s:
        sep = "," if "," in s else "."
        parts = s.split(sep)
        # 1.850 / 1,850,000 -> thousands; 18,50 / 1850.5 -> decimal
        if len(parts) > 2 or len(parts[-1]) == 3:
            s = "".join(parts)
        else:
            s = s.replace(sep, ".")
    try:
        return float(s)
    except ValueError:
        return None


def find_amount(text: str) -> tuple[float, str, bool, bool] | None:
    """Return (amount, label_as_written, has_currency, strong_label) or None."""
    for idx, label in enumerate(_AMOUNT_LABELS):
        pattern = re.compile(
            rf"(?<![\w-])(?P<label>{label})(?:\s*\([^)\n]*\))?{_SEP}"
            rf"(?P<cur1>{_CURRENCY})?\s*(?P<num>{_NUMBER})\s*(?P<cur2>{_CURRENCY})?",
            re.IGNORECASE,
        )
        for m in pattern.finditer(text):
            value = parse_amount(m.group("num"))
            if value is None or value <= 0:
                continue
            has_currency = bool(m.group("cur1") or m.group("cur2"))
            label_text = re.sub(r"\s+", " ", m.group("label")).strip()
            return value, label_text, has_currency, idx in _STRONG_LABELS
    return None


_DATE_LABEL = (
    r"(?P<label>Date\s+du\s+devis|Date\s+d[eu]\s+devis|Estimate\s+date|Date\s+of\s+estimate"
    r"|Quote\s+date|Date\s+d'[ée]mission|Date)"
)
_DATE_VALUE = r"(?P<value>\d{4}-\d{2}-\d{2}|\d{1,2}[/.\-]\d{1,2}[/.\-]\d{4})"


def parse_date(value: str) -> date | None:
    """Accept ISO (2026-11-18) or day-first (18/11/2026, 18.11.2026, 18-11-2026)."""
    value = value.strip()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            return date.fromisoformat(value)
        d, m, y = re.split(r"[/.\-]", value)
        return date(int(y), int(m), int(d))
    except ValueError:
        return None


def find_date(text: str) -> tuple[date, str] | None:
    for m in re.finditer(rf"(?<!\w){_DATE_LABEL}{_SEP}{_DATE_VALUE}", text, re.IGNORECASE):
        parsed = parse_date(m.group("value"))
        if parsed:
            return parsed, re.sub(r"\s+", " ", m.group("label")).strip()
    return None


_LINE_FIELD = r"[ \t]*[:=][ \t]*(?P<value>[^\r\n]+)"


def find_zone(text: str) -> tuple[str, str] | None:
    m = re.search(
        rf"^[ \t]*(?P<label>Zone(?:s)?(?:\s+endommag[ée]e?s?)?|Damaged\s+area|Area|Damage\s+zone){_LINE_FIELD}",
        text,
        re.IGNORECASE | re.MULTILINE,
    )
    if m and m.group("value").strip():
        return m.group("value").strip(), m.group("label").strip()
    return None


def find_reference(text: str) -> tuple[str, str] | None:
    m = re.search(
        r"(?<!\w)(?P<label>R[ée]f[ée]rence(?:\s+du\s+devis)?|Reference|Ref\.?|N[°o]\s*(?:de\s+)?devis|Quote\s+(?:no\.?|number))"
        r"[ \t]*[:#=]?[ \t]*(?=[A-Z0-9/_\-.]*\d)(?P<value>[A-Z0-9][A-Z0-9/_\-.]*[A-Z0-9])",
        text,
        re.IGNORECASE,
    )
    if m:
        return m.group("value"), m.group("label").strip()
    return None


def llm_fallback_extract(text: str) -> dict[str, Any] | None:
    """Extension point for the LLM step (not implemented: returns None).

    Expected return when implemented: {"amount_eur": float, "estimate_date": str, ...}.
    """
    return None


# --- Agent -------------------------------------------------------------------


def _is_document(att: Attachment) -> bool:
    return att.type in ("document", "pdf") and Path(att.path).suffix.lower() in TEXT_EXTENSIONS | PDF_EXTENSIONS


def _process(att: Attachment, store: EvidenceStore) -> list[AgentError]:
    name = Path(att.path).name
    if not att.exists:
        return []  # reported as a warning by validation
    if Path(att.path).stat().st_size == 0:
        return [AgentError(agent=AGENT, state=ErrorState.LOW_QUALITY, message=f"Document vide (0 octet) : {name}", details={"path": att.path})]
    try:
        text = read_document_text(att.path)
    except DocumentReadError as exc:
        return [AgentError(agent=AGENT, state=ErrorState.LOW_QUALITY, message=f"Document illisible : {name} ({exc})", details={"path": att.path})]
    if not text.strip():
        return [
            AgentError(
                agent=AGENT,
                state=ErrorState.LOW_QUALITY,
                message=f"Aucun texte extractible dans {name} (document scanné ?)",
                details={"path": att.path},
            )
        ]

    errors: list[AgentError] = []
    pdf = SourceType.PDF

    found = find_amount(text)
    if found:
        amount, label, has_currency, strong = found
        confidence = 0.99 if (has_currency and strong) else 0.9 if has_currency else 0.75
        store.add(
            Evidence(
                evidence_id=unique_id(store, "ev-pdf-estimate-amount"),
                source_type=pdf,
                source_ref=f"{name}#{label}",
                claim=f"Le devis de réparation indique un montant de {fmt_amount(amount)} EUR ({label}).",
                confidence=confidence,
                attributes={"amount_eur": amount, "label": label, "currency_found": has_currency},
            )
        )
    else:
        fallback = llm_fallback_extract(text)
        if fallback and fallback.get("amount_eur") is not None:
            store.add(
                Evidence(
                    evidence_id=unique_id(store, "ev-pdf-estimate-amount"),
                    source_type=pdf,
                    source_ref=f"{name}#llm",
                    claim=f"Le devis de réparation indique un montant de {fmt_amount(fallback['amount_eur'])} EUR (extraction LLM).",
                    confidence=0.6,
                    attributes={"amount_eur": float(fallback["amount_eur"]), "extraction": "llm"},
                )
            )
        else:
            errors.append(
                AgentError(
                    agent=AGENT,
                    state=ErrorState.EXTRACTION_FAILED,
                    message=f"Montant total introuvable dans {name}",
                    details={"path": att.path, "text_preview": text.strip()[:200]},
                )
            )

    if (d := find_date(text)) is not None:
        value, label = d
        store.add(
            Evidence(
                evidence_id=unique_id(store, "ev-pdf-estimate-date"),
                source_type=pdf,
                source_ref=f"{name}#{label}",
                claim=f"Le devis est daté du {value.isoformat()}.",
                confidence=0.95,
                attributes={"estimate_date": value.isoformat()},
            )
        )

    if (z := find_zone(text)) is not None:
        value, label = z
        store.add(
            Evidence(
                evidence_id=unique_id(store, "ev-pdf-estimate-zone"),
                source_type=pdf,
                source_ref=f"{name}#{label}",
                claim=f"Le devis concerne la zone : {value}.",
                confidence=0.9,
                attributes={"zone": value, "zone_keys": normalize_zones(value)},
            )
        )

    if (r := find_reference(text)) is not None:
        value, label = r
        store.add(
            Evidence(
                evidence_id=unique_id(store, "ev-pdf-estimate-reference"),
                source_type=pdf,
                source_ref=f"{name}#{label}",
                claim=f"La référence du devis est {value}.",
                confidence=0.95,
                attributes={"reference": value},
            )
        )
    return errors


def run(claim: Claim, store: EvidenceStore) -> list[AgentError]:
    errors: list[AgentError] = []
    for att in claim.attachments:
        if not _is_document(att):
            continue
        try:
            errors.extend(_process(att, store))
        except Exception as exc:  # one bad document must not stop the others
            errors.append(
                AgentError(
                    agent=AGENT,
                    state=ErrorState.EXTRACTION_FAILED,
                    message=f"Erreur inattendue sur {Path(att.path).name} : {type(exc).__name__}: {exc}",
                    details={"path": att.path},
                )
            )
    return errors
