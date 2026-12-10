"""Image agent (3rd modality): damage evidence from photos.

Two engines, chosen per attachment:
- "svg"  : deterministic, reads <title>/<desc>/<text> of synthetic SVGs (never executes content);
- "yolo" : optional damage detector (ultralytics + VehiDE weights). When the model is
           unavailable the image is sent to human review: no evidence is invented.
Raster images (.png/.jpg/.jpeg) go through a Pillow quality check first.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from vericlaim import config
from vericlaim.agents.base import unique_id
from vericlaim.schemas import AgentError, Attachment, Claim, ErrorState, Evidence, EvidenceStore, SourceType
from vericlaim.zones import BROAD_ZONES, find_zone_mentions, normalize_zones, strip_accents

AGENT = "image_agent"

SVG_EXTENSIONS = {".svg"}
RASTER_EXTENSIONS = {".png", ".jpg", ".jpeg"}
BACKENDS = {"svg", "yolo"}

# --- Quality thresholds (raster) ---------------------------------------------
MIN_IMAGE_SIDE_PX = 224
# Variance of the edge map (ImageFilter.FIND_EDGES on the grayscale image, resized so that
# its longest side is BLUR_ANALYSIS_SIZE px, 1-px border excluded). Measured: random-noise
# image ~14 600, same image after GaussianBlur(3) ~5, uniform image 0. The threshold is kept
# low so that smooth car panels are not flagged. Heuristic: calibrate on VehiDE.
BLUR_ANALYSIS_SIZE = 512
BLUR_EDGE_VARIANCE_THRESHOLD = 30.0
BLUR_CONFIDENCE_FACTOR = 0.7  # confidence multiplier for a blurry image

# --- YOLO settings -------------------------------------------------------------
YOLO_CONFIDENCE_THRESHOLD = 0.35
YOLO_MAX_CONFIDENCE = 0.85
YOLO_NO_DETECTION_CONFIDENCE = 0.6
SEVERITY_AREA_THRESHOLDS = ((0.02, "minor"), (0.10, "moderate"))  # else "severe"

# Model class name -> damage type. VehiDE class names (Vietnamese) + common English names.
CLASS_MAP: dict[str, str] = {
    "mop_lom": "dent",
    "tray_son": "scratch",
    "rach": "crack",
    "vo_kinh": "glass_shatter",
    "be_den": "lamp_broken",
    "thung": "tire_flat",
    "mat_bo_phan": "missing_part",
    "dent": "dent",
    "scratch": "scratch",
    "crack": "crack",
    "glass_shatter": "glass_shatter",
    "glass shatter": "glass_shatter",
    "lamp_broken": "lamp_broken",
    "lamp broken": "lamp_broken",
    "tire_flat": "tire_flat",
    "tire flat": "tire_flat",
    "missing_part": "missing_part",
    "missing part": "missing_part",
}

# --- SVG keywords (matched on lower-case, accent-free text) ----------------------
NO_DAMAGE_PATTERNS = [r"aucun dommage", r"sans dommage", r"intacte?s?", r"no damage", r"undamaged", r"no visible damage"]
DAMAGE_PATTERNS = [r"zone rouge", r"dommages?", r"damages?", r"damaged", r"chocs?", r"impacts?", r"rayures?", r"bosses?", r"dents?", r"scratch(?:es)?"]
SEVERITY_PATTERNS = {
    "severe": [r"severes?", r"graves?", r"importante?s?", r"majeure?s?", r"major", r"lourde?s?"],
    "minor": [r"legere?s?", r"minor", r"mineure?s?", r"superficiel(?:le)?s?", r"slight"],
}

VEHICLE_UNAVAILABLE_MSG = "modèle vision indisponible : image non analysée automatiquement"


class ModelUnavailable(Exception):
    """The YOLO model cannot be used (ultralytics missing, weights missing...)."""


def _any(patterns: list[str], text: str) -> bool:
    return any(re.search(rf"(?<![a-z0-9]){p}(?![a-z0-9])", text) for p in patterns)


def _error(state: ErrorState, message: str, att: Attachment, **details: Any) -> AgentError:
    return AgentError(agent=AGENT, state=state, message=message, details={"path": att.path, **details})


def evidence_base_id(path: str) -> str:
    """damage-left-side.svg -> ev-image-left-side (callers add -damage / -clear)."""
    stem = Path(path).stem.lower()
    stem = re.sub(r"^damage[-_]", "", stem)
    slug = re.sub(r"[^a-z0-9]+", "-", strip_accents(stem)).strip("-") or "image"
    return f"ev-image-{slug}"


# --- Raster quality check ---------------------------------------------------------


def check_raster_quality(path: str) -> tuple[tuple[int, int] | None, bool, str | None]:
    """Return (size, blurry, blocking_problem). blocking_problem stops the analysis."""
    from PIL import Image, ImageFilter, ImageStat, UnidentifiedImageError

    try:
        with Image.open(path) as img:
            img.verify()  # detects truncated / corrupt files
        with Image.open(path) as img:
            img.load()
            size = img.size
            gray = img.convert("L")
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        return None, False, f"image illisible ou corrompue ({type(exc).__name__})"
    if min(size) < MIN_IMAGE_SIDE_PX:
        return size, False, f"résolution trop faible ({size[0]}x{size[1]} px, minimum {MIN_IMAGE_SIDE_PX} px par côté)"
    gray.thumbnail((BLUR_ANALYSIS_SIZE, BLUR_ANALYSIS_SIZE))
    edges = gray.filter(ImageFilter.FIND_EDGES)
    # FIND_EDGES leaves the 1-px border unfiltered: exclude it from the statistic.
    edges = edges.crop((1, 1, edges.width - 1, edges.height - 1))
    variance = ImageStat.Stat(edges).var[0]
    return size, variance < BLUR_EDGE_VARIANCE_THRESHOLD, None


# --- SVG engine -----------------------------------------------------------------------


def _local(tag: Any) -> str:
    return tag.split("}")[-1] if isinstance(tag, str) else ""


def read_svg_text(path: str) -> dict[str, str]:
    """Return {'title', 'desc', 'texts'}. Raises ValueError if the SVG cannot be parsed safely."""
    raw = Path(path).read_text(encoding="utf-8", errors="replace")
    if re.search(r"<!DOCTYPE|<!ENTITY", raw, re.IGNORECASE):
        raise ValueError("DOCTYPE/ENTITY refusés (sécurité XML)")
    root = ET.fromstring(raw)  # ParseError is a subclass of SyntaxError
    if _local(root.tag) != "svg":
        raise ValueError(f"racine <{_local(root.tag)}> au lieu de <svg>")

    def first(name: str) -> str:
        el = next((e for e in root.iter() if _local(e.tag) == name), None)
        return " ".join("".join(el.itertext()).split()) if el is not None else ""

    texts = [" ".join("".join(e.itertext()).split()) for e in root.iter() if _local(e.tag) == "text"]
    return {"title": first("title"), "desc": first("desc"), "texts": " | ".join(t for t in texts if t)}


def analyze_svg(att: Attachment, store: EvidenceStore) -> list[AgentError]:
    name = Path(att.path).name
    try:
        parts = read_svg_text(att.path)
    except (ET.ParseError, SyntaxError, ValueError, OSError) as exc:
        return [_error(ErrorState.LOW_QUALITY, f"SVG non analysable : {name} ({exc})", att)]

    full = " . ".join(v for v in (parts["title"], parts["desc"], parts["texts"]) if v)
    norm = strip_accents(full).lower()
    if not norm.strip():
        return [_error(ErrorState.LOW_QUALITY, f"SVG sans texte descriptif : {name}", att)]

    if _any(NO_DAMAGE_PATTERNS, norm):
        damage, severity = False, "none"
    elif _any(DAMAGE_PATTERNS, norm):
        damage = True
        severity = next((lvl for lvl, pats in SEVERITY_PATTERNS.items() if _any(pats, norm)), "moderate")
    else:
        return [_error(ErrorState.NEEDS_HUMAN_REVIEW, f"SVG sans information exploitable sur les dommages : {name}", att)]

    # Zone label: first precise zone mentioned (desc, then <text>, then title);
    # broad regions ("vue avant", "arriere") only if nothing more precise exists.
    mentions = [m for field in ("desc", "texts", "title") for m in find_zone_mentions(parts[field])]
    precise = [m for m in mentions if m[0] not in BROAD_ZONES]
    zone = (precise or mentions or [(None, None)])[0][1]
    zone_keys = normalize_zones(full)
    where = f" sur la zone « {zone} »" if zone else ""
    if damage:
        claim = f"L'image {name} montre un dommage ({severity}){where}."
    else:
        claim = f"L'image {name} ne montre pas de dommage notable{where}."
    source_field = "desc" if parts["desc"] else "title" if parts["title"] else "text"
    store.add(
        Evidence(
            evidence_id=unique_id(store, f"{evidence_base_id(att.path)}-{'damage' if damage else 'clear'}"),
            source_type=SourceType.IMAGE,
            source_ref=f"{name}#{source_field}",
            claim=claim,
            confidence=0.9 if damage else 0.86,
            attributes={
                "zone": zone,
                "zone_keys": zone_keys,
                "severity": severity,
                "damage_detected": damage,
                "backend": "svg",
                "detections": [],
            },
        )
    )
    return []


# --- YOLO engine ----------------------------------------------------------------------


class YoloDamageDetector:
    """Wraps ultralytics. Replace `predict` with a fake in tests.

    predict(path) -> [{"class_name": str, "confidence": float, "box": [x1, y1, x2, y2]}]
    (box in pixels). Raises ModelUnavailable when the model cannot be used.
    """

    def __init__(self, weights_path: str | Path | None = None, conf: float = YOLO_CONFIDENCE_THRESHOLD):
        self.weights_path = Path(weights_path) if weights_path else Path(config.YOLO_WEIGHTS_PATH)
        self.conf = conf
        self._model = None

    def _load(self):
        if self._model is not None:
            return self._model
        try:
            from ultralytics import YOLO  # lazy: heavy optional dependency
        except Exception as exc:  # ImportError, or a broken torch install
            raise ModelUnavailable(f"ultralytics non installé ({type(exc).__name__})") from exc
        if not self.weights_path.is_file():
            raise ModelUnavailable(f"poids introuvables : {self.weights_path}")
        try:
            self._model = YOLO(str(self.weights_path))
        except Exception as exc:
            raise ModelUnavailable(f"chargement des poids impossible ({type(exc).__name__}: {exc})") from exc
        return self._model

    def predict(self, path: str) -> list[dict[str, Any]]:
        model = self._load()
        detections = []
        for result in model.predict(str(path), conf=self.conf, verbose=False):
            names = result.names
            for box in result.boxes:
                detections.append(
                    {
                        "class_name": str(names[int(box.cls[0])]),
                        "confidence": float(box.conf[0]),
                        "box": [float(v) for v in box.xyxy[0].tolist()],
                    }
                )
        return detections


def _box_position(box: list[float], size: tuple[int, int]) -> str:
    w, h = size
    cx, cy = (box[0] + box[2]) / 2 / w, (box[1] + box[3]) / 2 / h
    horizontal = "left" if cx < 1 / 3 else "center" if cx < 2 / 3 else "right"
    vertical = "top" if cy < 0.5 else "bottom"
    return f"image_{horizontal}_{vertical}"


def _severity_from_area(rel_area: float) -> str:
    for limit, label in SEVERITY_AREA_THRESHOLDS:
        if rel_area < limit:
            return label
    return "severe"


def analyze_yolo(
    att: Attachment, store: EvidenceStore, detector: YoloDamageDetector, size: tuple[int, int], blurry: bool
) -> list[AgentError]:
    name = Path(att.path).name
    try:
        raw = detector.predict(att.path)
    except ModelUnavailable as exc:
        return [_error(ErrorState.NEEDS_HUMAN_REVIEW, f"{VEHICLE_UNAVAILABLE_MSG} ({name})", att, reason=str(exc))]

    w, h = size
    detections = []
    for d in raw:
        if float(d.get("confidence", 0)) < YOLO_CONFIDENCE_THRESHOLD:
            continue
        x1, y1, x2, y2 = (float(v) for v in d["box"])
        rel_area = max(0.0, (x2 - x1) * (y2 - y1)) / float(w * h)
        class_name = str(d.get("class_name", ""))
        detections.append(
            {
                "class_name": class_name,
                "damage_type": CLASS_MAP.get(class_name.lower(), "unknown"),
                "confidence": round(float(d["confidence"]), 4),
                "box": [x1, y1, x2, y2],
                "relative_area": round(min(rel_area, 1.0), 4),
                "position": _box_position([x1, y1, x2, y2], size),
            }
        )

    factor = BLUR_CONFIDENCE_FACTOR if blurry else 1.0
    if detections:
        largest = max(detections, key=lambda d: d["relative_area"])
        severity = _severity_from_area(largest["relative_area"])
        confidence = min(sum(d["confidence"] for d in detections) / len(detections), YOLO_MAX_CONFIDENCE)
        zone = largest["position"]
        types = sorted({d["damage_type"] for d in detections})
        claim = (
            f"Le détecteur repère {len(detections)} dommage(s) ({', '.join(types)}) sur {name} ; "
            f"sévérité estimée {severity}, position approximative dans l'image : {zone}."
        )
    else:
        severity, confidence, zone = "none", YOLO_NO_DETECTION_CONFIDENCE, None
        claim = f"Le détecteur ne repère aucun dommage sur {name}."
    if blurry:
        claim += " Image floue : confiance réduite."

    damage = bool(detections)
    store.add(
        Evidence(
            evidence_id=unique_id(store, f"{evidence_base_id(att.path)}-{'damage' if damage else 'clear'}"),
            source_type=SourceType.IMAGE,
            source_ref=f"{name}#yolo",
            claim=claim,
            confidence=round(confidence * factor, 4),
            attributes={
                "zone": zone,
                "zone_keys": [],  # image position cannot be mapped to a vehicle side
                "zone_approximate": True,
                "severity": severity,
                "damage_detected": damage,
                "backend": "yolo",
                "detections": detections,
                "blurry": blurry,
            },
        )
    )
    return []


# --- Agent ------------------------------------------------------------------------------


def choose_backend(path: str, forced: str | None = None) -> str | None:
    if forced:
        return forced
    suffix = Path(path).suffix.lower()
    if suffix in SVG_EXTENSIONS:
        return "svg"
    if suffix in RASTER_EXTENSIONS:
        return "yolo"
    return None


def _is_image(att: Attachment) -> bool:
    return att.type == "image" or Path(att.path).suffix.lower() in SVG_EXTENSIONS | RASTER_EXTENSIONS


def _process(att: Attachment, store: EvidenceStore, backend: str | None, detector: YoloDamageDetector | None) -> tuple[list[AgentError], YoloDamageDetector | None]:
    name = Path(att.path).name
    engine = choose_backend(att.path, backend)
    if engine not in BACKENDS:
        return [_error(ErrorState.INVALID_INPUT, f"Moteur image inconnu {engine!r} pour {name}", att)], detector
    if Path(att.path).stat().st_size == 0:
        return [_error(ErrorState.LOW_QUALITY, f"Image vide (0 octet) : {name}", att)], detector
    if engine == "svg":
        return analyze_svg(att, store), detector

    errors: list[AgentError] = []
    size, blurry, problem = check_raster_quality(att.path)
    if problem:
        return [_error(ErrorState.LOW_QUALITY, f"Image inexploitable : {name} ({problem})", att)], detector
    if blurry:
        errors.append(_error(ErrorState.LOW_QUALITY, f"Image floue : {name} (analyse poursuivie, confiance réduite)", att))
    detector = detector or YoloDamageDetector()
    errors += analyze_yolo(att, store, detector, size, blurry)
    return errors, detector


def run(
    claim: Claim, store: EvidenceStore, backend: str | None = None, detector: YoloDamageDetector | None = None
) -> list[AgentError]:
    """Analyze every image attachment. backend forces 'svg' or 'yolo' for all images."""
    errors: list[AgentError] = []
    for att in claim.attachments:
        if not _is_image(att) or not att.exists:
            continue  # non-image ignored; missing file already reported by validation
        try:
            new_errors, detector = _process(att, store, backend, detector)
            errors += new_errors
        except Exception as exc:  # one bad image must not stop the others
            errors.append(
                _error(ErrorState.EXTRACTION_FAILED, f"Erreur inattendue sur {Path(att.path).name} : {type(exc).__name__}: {exc}", att)
            )
    return errors
