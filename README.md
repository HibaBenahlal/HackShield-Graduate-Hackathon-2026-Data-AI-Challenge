# VeriClaim Hackathon

## Prototype Data Nomads

Depuis la racine du projet, avec Python 3.11 ou plus récent :

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py --all
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_pipeline.py -v
.\.venv\Scripts\python.exe -m streamlit run app.py
```

`run.py --claim-id CLM-SYN-001` exécute un seul dossier. Les résultats JSON contiennent
les preuves, la décision et le projet de lettre. Avec Ollama actif, `--ollama-model llama3.2`
active le choix du ton de la lettre. Les faits et le routage restent calculés par les règles Python.

Les pièces alimentent l'EvidenceStore. La recherche BM25 ajoute les clauses pertinentes,
puis l'arbitre reçoit la fiche structurée. Le score de risque est un score de règles
et les résultats de référence servent uniquement à vérifier la sortie du pipeline.
La décision contient aussi la règle appliquée en clair (`rule_fired`), la **fiabilité des preuves**
citées (champ `confidence`) et la durée de chaque étape (`latency_ms`). La fiabilité des preuves
mesure la qualité des éléments cités, pas la certitude de la décision : un dossier aux preuves
fiables peut être confié à un gestionnaire (par exemple CLM-SYN-002, pièce manquante, 100 %).

La suite complète (moteur, agents et interface, 115 tests) demande seulement pytest en plus des
dépendances de base. Le pipeline de démonstration seul est vérifiable avec la commande unittest ci-dessus.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt pytest
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe evaluate.py
```

### Interface ClairSinistre

ClairSinistre (« Analyse explicable des sinistres auto ») est l'interface Streamlit du prototype.
Elle s'adresse à un gestionnaire de sinistres non technicien : vocabulaire métier, aucun
identifiant technique par défaut. Le **mode expert** de la barre latérale affiche les
identifiants de preuves, les scores bruts, le contrôle détaillé des citations et les JSON.

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

L'interface fonctionne sans appel réseau externe (aucune police ni image hébergée ailleurs,
statistiques d'usage désactivées dans `.streamlit/config.toml`). Elle lit les résultats publiés
dans `results/` : relancer `run.py --all` et `evaluate.py` pour les mettre à jour.

| Page | Contenu |
| --- | --- |
| Accueil | Le fonctionnement en trois étapes (déposer, analyser, décider ou orienter), les chiffres clés de `results/` et l'avertissement « prototype sur données fictives ». |
| Déclarer un sinistre | Formulaire guidé (police, date, type, description, montant, photos, devis) avec vérifications en direct et bouton « Remplir avec un exemple ». Les pièces sont enregistrées dans `data/raw/uploads/<id>/` (non versionné), le dossier est analysé puis la page Résultat s'ouvre. |
| Résultat d'un dossier | Carte de décision (couleur, icône et texte), détail du montant, règle appliquée et points à vérifier reliés à leurs preuves, niveau de risque, preuves, clauses citées avec leur niveau de vérification, parcours chronométré et projet de lettre téléchargeable. Un dossier s'ouvre aussi par lien : `/resultat?dossier=CLM-SYN-003`. |
| File de revue | Dossiers en revue humaine ou en revue de vérification, triés par priorité, filtrables, avec trois actions de démonstration enregistrées dans `results/tmp/review_log.json` (non versionné). |
| Performance et limites | Dossiers de référence et scénarios (attendu / obtenu), taux de revue, temps par étape, benchmark XGBoost, comparaison vision, coût et limites connues. |
| Méthode | Parcours d'un dossier, rôle des modules, points d'attention et leurs poids, clauses en clair, contrôle des citations, ce que l'arbitre voit et ne voit pas. |

Le libellé technique `fraud_review` est affiché « revue de vérification » : un point
d'attention déclenche une vérification par un gestionnaire, jamais une conclusion sur l'assuré.

Structure de l'interface :

```text
app.py               Point d'entrée : st.navigation, en-tête, mode expert
.streamlit/config.toml  Thème et désactivation des statistiques d'usage
ui/
  theme.py           Couleurs, CSS et en-tête commun
  texts.py           Vocabulaire métier, glossaire, formats français
  components.py      Carte de décision, jauge, preuves, clauses, parcours, lettre
  data.py            Analyses en cache, résultats publiés, dépôts, journal de revue
  pages/             Les six pages
```

### Test de bout en bout

`tests/e2e/test_parcours.py` parcourt l'interface dans un vrai navigateur avec Playwright :
accueil, résultats des quatre dossiers de référence, onglets, dépôt d'un dossier (avec et sans
devis), formulaire incomplet, file de revue, pages Performance et Méthode, mode expert et
rechargement. Il démarre lui-même `streamlit run app.py` sur un port libre, vérifie qu'aucune
exception n'apparaît et enregistre une capture pleine page à chaque étape dans
`results/screenshots/` (légendes prêtes pour le rapport dans
[LEGENDES.md](results/screenshots/LEGENDES.md)). Le journal de revue et les dossiers déposés
pendant le test sont remis à leur état initial à la fin.

Le test utilise Google Chrome déjà installé sur le poste (`channel="chrome"`). Sans Chrome,
installer le navigateur de Playwright avec `python -m playwright install chromium`.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-e2e.txt
.\.venv\Scripts\python.exe -m pytest -m e2e tests/e2e -v
```

Ces tests portent le marqueur `e2e` : la commande `pytest` par défaut ne les lance pas
(`addopts = -m "not e2e"` dans `pytest.ini`), et ils sont ignorés si Playwright n'est pas installé.

### Chaîne de production et outil d'inspection

La décision publiée est produite par **`vericlaim/core.py`**, utilisé par `run.py`,
`evaluate.py` et l'interface : validation, extraction des pièces, points d'attention,
recherche des clauses, arbitrage sur l'EvidenceStore seul et contrôle des citations.
`vericlaim/agents/` et `vericlaim/inspect_claim.py` forment l'**outil d'inspection détaillée
de l'extraction** : ils décomposent chaque pièce en preuves fines pour l'analyse et le
débogage, mais ne participent pas à la décision.

Points d'attention de `core.py` (collisions accompagnées d'un devis) : S1 écart déclaration /
devis (0,35), S2 gravité déclarée / image (0,20), S3 zone du devis différente de la zone de
l'image (0,15), S4 circonstances imprécises (0,10), S5 contrat récent (0,10), S6 déclaration
tardive (0,10), S7 devis daté avant le sinistre (0,35). S1 et S7 sont des contradictions
matérielles qui déclenchent une revue de vérification.

Le contrôle des citations (`vericlaim/citations.py`) vérifie trois niveaux : la référence existe,
le sens de la clause est vérifié, la clause est compatible avec l'issue (`CLAUSE_DECISIONS`).
Une décision « couvert » doit citer la police et un devis ; un refus doit citer la déclaration
et la police. `citation_report` donne le détail par citation, `validate_citations` reste booléenne.

### Inspection par les agents

La commande `vericlaim.inspect_claim` exécute les agents de validation et d'extraction. La décision finale du rendu est produite par `run.py`. Voir le [journal de l'équipe](CHANGELOG_TEAM.md).

#### Structure des agents

```text
vericlaim/
  config.py          Chemins du projet et lecture du .env
  schemas.py         Modèles Pydantic v2 (Claim, Policy, Evidence, EvidenceStore, Decision...)
  loaders.py         Chargement claims / polices / contrat / labels + validation JSON Schema
  validation.py      Validation du dossier (police, champs, pièces jointes, pièces requises)
  zones.py           Normaliseur de zones du véhicule (FR/EN -> front_left_door...) et adjacence
  inspect_claim.py   CLI : validation + agents déterministes sur un dossier
  agents/
    base.py            unique_id, safe_run (un agent ne fait jamais planter le pipeline)
    form_agent.py      Formulaire -> preuves "form" (date, type, montant, gravité, indices)
    policy_agent.py    Police -> preuves "contract" (garanties, période, sinistre couvert)
    document_agent.py  Devis .txt/.pdf -> preuves "pdf" (montant, date, zone, référence)
    image_agent.py     Photos -> preuves "image" (moteurs svg et yolo)
tests/               Tests pytest
```

#### Agent image et moteur vision optionnel

L'agent image choisit un moteur pour chaque pièce :

- **svg** (`.svg`, déterministe) : lit `<title>`, `<desc>` et `<text>` sans rien exécuter (DOCTYPE et entités refusés). Il en déduit dommage ou non, la sévérité et les zones normalisées. C'est le moteur des images synthétiques du dépôt.
- **yolo** (`.png`, `.jpg`, `.jpeg`) : contrôle qualité Pillow (fichier illisible, moins de 224 px sur un côté, image floue) puis détection de dommages avec ultralytics. Sévérité déduite de la surface de la plus grande boîte, position approximative dans l'image, confiance plafonnée à 0,85.

Le moteur YOLO est optionnel. Sans ultralytics ou sans fichier de poids, l'image passe en revue humaine (`needs_human_review`). Aucune preuve n'est inventée et le pipeline ne plante pas. Pour l'activer :

```powershell
pip install -r requirements-vision.txt     # ultralytics (installe torch, volumineux)
# Poids entraînés sur VehiDE, chemin relatif à la racine du projet ou absolu :
# .env -> VERICLAIM_YOLO_WEIGHTS=models/vehide_yolov8.pt   (valeur par défaut)
```

Les noms de classes du modèle sont traduits en types de dommage via `CLASS_MAP` dans `vericlaim/agents/image_agent.py`. Il contient les classes VehiDE et des noms anglais ; à vérifier contre les annotations téléchargées.

#### Inspecter un dossier (sans LLM)

```powershell
python -m vericlaim.inspect_claim CLM-SYN-001          # un dossier, EvidenceStore en JSON
python -m vericlaim.inspect_claim --all                # 4 dossiers synthétiques + CLM-DEMO-001
python -m vericlaim.inspect_claim --all --brief        # une ligne par preuve (dont les preuves image)
```

Pour chaque dossier : résultat de validation (police retenue, pièces manquantes, avertissements), EvidenceStore, erreurs observables (`invalid_input`, `low_quality`, `extraction_failed`, `needs_human_review`) et conformité au schéma `contracts/evidence-store.schema.json`. Code de sortie 1 si un EvidenceStore ne respecte pas le schéma.

### Dossier personnalisé

Depuis la racine du dépôt, exécuter l'[exemple de formulaire](data/custom-demo/claim.json).

```powershell
.\.venv\Scripts\python.exe run.py --claim-file data/custom-demo/claim.json --out results/tmp/custom-demo
```

Le fichier `custom-claim.json` contient la décision, le registre de preuves et le projet
de lettre. Le formulaire référence une police existante. Les chemins des pièces sont
relatifs au formulaire et doivent pointer vers des fichiers sous `data/`.
Le devis doit contenir une ligne telle que `Montant total TTC : 1850 EUR`.
Le PDF doit comporter du texte extractible. Les photos nécessitent les poids YOLO.

### Vision VehiDE

Utiliser un environnement séparé compatible avec Ultralytics et PyTorch, par exemple Python 3.11.

```powershell
python -m pip install -r requirements-vision.txt
python -m vision.prepare --preview data/raw/vehide-preview.jpg
python -m vision.prepare --limit 3000 --out data/raw/yolo-vehide
python -m vision.train --data data/raw/yolo-vehide/dataset.yaml --epochs 20
```

Pour comparer deux détecteurs avec le même split, installer CLIP via
`python -m pip install git+https://github.com/ultralytics/CLIP.git`, puis exécuter
`python -m vision.compare --data data/raw/yolo-vehide/dataset.yaml --trained CHEMIN_VERS_BEST.pt`.
Le test de faisabilité local a utilisé 64 images d'entraînement, 16 de validation et une époque sur CPU.

La préparation utilise la validation VehiDE si les photos correspondantes sont toutes disponibles.
Avec le téléchargement actuel, elle génère une validation locale avec une graine fixe.
Garder les données, les images converties et les poids d'entraînement en local.
L'analyse des SVG de démo lit leurs descriptions synthétiques. Pour des photos réelles,
l'agent accepte un détecteur YOLO et produit les types et coordonnées prédits,
avec `run.py --yolo-weights <poids>` si le dossier traité référence des photos.

### Modèles et évaluation complémentaires

```powershell
python -m pip install -r requirements-models.txt
python run.py --all --hybrid --out data/raw/hybrid
python run.py --all --bart-model facebook/bart-large-mnli --out data/raw/bart
python -m vericlaim.fraud_model --csv data/raw/fraud_oracle.csv
python run.py --all --fraud-model data/raw/fraud-model.json --out data/raw/hybrid-fraud
python evaluate.py
```

La recherche hybride utilise BGE-M3 et BGE Reranker v2 M3. `--encoder`,
`--reranker` et `--bart-model` acceptent aussi des chemins vers des poids locaux.
Le benchmark XGBoost lit un CSV Fraud Oracle au format d'origine, accessible via
[le dépôt qui héberge une copie du CSV](https://github.com/liam-knight/vehicle_fraud_detection/blob/main/data/fraud_oracle.csv).
Le modèle optionnel exige
au moins deux variables disponibles avant d'influencer le score. Le benchmark réalisé
a obtenu une ROC-AUC de 0,503 et un F1 de 0,114 sur 3 084 dossiers de test.
Les règles restent le mode par défaut.

### Périmètre vérifié

Les métriques dans `results/metrics.json` portent sur les quatre cas fournis.
Le pipeline de base utilise BM25, des règles explicables et une lettre à contenu déterministe.
Les onze scénarios supplémentaires dans `results/scenario-evaluation.json`
évaluent la robustesse avec des pièces fictives réutilisées. Le scénario `date-fin` utilise
le devis de test `data/eval-fixtures/repair-estimate-2027-01-04.txt`, daté après le sinistre ;
le scénario `devis-anterieur` vérifie que S7 déclenche une revue de vérification.
Les références de citations et le sens des cinq clauses fictives sont contrôlés.
Le [rapport technique](results/rapport-vericlaim.pdf) est disponible au format PDF.
English version: [report-vericlaim-en.pdf](results/report-vericlaim-en.pdf).

VeriClaim est un prototype de tri et d'arbitrage de sinistres d'assurance. Le systeme recoit un dossier de sinistre automobile et produit une decision traceable, un score de risque de fraude et un projet de lettre.

Ce depot est le kit de depart des equipes. Il contient le sujet, le perimetre recommande, les contrats d'echange, un dossier de demonstration et la grille d'evaluation.

## Demarrage rapide

1. Lire [BRIEF.md](BRIEF.md), puis choisir un niveau d'ambition.
2. Prendre connaissance du contrat [contracts/evidence-store.schema.json](contracts/evidence-store.schema.json).
3. Executer la chaine sur [data/sample-claim](data/sample-claim/).
4. Mesurer le resultat avec [EVALUATION.md](EVALUATION.md).
5. Pour noter les equipes, suivre [EVALUATOR_GUIDE.md](EVALUATOR_GUIDE.md).
6. Completer [SUBMISSION.md](SUBMISSION.md) avant la soutenance.
7. Pour le workflow des branches et les acces directs, suivre [COLLABORATION.md](COLLABORATION.md).
8. Pour les resultats et metriques a fournir, suivre [RESULTS_EXPECTATIONS.md](RESULTS_EXPECTATIONS.md).

## Travail demande aux equipes

Construire un prototype qui transforme un dossier de sinistre automobile en decision exploitable et verifiable.

Le prototype doit au minimum :

- recevoir et valider un dossier de sinistre ;
- analyser au moins deux modalites, par exemple formulaire + image ou formulaire + document ;
- produire des conclusions structurees dans l'EvidenceStore ;
- rechercher les clauses pertinentes du contrat et citer les preuves utilisees ;
- calculer un score de risque de fraude avec des signaux explicables ;
- prendre une decision ou orienter le dossier vers une revue humaine ;
- gerer au moins un fichier manquant, une information contradictoire ou une sortie invalide ;
- fournir une demonstration, des tests et des mesures ;
- documenter les choix techniques, les limites, la latence et le cout estime.

Les equipes peuvent choisir le niveau de base, intermediaire ou avance decrit dans [BRIEF.md](BRIEF.md). Elles doivent privilegier une chaine complete et mesuree plutot qu'une couverture superficielle de toutes les modalites.

## Dataset principal recommande

Le projet recommande **VehiDE** pour l'analyse des dommages automobiles. Il contient environ 13 945 photos haute resolution et plus de 32 000 instances annotees. La page du dataset indique une licence Apache 2.0. Les instructions de telechargement reproductibles sont dans [data/vehide/README.md](data/vehide/README.md).

Les images ne sont pas incluses dans GitHub en raison de leur taille ; chaque equipe les telecharge localement.

Le pack de cas synthetiques inclut aussi des declarations, polices, clauses de contrat et resultats attendus pour tester le flux complet : [data/synthetic-dataset/README.md](data/synthetic-dataset/README.md).



## Principes non negociables

- Les donnees de demonstration sont synthetiques : ne jamais deposer de donnees personnelles reelles.
- L'arbitre ne lit que l'EvidenceStore, jamais les pieces brutes.
- Toute affirmation de decision doit citer un `evidence_id` existant.
- Une sortie invalide doit etre rejetee explicitement et rester observable.
- Les secrets restent dans un fichier `.env` local et ne sont jamais commites.

## Structure

```text
BRIEF.md                 Sujet et objectifs
ARCHITECTURE.md          Architecture cible et flux de demo
DATASETS.md              Donnees autorisees et regles de confidentialite
EVALUATION.md            Mesures et grille de notation
SUBMISSION.md            Checklist de rendu des equipes
EVALUATOR_GUIDE.md       Procedure de notation commune
contracts/               Contrats JSON de l'interface entre agents
data/sample-claim/       Dossier synthetique de demonstration
data/synthetic-dataset/  Cas, polices et contrat synthetiques
data/vehide/             Instructions pour le dataset image principal
```

## Services optionnels

Une implementation locale est acceptable. Les services suivants sont facultatifs : un fournisseur LLM, Supabase pour la persistance et Langfuse pour la tracabilite. Les equipes doivent documenter leurs choix et les limites de leur prototype.

## Licence des donnees

Chaque equipe doit verifier la licence des jeux de donnees externes utilises et l'indiquer dans sa presentation. Le dossier `data/sample-claim` est synthetique et fourni uniquement pour la demonstration.
