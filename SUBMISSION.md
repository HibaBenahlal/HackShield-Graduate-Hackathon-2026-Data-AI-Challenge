# Rendu VeriClaim — Data Nomads

Le prototype prend un dossier de sinistre automobile et produit un registre de preuves, une décision de couverture, un score de risque explicable et un projet de lettre.

## Livrables

- [README](README.md) — installation et lancement du prototype et de l'interface.
- [Rapport PDF](results/rapport-vericlaim.pdf) et [source LaTeX actualisée](results/rapport-vericlaim.tex) - architecture, protocole, résultats et limites. Les chiffres de la dernière exécution figurent aussi dans les métriques JSON.
- [Exemple de décision](results/CLM-SYN-001.json) et [métriques de la démonstration](results/metrics.json).
- [Cas de revue fraude](results/CLM-SYN-003.json) et [évaluation complémentaire](results/scenario-evaluation.json).
- [Dossier personnalisé](data/custom-demo/claim.json) — exemple reproductible avec les pièces fictives du kit.
- [Contrat JSON de l'EvidenceStore](contracts/evidence-store.schema.json) et [tests du pipeline](tests/test_pipeline.py).

## Résultats vérifiés

Les quatre cas de référence concordent, dont deux orientations vers un gestionnaire.
Les décisions publiées ne contiennent aucune citation invalide sur ces quatre cas.
Les dix scénarios complémentaires concordent également. Les mesures de temps dans
[metrics.json](results/metrics.json) couvrent le traitement du dossier après
chargement des ressources, hors démarrage et écriture des fichiers. Le mode de base
n'appelle aucune API payante. Le coût de calcul local et les performances sur un
portefeuille réel restent à mesurer.

## Présentation orale — 6 minutes

| Temps | À présenter |
| --- | --- |
| 0:00–0:45 | Introduire le dossier automobile et les deux questions métier, la couverture contractuelle et le besoin éventuel d'une revue fraude. |
| 0:45–1:45 | Montrer le formulaire et le devis du cas 001, puis retrouver le montant et la date dans l'EvidenceStore. |
| 1:45–3:00 | Afficher la décision du cas 001, ouvrir les citations et expliquer les 1 550 € éligibles, soit 1 850 € de devis moins 300 € de franchise. |
| 3:00–4:15 | Ouvrir le cas 003, montrer la contradiction et expliquer le passage en revue fraude. Mentionner le cas 002, orienté vers une revue humaine pour pièce manquante. |
| 4:15–5:15 | Présenter les résultats sur les quatre cas synthétiques, dont deux revues et zéro citation invalide dans les sorties. |
| 5:15–6:00 | Expliquer les limites du corpus synthétique et des cinq clauses. Donner la latence mesurée dans les métriques et préciser que le mode de base s'exécute localement sans appel à une API payante. |

## A remettre

- [ ] depot lisible avec instructions d'installation ;
- [ ] prototype executable sur au moins un dossier complet ;
- [ ] schema ou contrat de l'EvidenceStore ;
- [ ] au moins une decision avec citations verifiables ;
- [ ] score de fraude et explication des signaux ;
- [ ] cas d'erreur ou de revue humaine ;
- [ ] evaluation avec protocole et chiffres ;
- [ ] limites, cout, latence et risques ;
- [ ] presentation de 5 a 8 minutes ;
- [ ] aucune donnee personnelle ni secret dans le depot.

## Format de demonstration

1. Presenter le dossier entrant.
2. Montrer les sorties des specialistes.
3. Montrer l'EvidenceStore et les identifiants de preuves.
4. Afficher la decision, les citations et le score de fraude.
5. Executer un cas degrade et expliquer le comportement attendu.

## Questions de soutenance

- Quelle partie est deterministe et quelle partie est probabiliste ?
- Comment empechez-vous l'arbitre d'utiliser une piece brute ?
- Comment detectez-vous une citation inventee ?
- Quels cas doivent obligatoirement etre transmis a un humain ?
- Qu'avez-vous mesure, et quelles erreurs restent non mesurees ?
