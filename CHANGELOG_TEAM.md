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

## Étape 2 - Validation du dossier et agents déterministes

Aucun LLM ni analyse d'image à cette étape. Les fichiers de `data/` et `contracts/` ne sont pas modifiés.

### Ajouté
- `vericlaim/validation.py` : `ValidationResult` (`is_valid`, `policy`, `errors`, `missing_documents`, `warnings`) et `validate_claim(claim, policies)`, qui ne lève jamais d'exception.
  - Police : recherche dans `policies.json`, sinon police « inline » construite depuis le bloc `policy` du dossier (`product="inline"`, couverture libellée mappée via `COVERAGE_ALIASES`, ex. « dommages collision » → `collision_damage`). Police introuvable → `invalid_input`, dossier invalide.
  - Champs : date ISO valide, description non vide, montant > 0 s'il est présent → sinon `invalid_input`, dossier invalide.
  - Pièces : absente → avertissement ; extension non supportée → `invalid_input` (bloquant seulement si aucune autre pièce utilisable) ; fichier vide → `low_quality`.
  - Pièces requises (sinistre `collision` ou `unknown`) : `repair_estimate` (nom ou contenu évoquant « devis », « estimate », « repair ») et `damage_photo`. Un manque ne rend pas le dossier invalide : il produit une erreur `needs_human_review` (clause C-03).
- `vericlaim/agents/base.py` : `unique_id` (suffixes `-2`, `-3`…), `safe_run` (toute exception → `extraction_failed`), `parse_iso_date`, `fmt_amount`.
- `vericlaim/agents/form_agent.py` : preuves `form` `ev-form-incident-date`, `-incident-type`, `-amount`, `-description` (`declared_severity` major/minor/unknown), `-risk-indicators` (`overnight`, `alleged`, `no_witness`, confiance 0,7) et `-declared-at` (`reporting_delay_days`).
- `vericlaim/agents/policy_agent.py` : preuves `contract` `ev-policy-coverage`, `ev-policy-period` (`incident_in_period`, `policy_age_days_at_incident` ; confiance 0,5 sans dates), `ev-policy-incident-covered` (dict `INCIDENT_COVERAGE` : collision → collision_damage, theft → theft, glass/glass_breakage → glass, mechanical_failure → aucune garantie).
- `vericlaim/agents/document_agent.py` : lecture `.txt` (UTF-8 puis cp1252) et `.pdf` (pypdf) ; regex FR/EN pour le montant total (séparateurs de milliers, virgule ou point décimal, EUR/€/euros), la date du devis (ISO ou jj/mm/aaaa), la zone et la référence. Preuves `pdf` `ev-pdf-estimate-amount`, `-date`, `-zone`, `-reference`. Document vide ou illisible → `low_quality` ; montant introuvable → `extraction_failed` (les autres champs sont conservés). Point d'extension `llm_fallback_extract(text)` (renvoie `None`).
- `vericlaim/inspect_claim.py` : CLI `python -m vericlaim.inspect_claim <CLAIM_ID> | --all [--brief]` et fonction `analyze_claim` réutilisable (validation + 3 agents via `safe_run` + contrôle du schéma JSON).
- `tests/test_agents_step2.py` : 39 tests (5 dossiers du dépôt, perturbations dans `tmp_path`, parsing des montants, ids uniques, conformité au schéma).
- `requirements.txt` : `pypdf`.

### Modifié
- `Policy.effective_from` / `effective_to` deviennent optionnels (`None`) pour représenter une police inline sans dates.
- `Claim.source_file` (optionnel) : nom du fichier JSON source, renseigné par `load_claims`. Il sert à construire les `source_ref` (`claims.json#/incident/date` ou `claim.json#/incident/date`).
- `README.md` : nom d'équipe (Data-Nomads), structure du code et commande `inspect_claim`.

### Choix
- Le schéma n'a pas de `source_type` « document » : les preuves issues des devis utilisent `pdf`, y compris pour un `.txt`.
- Quand le formulaire ne donne pas de type de sinistre (CLM-DEMO-001), l'agent police le déduit de la description (« choc » → collision), avec une confiance de 0,7 et `incident_type_inferred_from_description: true`. La preuve formulaire, elle, reste `unknown`.
- Les indices de risque sont des indices, pas des preuves de fraude (clause C-04). Le score de fraude sera calculé à une étape ultérieure.
- Un fichier vide est signalé par la validation et par l'agent document (champ `agent` différent) : chacun reste utilisable seul.

## Étape 3 - Agent image et normaliseur de zones

Les fichiers de `data/` et `contracts/` ne sont pas modifiés.

### Ajouté
- `vericlaim/zones.py` :
  - dictionnaire `ZONES` (zone canonique snake_case → expressions FR/EN), avec les variantes gauche/droite générées pour portières, ailes, phares, feux, rétroviseurs, roues et côtés ;
  - `normalize_zones(text)` : insensible à la casse et aux accents, accepte `-`/espace/apostrophe et un pluriel en `s`, garde l'ordre d'apparition sans doublon ; quand deux expressions se chevauchent, la plus longue gagne (« rear bumper » → `rear_bumper`, pas `rear`) ;
  - `find_zone_mentions`, `zone_position`, `zone_side` (`front_left`, `rear`, `right`…) ;
  - `zones_overlap(a, b)` : zone commune, ou zones adjacentes. Sont adjacentes deux zones de même position avant/arrière + côté, une zone large (`front`, `rear`, `side_left`, `side_right`) et les zones qu'elle contient, ou une paire de la table `ADJACENCY` (ex. capot–pare-brise, pare-chocs avant–aile avant).
- `vericlaim/agents/image_agent.py` : `run(claim, store, backend=None, detector=None)`.
  - Moteur `svg` : lecture de `<title>`, `<desc>` et `<text>` par `xml.etree`. DOCTYPE/ENTITY refusés. « aucun dommage / sans dommage / intact / no damage » → `damage_detected=False`, `severity="none"`, confiance 0,86. Sinon « zone rouge / dommage / damage / choc… » → dommage, `moderate` par défaut (`minor`/`severe` selon les mots), confiance 0,9. SVG non analysable → `low_quality` ; aucun indice → `needs_human_review`.
  - Moteur `yolo` : classe `YoloDamageDetector` (import paresseux d'ultralytics, `predict(path)` remplaçable en test), seuil 0,35, `CLASS_MAP` (classes VehiDE + noms anglais → dent, scratch, crack, glass_shatter, lamp_broken, tire_flat, missing_part, unknown). Sévérité selon la surface relative de la plus grande boîte (< 2 % minor, < 10 % moderate, sinon severe). Position approximative dans l'image (`image_left_bottom`…, `zone_approximate: true`, `zone_keys` vide). Confiance = moyenne plafonnée à 0,85 ; aucune détection → `none` / 0,6. Modèle indisponible → `needs_human_review`, aucune preuve.
  - Contrôle qualité Pillow des images raster : illisible ou corrompue → `low_quality` (arrêt) ; moins de 224 px → `low_quality` (arrêt) ; floue (variance de `FIND_EDGES`, bordure exclue, seuil `BLUR_EDGE_VARIANCE_THRESHOLD = 30`) → `low_quality`, mais l'analyse continue avec une confiance × 0,7.
  - Identifiants alignés sur `expected-evidence-store.json` : `ev-image-<nom sans "damage-">-damage|-clear`, via `unique_id`.
- `tests/test_image_agent.py` : 25 tests (zones, 5 dossiers, SVG malformé ou avec entités, PNG trop petit, JPG corrompu, PNG sans poids, faux détecteur YOLO, flou, ids uniques, schéma JSON).
- `requirements-vision.txt` : `ultralytics` (optionnel).

### Modifié
- `document_agent` : `ev-pdf-estimate-zone` gagne `attributes.zone_keys`.
- `inspect_claim.analyze_claim` : `image_agent` est lancé via `safe_run` après `document_agent`.
- `config.py` : `YOLO_WEIGHTS_PATH`, lu depuis `VERICLAIM_YOLO_WEIGHTS` (défaut `models/vehide_yolov8.pt`, relatif à la racine). Ajouté aussi à `.env.example`.
- `requirements.txt` : `Pillow`.
- `README.md` : agent image, moteurs, `VERICLAIM_YOLO_WEIGHTS`, `requirements-vision.txt`.

### Choix
- Libellé de zone d'une image SVG : première zone précise trouvée dans `desc`, puis `<text>`, puis `title`. Les zones larges (« vue avant », « arrière ») ne servent qu'à défaut. `zone_keys` contient toutes les zones du texte.
- La position d'une boîte YOLO est exprimée dans le repère de l'image : sans connaître l'angle de prise de vue, la gauche de l'image n'est pas la gauche du véhicule. Elle n'est donc pas convertie en `zone_keys`.
- Les tests forcent un chemin de poids inexistant (fixture) pour ne jamais dépendre d'un modèle présent sur la machine.

## Étape 4 - Corrections ciblées du moteur de décision

Les fichiers du kit dans `data/` et `contracts/` ne sont pas modifiés. La chaîne de production reste `vericlaim/core.py`.

### Ajouté
- **Signal S7 « devis daté avant le sinistre »** (poids 0,35) : `extract_attachment` lit la ligne « Date du devis » (ISO ou jj/mm/aaaa) dans l'attribut `estimate_date`. Si cette date précède la date du sinistre, S7 cite `ev-form-incident` et la preuve du devis, et ajoute une contradiction matérielle (cohérence `inconsistent`, donc revue de vérification). Comme les autres signaux, il ne s'applique qu'aux collisions : CLM-SYN-004 (panne) reste à risque faible.
- **Signal S3 « zone du devis ≠ zone de l'image »** (poids 0,15, non matériel) : `zone_keys` du devis et des images endommagées comparées avec `zones_overlap` (zone commune ou voisine).
- Table `SIGNAL_WEIGHTS` dans `core.py` : source unique des poids S1 à S7 (aussi affichés par l'interface).
- **Contrôle des citations niveau 3** (`vericlaim/citations.py`) : `CLAUSE_DECISIONS` (C-01 → couvert, non couvert, revue de vérification ; C-02 → non couvert ; C-03 → revue humaine ; C-04 → revue de vérification ; C-05 → couvert). La clé d'issue est la route si elle vaut `human_review` ou `fraud_review`, sinon la décision. Une décision « couvert » doit citer `ev-policy-coverage` et un devis ; « non couvert » doit citer `ev-form-incident` et `ev-policy-coverage`. Les contrôles existants (identifiant existant, sens de la clause par regex, identifiants en double) sont conservés.
- `citation_report(decision, store)` : niveau atteint (0 à 3) et raison pour chaque citation, exigences de l'issue et liste des problèmes. `validate_citations` reste booléenne pour `run.py` et `evaluate.py`.
- Décision enrichie : `rule_fired` (règle appliquée, en clair) et `latency_ms` (validation, extraction, risque, clauses, décision, citations, lettre).
- `data/eval-fixtures/repair-estimate-2027-01-04.txt` (+ `README.md`) : copie du devis du kit datée du 4 janvier 2027.
- `evaluate.py` : scénario `devis-anterieur` (sinistre du 20/11/2026, devis du 18/11/2026) qui doit aboutir en revue de vérification.
- `tests/test_engine_rules.py` : 23 tests (date et zones extraites, S7 sur SYN-003, S7 absent hors collision, S7 seul suffisant, S3 non matériel, niveau 3 des citations dont covered + C-04, covered sans devis, not_covered + C-05 et C-09 rejetés, formule de confiance, seuil de 0,70, états d'erreur officiels, `rule_fired` et `latency_ms`).

### Modifié
- Extraction SVG : la zone n'est plus écrite en dur. Elle vient de `normalize_zones` appliqué au texte du SVG (`desc`, puis `<text>`, puis `title`) : `zone` = première zone précise, `zone_keys` = toutes les zones. Un SVG qui déclare un DOCTYPE ou des entités est refusé (`low_quality`).
- Devis : attributs `zone_keys` et `estimate_date`.
- **Confiance calculée** : (moyenne + minimum) / 2 des confiances des preuves citées × (1 − score de risque / 2), 0,5 sans preuve. Une décision automatique sous 0,70 passe en revue humaine (citation de C-03 si la clause est indexée). CLM-SYN-001 reste automatique (confiance 0,936).
- **États d'erreur officiels uniquement** : `schema_invalid` devient `extraction_failed` avec le détail dans le message ; `needs_human_review` est ajouté aux erreurs quand la route n'est pas automatique. L'arbitre ignore cette erreur informative.
- Le score de risque est plafonné à 1,0 (valeur flottante).
- `tests/test_pipeline.py` : recherche des statuts d'erreur dans la liste (et non plus en dernière position) et comparaison de l'arbitre rejoué hors `latency_ms`.
- `results/` régénéré avec `run.py --all` et `evaluate.py`.

### Scénario `date-fin`
Avec S7, le scénario `date-fin` (sinistre du 31/12/2026) passait en revue de vérification : le devis du kit est daté du 18/11/2026, donc avant le sinistre. Son oracle (couvert, automatique, 1 550 €) n'est pas modifié : ce scénario mesure la borne de fin de garantie, pas la date du devis. Il utilise désormais le devis de test daté du 4 janvier 2027 (même montant, même zone). Le comportement de S7 est mesuré séparément par le scénario `devis-anterieur`.

### Résultats
- 4 cas de référence conformes. CLM-SYN-003 : signaux S1, S2, S4, S5 et S7, score 1,0 (0,75 avant), risque élevé, revue de vérification.
- 11/11 scénarios conformes (10/10 avant).
- 115 tests pytest (86 avant).

## Étape 5 - Interface ClairSinistre

Refonte de l'interface Streamlit pour un gestionnaire de sinistres non technicien et pour le jury. Aucune nouvelle dépendance : Streamlit et Altair. Aucun appel réseau externe.

### Ajouté
- `app.py` : point d'entrée avec `st.navigation`, mise en page large, en-tête « ClairSinistre — Analyse explicable des sinistres auto — VeriClaim · Data Nomads » sur chaque page, interrupteur « Mode expert » dans la barre latérale.
- `.streamlit/config.toml` : thème clair, couleur principale bleu marine, police sans empattement, statistiques d'usage désactivées.
- `ui/theme.py` (CSS et en-tête), `ui/texts.py` (vocabulaire métier, glossaire, formats français, libellés des points d'attention et des clauses), `ui/components.py` (composants réutilisables), `ui/data.py` (analyses en cache, résultats publiés, dépôts, journal de revue).
- Six pages dans `ui/pages/` : Accueil, Déclarer un sinistre, Résultat d'un dossier, File de revue, Performance et limites, Méthode.
- `tests/test_ui.py` : 6 tests `streamlit.testing.v1.AppTest` (chaque page se charge sans exception, en mode normal et expert, sans mot accusateur ; SYN-001 affiche « couvert » et 1 550 ; SYN-003 en revue de vérification avec le devis antérieur ; la file contient SYN-002 et SYN-003 ; l'exemple déposé produit une décision ; formulaire incomplet non envoyable).

### Choix
- Couleur, icône et texte pour chaque issue (jamais la couleur seule) : vert couvert, rouge non couvert, orange revue humaine, violet revue de vérification.
- Le libellé `fraud_review` est affiché « revue de vérification », avec une explication. Les points d'attention décrivent des faits (« Le devis est daté avant le sinistre »), jamais une intention.
- Identifiants de preuves, scores bruts et JSON réservés au mode expert.
- Les pièces déposées sont enregistrées dans `data/raw/uploads/<id>/` et les actions de revue dans `results/tmp/review_log.json` : deux dossiers déjà ignorés par Git. Les actions de revue sont une démonstration et ne déclenchent aucun envoi.
- Les photos JPG ou PNG ne sont pas analysées sans le module de vision : le dossier part en revue humaine, avec un message qui l'explique.
- Le parcours affiché suit l'ordre réel d'exécution : le risque est évalué avant la recherche des clauses, car la recherche en dépend.
