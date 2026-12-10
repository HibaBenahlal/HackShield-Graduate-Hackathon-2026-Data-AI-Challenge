"""Project paths and environment settings (read from .env)."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent

load_dotenv(PROJECT_ROOT / ".env")

DATA_DIR = PROJECT_ROOT / "data"
SYNTHETIC_DIR = DATA_DIR / "synthetic-dataset"
SAMPLE_CLAIM_DIR = DATA_DIR / "sample-claim"
VEHIDE_DIR = DATA_DIR / "vehide"
CONTRACTS_DIR = PROJECT_ROOT / "contracts"
RESULTS_DIR = PROJECT_ROOT / "results"

CLAIMS_PATH = SYNTHETIC_DIR / "claims.json"
POLICIES_PATH = SYNTHETIC_DIR / "policies.json"
EXPECTED_RESULTS_PATH = SYNTHETIC_DIR / "expected-results.json"
CONTRACT_MD_PATH = SYNTHETIC_DIR / "contracts" / "auto-policy-synthetic.md"
SAMPLE_CLAIM_PATH = SAMPLE_CLAIM_DIR / "claim.json"
SAMPLE_EXPECTED_STORE_PATH = SAMPLE_CLAIM_DIR / "expected-evidence-store.json"
EVIDENCE_STORE_SCHEMA_PATH = CONTRACTS_DIR / "evidence-store.schema.json"

LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_MODEL = os.getenv("LLM_MODEL", "ollama/qwen2.5:7b")
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")


# Optional vision model (image agent, "yolo" backend). Relative paths are resolved
# against the project root.
_yolo_weights = Path(os.getenv("VERICLAIM_YOLO_WEIGHTS") or "models/vehide_yolov8.pt")
YOLO_WEIGHTS_PATH = _yolo_weights if _yolo_weights.is_absolute() else PROJECT_ROOT / _yolo_weights
