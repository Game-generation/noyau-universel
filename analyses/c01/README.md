# Noyau universel — revue de C01 et choix pour la suite

**26 décembre 2026 · Révision étudiée [f66fe49](https://github.com/ThomasValbret/noyau-universel/commit/f66fe49501513ffe1589e6cc1ac9a9c143c61556) · Noyau Python 0.1.0a3.**

**Je conserverais C01 comme référence de comportement. Je corrigerais l’identité avant de figer les échanges et je garderais la composition complète hors des boucles fréquentes.** Les premiers travaux sur les interfaces spatiales et les relations sans carte peuvent avancer en parallèle. Ils donneront une épreuve de généralité plus utile qu’une nouvelle couche de contrats abstraits.

La [PR 3](https://github.com/ThomasValbret/noyau-universel/pull/3) inclut la [PR 2](https://github.com/ThomasValbret/noyau-universel/pull/2) et la [PR 1](https://github.com/ThomasValbret/noyau-universel/pull/1). À la prise de référence, toutes trois étaient ouvertes. [main à cette date](https://github.com/ThomasValbret/noyau-universel/tree/1818e764b42b77a2a05e6b04613ad2707655e3f0) portait le cadrage documentaire. L’analyse se place au sommet des trois travaux, sur les 67 fichiers de l’arbre `71b0fc4aec7562c771db502d4cdb27a9294608a2`. Aucun changement de la bibliothèque, du paquet ou de la CI dans cette revue.

## Où aller selon la décision à prendre

| Question | Analyse et preuve |
| --- | --- |
| Peut-on reprendre une partie sans changer son avenir ? | [Identité, révisions et ordre temporel](CONTRATS.md) · [quatre tests de correction](identites.py) |
| Peut-on appeler C01c pour chaque petite évolution ? | [Durées, allocations, capacité et remèdes](COUT.md) · [données mesurées](mesures.json) |
| Que doit avoir en commun une pièce, un signal et un engagement ? | [Critique de conception, contre-exemples et critères C02–C09](CONCEPTION.md) · [essais de composition](compositions.py) |

## Décisions proposées par priorité

| Priorité | Motif vérifié ou risque | Condition de sortie |
| --- | --- | --- |
| **1. Corriger l’identité** avant de promettre une reprise fiable aux extensions Python | Une sous-classe vide de `StableId` suffit à produire deux rangs pour une même clé portable. Une commande bloquée devient exécutable après reprise. | Rejet avant toute mutation ou normalisation complète. Les quatre cas d’identité passent en plus de la suite existante. |
| **2. Protéger la progression** avant d’utiliser la composition à haute fréquence | Sur ce banc, le cycle d’une commande passe de 11,33 ms à 1 201 ms après 128 acceptations. Le budget de nœuds peut être épuisé bien avant le plafond d’entrées. | Tester une implémentation incrémentale contre la référence, avec un historique croissant, une seule nouvelle commande, des refus, une saturation et une reprise. |
| **3. Clarifier ce qui est terminé** avant de brancher plusieurs producteurs | Le tic acquitté peut encore avoir du travail. Une révision figée devenue caduque bloque la tête de file. | Lecture du prochain travail et des blocages sans décoder la sauvegarde, politique de clôture et de réémission documentée. |
| **4. Réduire les dépendances des premiers lots** | Le plan C02 tire les stocks transactionnels dans un assemblage statique. C03 rassemble déjà relation et transmission d’information. | Deux petits exemples autonomes, chacun avec une substitution de fournisseur et un contre-exemple qui doit échouer. |
| **5. Fixer la portée de l’engagement** avant les transferts économiques ou matériels entre autorités | Avec deux écritures indépendantes, une destination pleine laisse la source débitée. Cette limite est annoncée dans C01. | Conservation en cas de refus, interruption et rejeu. Un transfert différé doit montrer qui détient ce qui est en transit. |

## Ce qui a changé depuis la première critique

La réserve sur l’absence de commande et de reprise commune est levée pour **une file et un propriétaire**. C01b engage l’état, la révision et le reçu ensemble. C01c garde aussi les refus et distingue le traitement de l’acquittement. Il faut préserver cette nuance. L’ancien échec de démarrage de la CI a été résolu. Les campagnes [C01a](https://github.com/ThomasValbret/noyau-universel/actions/runs/51873994288), [C01b](https://github.com/ThomasValbret/noyau-universel/actions/runs/51878500977) et [C01c](https://github.com/ThomasValbret/noyau-universel/actions/runs/51880030714) sont vertes sur leurs révisions respectives.

Le risque de surconception subsiste. L’arbre comporte 36 documents Markdown totalisant 408 264 octets, 7 fichiers sous `noyau/` pour 79 733 octets et 13 fichiers sous `tests/` pour 104 380 octets. Ce comptage décrit la surface à maintenir. **Le signe décisif sera le nombre de contrats qu’un client doit comprendre pour une opération simple.** Un lien dirigé doit fonctionner sans coordonnées, un calcul d’aire sans ordonnanceur. Je privilégierais une projection lisible dès ces premiers essais. Un moteur graphique complet peut attendre qu’une interaction ait besoin de lui.

## Vérification indépendante

| Exécution locale sur Linux x86-64 | Python 3.12.16 | Python 3.13.5 |
| --- | --- | --- |
| Suite fournie sur le code inchangé | 111 réussites | 111 réussites |
| 72 scénarios, chacun avec et sans reprises | 72 paires identiques | 72 paires identiques |
| Trois expériences de composition, dont un contre-exemple délibéré | 3 observations confirmées | 3 observations confirmées |
| Quatre critères d’identité sur le code inchangé | **4 échecs** | **4 échecs** |
| Variante de rejet testée dans une copie temporaire | 111 + 4 réussites | 111 + 4 réussites |
| Cas de frontière descriptifs | [Résultats](frontieres.json) | Sortie identique |
| Durées et essai de capacité | [Mesures](mesures.json) et [capacité](capacite.json) | Non mesurés |

Aucune mesure sur ARM64, aucune validation de jeu complet, de portage ou de persistance après coupure de courant. Les applications et les familles futures sont discutées comme critères d’admission. Les résultats locaux portent sur les modules disponibles.

## Reproduire depuis la racine

Le répertoire contient uniquement du matériel de revue et utilise la bibliothèque standard. Le bloc suivant lance les contrôles fonctionnels. Remplacer `python3.12` par `python3.13` pour la seconde configuration.

```bash
python3.12 -B -S -m unittest discover -s tests
python3.12 -B -S -m analyses.c01.parcours
python3.12 -B -S -m analyses.c01.compositions
python3.12 -B -S -m analyses.c01.frontieres
```

Le contrôle suivant **doit sortir avec le code 1 sur f66fe49**. Il exprime le comportement souhaité et reste séparé de la découverte automatique dans `tests/`. Après correction, exiger le code 0 et examiner les éventuels cas ignorés.

```bash
python3.12 -B -S -m analyses.c01.identites
```

Les trois expériences suivantes sont indépendantes. La première modifie exclusivement une copie temporaire de la base auditée. Les deux autres produisent du JSON sur la sortie standard. Réserver la mesure complète aux changements qui peuvent affecter les coûts.

```bash
python3.12 -B -S -m analyses.c01.experience
python3.12 -B -S -m analyses.c01.capacite
python3.12 -B -S -m analyses.c01.mesures
```

Le [modèle commun](modele.py) est un compteur entier. Les [parcours](parcours.py) et les [cas de frontière](frontieres.py) se lisent sans dépendre des aides de test du projet. Les recommandations de cette branche sont des propositions de revue, distinctes du [registre de décisions](../../docs/DECISIONS.md).
