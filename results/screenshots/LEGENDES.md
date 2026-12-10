# Légendes des captures d'écran

Captures pleine page de l'interface ClairSinistre (fenêtre 1440 × 900), produites par le test de bout en bout
`tests/e2e/test_parcours.py`. Toutes les données sont fictives.

| Fichier | Page | Ce qu'elle montre |
| --- | --- | --- |
| `01-accueil.png` | Accueil | Présentation de ClairSinistre en trois étapes (déposer, analyser, décider ou orienter), avertissement « prototype sur données fictives » et chiffres clés : 4 dossiers de référence, 50 % décidés automatiquement, 50 % orientés vers une revue, 100 % de citations valides. |
| `02-resultat-syn-001-couvert.png` | Résultat d'un dossier | CLM-SYN-001 couvert en décision automatique : montant proposé de 1 550 € (devis de 1 850 € moins 300 € de franchise), risque faible, aucun point d'attention, preuves utilisées pour la décision. |
| `03-resultat-syn-002-revue-humaine.png` | Résultat d'un dossier | CLM-SYN-002 confié à un gestionnaire (revue humaine) : le devis de réparation manque, le risque n'est pas évaluable et aucun montant n'est proposé. |
| `04-resultat-syn-003-verification.png` | Résultat d'un dossier | CLM-SYN-003 en revue de vérification : cinq points à vérifier reliés à leurs preuves, dont « Le devis est daté avant le sinistre » (devis du 18/11/2026, sinistre du 25/11/2026), risque élevé. |
| `05-resultat-syn-004-non-couvert.png` | Résultat d'un dossier | CLM-SYN-004 non couvert en décision automatique : panne mécanique sans collision, exclue de la garantie collision par la clause C-02. |
| `06-syn-003-clauses-citees.png` | Résultat d'un dossier, onglet « Clauses citées » | Clauses C-01 et C-04 de CLM-SYN-003 en clair, avec le badge « Citation vérifiée · niveau 3/3 » et le détail des trois niveaux de contrôle. |
| `07-syn-003-parcours.png` | Résultat d'un dossier, onglet « Parcours du dossier » | Frise des étapes de traitement de CLM-SYN-003 (validation, lecture des pièces, risque, clauses, décision, contrôle des citations, lettre) avec la durée de chacune. |
| `08-syn-003-projet-de-lettre.png` | Résultat d'un dossier, onglet « Projet de lettre » | Projet de lettre de CLM-SYN-003, à relire par un gestionnaire, et bouton de téléchargement au format texte. |
| `09-declarer-exemple-rempli.png` | Déclarer un sinistre | Formulaire rempli avec « Remplir avec un exemple » : police, date, type, description, montant et pièces d'exemple ; les vérifications en direct sont toutes conformes. |
| `10-declarer-exemple-resultat.png` | Résultat d'un dossier | Résultat du dossier déposé à partir de l'exemple : sinistre couvert, montant proposé de 1 550 €, un point d'attention (déclaration plus de 7 jours après les faits). |
| `11-declarer-sans-devis-revue-humaine.png` | Résultat d'un dossier | Dossier déposé avec une seule photo et sans devis : il est confié à un gestionnaire (revue humaine), car le devis de réparation manque. |
| `12-declarer-formulaire-incomplet.png` | Déclarer un sinistre | Formulaire vide : les informations à compléter sont listées et le bouton « Analyser le dossier » reste désactivé. |
| `13-file-de-revue.png` | File de revue | Dossiers en attente d'un gestionnaire, triés par priorité (CLM-SYN-003 en revue de vérification, puis les revues humaines), avec leur motif en clair et les actions disponibles. |
| `14-file-de-revue-orientation-validee.png` | File de revue | Après « Valider l'orientation » sur CLM-SYN-002 : statut « Orientation validée » avec la date, enregistré pour la démonstration. |
| `15-performance-et-limites.png` | Performance et limites | 4/4 dossiers de référence et 11/11 scénarios conformes, temps de traitement par étape, matrice de confusion XGBoost (ROC-AUC de 0,503, équivalente au hasard), comparaison vision, coût de 0 € en local et limites connues. |
| `16-methode.png` | Méthode | Parcours d'un dossier, rôle des modules, points d'attention S1 à S7 avec leurs poids, les cinq clauses en clair, contrôle des citations et ce que l'arbitre voit ou ne voit pas. |
| `17-mode-expert-syn-001.png` | Résultat d'un dossier, mode expert | CLM-SYN-001 avec le mode expert activé : identifiants de preuves (ev-…) visibles sur chaque carte et onglet « Mode expert » avec la décision et le registre de preuves en JSON. |
