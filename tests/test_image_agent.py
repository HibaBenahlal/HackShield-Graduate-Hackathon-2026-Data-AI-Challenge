"""Step 3: zone normalizer and image agent (svg + yolo engines)."""

import json
import random

import pytest
from PIL import Image, ImageFilter

from vericlaim import config
from vericlaim.agents import image_agent
from vericlaim.agents.image_agent import YoloDamageDetector
from vericlaim.inspect_claim import analyze_claim, load_all_claims
from vericlaim.loaders import load_claims, load_policies, validate_against_contract_schema
from vericlaim.schemas import ErrorState, EvidenceStore
from vericlaim.zones import normalize_zones, zone_side, zones_overlap

ALL_CLAIMS = ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004", "CLM-DEMO-001"]


@pytest.fixture(scope="module")
def analyses():
    policies = load_policies(config.POLICIES_PATH)
    return {cid: analyze_claim(c, policies) for cid, c in load_all_claims().items()}


def image_evidences(store):
    return {e.evidence_id: e for e in store.evidences if e.source_type.value == "image"}


def states(errors):
    return [e.state for e in errors]


@pytest.fixture(autouse=True)
def no_yolo_weights(monkeypatch, tmp_path):
    """Never pick up real weights from the developer's machine."""
    monkeypatch.setattr(config, "YOLO_WEIGHTS_PATH", tmp_path / "absent-weights.pt")


# --- zones.py ----------------------------------------------------------------


def test_normalize_zones_order_and_dedup():
    assert normalize_zones("aile avant gauche et portiere avant gauche") == ["front_left_fender", "front_left_door"]
    assert normalize_zones("Portière avant gauche, PORTIERE AVANT GAUCHE") == ["front_left_door"]
    assert normalize_zones("Pare-chocs avant et pare choc arrière") == ["front_bumper", "rear_bumper"]
    assert normalize_zones("rear bumper") == ["rear_bumper"]  # longest match wins over "rear"
    assert normalize_zones("rétroviseur droit et capot") == ["right_mirror", "hood"]
    assert normalize_zones("") == [] and normalize_zones(None) == []


def test_zones_overlap_and_side():
    assert zones_overlap(["front_left_door"], ["front_left_fender"])
    assert not zones_overlap(["front_left_door"], ["rear_bumper"])
    assert zones_overlap(["hood"], ["hood"])
    assert zones_overlap(["side_left"], ["rear_left_door"])
    assert not zones_overlap(["front_left_door"], ["front_right_door"])
    assert not zones_overlap([], ["hood"])
    assert zone_side("front_left_door") == "front_left"
    assert zone_side("rear_bumper") == "rear"
    assert zone_side("side_right") == "right"


# --- Repository claims ----------------------------------------------------------


def test_demo_claim_images_match_expected_store(analyses):
    images = image_evidences(analyses["CLM-DEMO-001"].store)
    expected = json.loads(config.SAMPLE_EXPECTED_STORE_PATH.read_text(encoding="utf-8"))
    expected_ids = {e["evidence_id"] for e in expected["evidences"] if e["source_type"] == "image"}
    assert set(images) == expected_ids == {
        "ev-image-left-side-damage",
        "ev-image-front-bumper-clear",
        "ev-image-rear-view-clear",
    }
    left = images["ev-image-left-side-damage"]
    assert left.attributes["damage_detected"] is True
    assert left.attributes["severity"] == "moderate"
    assert "front_left_door" in left.attributes["zone_keys"]
    assert left.attributes["zone"] == "portiere avant gauche"
    assert left.attributes["backend"] == "svg" and left.attributes["detections"] == []
    assert left.source_ref == "damage-left-side.svg#desc"
    assert left.confidence == 0.9
    for eid in ("ev-image-front-bumper-clear", "ev-image-rear-view-clear"):
        ev = images[eid]
        assert ev.attributes["damage_detected"] is False
        assert ev.attributes["severity"] == "none"
        assert ev.confidence == 0.86
    assert "front_bumper" in images["ev-image-front-bumper-clear"].attributes["zone_keys"]
    assert "rear" in images["ev-image-rear-view-clear"].attributes["zone_keys"]


def test_syn_001_image_matches_estimate_zone(analyses):
    store = analyses["CLM-SYN-001"].store
    image = store.get("ev-image-left-side-damage")
    estimate_zone = store.get("ev-pdf-estimate-zone")
    assert image is not None and estimate_zone is not None
    assert estimate_zone.attributes["zone_keys"] == ["front_left_fender", "front_left_door"]
    assert zones_overlap(image.attributes["zone_keys"], estimate_zone.attributes["zone_keys"])


def test_syn_002_front_bumper_clear(analyses):
    ev = analyses["CLM-SYN-002"].store.get("ev-image-front-bumper-clear")
    assert ev is not None
    assert ev.attributes["damage_detected"] is False
    assert ev.attributes["zone"] == "pare-chocs avant"


def test_syn_004_has_no_image(analyses):
    assert image_evidences(analyses["CLM-SYN-004"].store) == {}


@pytest.mark.parametrize("claim_id", ALL_CLAIMS)
def test_stores_still_valid_and_unique(analyses, claim_id):
    a = analyses[claim_id]
    assert validate_against_contract_schema(a.store.to_contract_json()) == []
    ids = [e.evidence_id for e in a.store.evidences]
    assert len(ids) == len(set(ids))
    assert not any(e.agent == "image_agent" for e in a.errors)


# --- Perturbations ----------------------------------------------------------------


def claim_with(tmp_path, *names):
    raw = {
        "claim_id": "CLM-IMG",
        "policy_id": "POL-SYN-AUTO-001",
        "incident": {"date": "2026-11-17", "type": "collision", "description": "Impact."},
        "attachments": list(names),
    }
    (tmp_path / "claims.json").write_text(json.dumps([raw]), encoding="utf-8")
    (claim,) = load_claims(tmp_path / "claims.json")
    return claim


def noisy_png(path, size=(640, 480), blur=False):
    rnd = random.Random(42)
    img = Image.new("L", size)
    img.putdata([rnd.randint(0, 255) for _ in range(size[0] * size[1])])
    if blur:
        img = img.filter(ImageFilter.GaussianBlur(12))
    img.convert("RGB").save(path)


def test_malformed_svg_low_quality(tmp_path):
    (tmp_path / "damage-x.svg").write_text("<svg><title>dommage</title", encoding="utf-8")
    store = EvidenceStore(claim_id="X")
    errors = image_agent.run(claim_with(tmp_path, "damage-x.svg"), store)
    assert states(errors) == [ErrorState.LOW_QUALITY]
    assert image_evidences(store) == {}


def test_svg_with_entities_refused(tmp_path):
    (tmp_path / "evil.svg").write_text(
        '<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY a "dommage">]><svg><desc>&a;</desc></svg>', encoding="utf-8"
    )
    store = EvidenceStore(claim_id="X")
    assert states(image_agent.run(claim_with(tmp_path, "evil.svg"), store)) == [ErrorState.LOW_QUALITY]


def test_svg_severity_words(tmp_path):
    (tmp_path / "photo-capot.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"><desc>Choc important sur le capot</desc></svg>', encoding="utf-8"
    )
    store = EvidenceStore(claim_id="X")
    assert image_agent.run(claim_with(tmp_path, "photo-capot.svg"), store) == []
    ev = store.get("ev-image-photo-capot-damage")
    assert ev.attributes["severity"] == "severe" and ev.attributes["zone_keys"] == ["hood"]


def test_tiny_png_low_quality(tmp_path):
    Image.new("RGB", (50, 50), "white").save(tmp_path / "small.png")
    store = EvidenceStore(claim_id="X")
    errors = image_agent.run(claim_with(tmp_path, "small.png"), store)
    assert states(errors) == [ErrorState.LOW_QUALITY]
    assert "50x50" in errors[0].message
    assert image_evidences(store) == {}


def test_corrupt_jpg_low_quality(tmp_path):
    (tmp_path / "photo.jpg").write_bytes(b"\xff\xd8\xff\xe0 not really a jpeg")
    store = EvidenceStore(claim_id="X")
    assert states(image_agent.run(claim_with(tmp_path, "photo.jpg"), store)) == [ErrorState.LOW_QUALITY]


def test_valid_png_without_weights_needs_review(tmp_path):
    noisy_png(tmp_path / "photo.png")
    store = EvidenceStore(claim_id="X")
    errors = image_agent.run(claim_with(tmp_path, "photo.png"), store)
    assert states(errors) == [ErrorState.NEEDS_HUMAN_REVIEW]
    assert "modèle vision indisponible" in errors[0].message
    assert image_evidences(store) == {}


def test_missing_and_non_image_attachments_ignored(tmp_path):
    (tmp_path / "devis.txt").write_text("Total: 10 EUR", encoding="utf-8")
    store = EvidenceStore(claim_id="X")
    assert image_agent.run(claim_with(tmp_path, "absent.png", "devis.txt"), store) == []
    assert store.evidences == []


# --- Fake YOLO detector -------------------------------------------------------------


def test_fake_detector_large_dent(tmp_path, monkeypatch):
    noisy_png(tmp_path / "damage-front.png")
    monkeypatch.setattr(
        YoloDamageDetector,
        "predict",
        lambda self, path: [
            {"class_name": "mop_lom", "confidence": 0.95, "box": [0, 200, 400, 480]},
            {"class_name": "scratch", "confidence": 0.9, "box": [500, 10, 520, 30]},
            {"class_name": "dent", "confidence": 0.2, "box": [0, 0, 10, 10]},  # below threshold
        ],
    )
    store = EvidenceStore(claim_id="X")
    assert image_agent.run(claim_with(tmp_path, "damage-front.png"), store) == []
    ev = store.get("ev-image-front-damage")
    assert ev is not None and ev.source_ref == "damage-front.png#yolo"
    a = ev.attributes
    assert a["damage_detected"] is True and a["severity"] == "severe" and a["backend"] == "yolo"
    assert ev.confidence <= 0.85
    assert [d["damage_type"] for d in a["detections"]] == ["dent", "scratch"]
    assert a["zone"] == "image_left_bottom" and a["zone_approximate"] is True
    assert validate_against_contract_schema(store.to_contract_json()) == []


@pytest.mark.parametrize(
    "box, severity",
    [([0, 0, 60, 60], "minor"), ([0, 0, 200, 100], "moderate"), ([0, 0, 640, 480], "severe")],
)
def test_fake_detector_severity_from_area(tmp_path, monkeypatch, box, severity):
    noisy_png(tmp_path / "p.png")
    monkeypatch.setattr(YoloDamageDetector, "predict", lambda self, path: [{"class_name": "dent", "confidence": 0.5, "box": box}])
    store = EvidenceStore(claim_id="X")
    image_agent.run(claim_with(tmp_path, "p.png"), store)
    ev = store.get("ev-image-p-damage")
    assert ev.attributes["severity"] == severity and ev.confidence == 0.5


def test_fake_detector_no_detection(tmp_path, monkeypatch):
    noisy_png(tmp_path / "damage-rear.png")
    monkeypatch.setattr(YoloDamageDetector, "predict", lambda self, path: [])
    store = EvidenceStore(claim_id="X")
    assert image_agent.run(claim_with(tmp_path, "damage-rear.png"), store) == []
    ev = store.get("ev-image-rear-clear")
    assert ev.attributes["damage_detected"] is False
    assert ev.attributes["severity"] == "none"
    assert ev.confidence == 0.6


def test_blurry_image_continues_with_reduced_confidence(tmp_path, monkeypatch):
    noisy_png(tmp_path / "blur.png", blur=True)
    monkeypatch.setattr(YoloDamageDetector, "predict", lambda self, path: [])
    store = EvidenceStore(claim_id="X")
    errors = image_agent.run(claim_with(tmp_path, "blur.png"), store)
    assert states(errors) == [ErrorState.LOW_QUALITY]
    ev = store.get("ev-image-blur-clear")
    assert ev.attributes["blurry"] is True
    assert ev.confidence == pytest.approx(0.6 * image_agent.BLUR_CONFIDENCE_FACTOR)


def test_forced_backend_and_unique_ids(tmp_path, monkeypatch):
    noisy_png(tmp_path / "a.png")
    monkeypatch.setattr(YoloDamageDetector, "predict", lambda self, path: [])
    store = EvidenceStore(claim_id="X")
    claim = claim_with(tmp_path, "a.png", "a.png")
    assert image_agent.run(claim, store) == []
    assert {"ev-image-a-clear", "ev-image-a-clear-2"} <= store.ids()
    # Forcing the svg engine on a PNG fails cleanly.
    assert states(image_agent.run(claim_with(tmp_path, "a.png"), EvidenceStore(claim_id="Y"), backend="svg")) == [ErrorState.LOW_QUALITY]
