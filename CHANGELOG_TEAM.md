# Journal des modifications de l'équipe

Modifications apportées au kit de départ, étape par étape. Les fichiers de `data/` et `contracts/evidence-store.schema.json` ne sont pas modifiés.

## Étape 1 - Squelette, schémas et chargeurs

### Ajouté
- `vericlaim/__init__.py`, `vericlaim/agents/__init__.py` (vide).
- `vericlaim/config.py` : chemins du projet (data, contrats, résultats) et lecture du `.env` via python-dotenv (`LLM_MODEL`, `OLLAMA_BASE_URL`, `LLM_API_KEY`).
- `vericlaim/schemas.py` (Pydantic v2) :
  - enums `SourceType`, `DecisionType`, `Route`, `ConsistencyStatus`, `ErrorState` ;
  - `Attachment`, `Incident`, `Claim` (modèle unique pour les deux formats de claim), `Policy`, `ContractClause` ;
  - `Evidence` (id validé par `^ev-[a-z0-9-]+$`, confiance 0-1), `FraudAssessment`, `Consistency` ;
  - `EvidenceStore` avec `add` (refuse les ids en double), `get`, `ids`, `to_contract_json` ;
  - `AgentError`, `Decision` (format de RESULTS_EXPECTATIONS.md + `errors`, `missing_documents`).
- `vericlaim/loaders.py` : `load_claims`, `load_policies`, `load_contract`, `load_expected_results`, `validate_against_contract_schema`.
- `tests/test_schemas_loaders.py` : 10 tests (chargement des données, franchises, clauses, validation du contrat JSON, ids invalides et en double, pièce manquante).
- `requirements.txt` : pydantic>=2, python-dotenv, jsonschema, pytest.
- `pytest.ini` : `pythonpath = .` pour que les tests importent `vericlaim` sans installation.
- `CHANGELOG_TEAM.md` (ce fichier).

### Modifié
- `.env.example` : `LLM_MODEL=ollama/qwen2.5:7b` et `OLLAMA_BASE_URL=http://localhost:11434` ; les clés existantes sont conservées.
- `.gitignore` : `data/vehide/*` (sauf `README.md`), `*.pt`, `*.onnx`, `runs/`, `models/`, `.venv/`, `results/tmp/`. `.env` reste ignoré.
- `README.md` : ajout en tête de la section « Solution de l'équipe » ; le contenu d'origine est conservé.

### Choix de normalisation
- Le claim de `data/sample-claim/claim.json` n'a pas de `incident.type` : la valeur par défaut est `"unknown"`. `policy_id` vient de `policy.policy_id` et le montant de `incident.estimated_amount_eur`.
- Le type de pièce jointe est déduit de l'extension (`.txt`/`.pdf` → `document`). Le type déclaré dans le fichier source (ex. `"pdf"` pour `repair-estimate.txt`) est conservé dans `declared_type`.
- `to_contract_json()` omet les champs `None` (ex. `source_ref`), car le schéma impose une chaîne quand le champ est présent.
