# Pièces d'évaluation

Pièces fictives utilisées uniquement par `evaluate.py`. Elles ne modifient pas les pièces du kit.

- `repair-estimate-2027-01-04.txt` : copie du devis `data/sample-claim/repair-estimate.txt`
  (même montant, même zone) datée du 4 janvier 2027. Elle sert au scénario `date-fin`
  (sinistre du 31 décembre 2026) : le devis du kit, daté du 18 novembre 2026, serait
  antérieur au sinistre et déclencherait le signal S7, ce qui ne correspond pas à ce que
  ce scénario cherche à mesurer (la borne de fin de garantie).
