# Décisions, hypothèses et points ouverts

**Registre initial — 26 décembre 2026.** Les décisions du demandeur priment. Les choix détaillés ci-dessous sont distingués des hypothèses techniques à éprouver. Ce registre ne présente pas un plan comme une réalisation.

## Décisions exprimées par Quentin

| ID | Décision | Motif et effet |
| --- | --- | --- |
| D01 | Constituer une bibliothèque généraliste de briques, objets ou processus | Réutilisation entre jeux, époques et simulations, au-delà d’un bac à sable de génération |
| D02 | Donner au noyau une architecture indépendante du Vaisseau | Il doit remplacer à terme les services concernés du Vaisseau ; les jeux sont des clients et épreuves |
| D03 | Fonctionner avec très peu de GPU, sur Chromebook | Le chemin minimal de simulation et d’inspection doit être CPU ; pas d’accélérateur requis |
| D04 | Inclure des familles non physiques, notamment relations et société | Elles doivent exister seules et pouvoir être reliées selon le contexte |
| D05 | Traiter le temps comme un déterminant commun sans rythme unique | Animation, déplacement, travail, événements et calendrier ne partagent pas nécessairement leur cadence |
| D06 | Prévoir une granularité fine et des assemblages pratiques | Tuiles de 1 m ou 0,5 m envisagées ; conduites sous-cellule ; caissons préfabriqués sans blocage du détail |
| D07 | Préparer d’autres langages et des usages hors navigateur | Modèles, formats et interfaces indépendants de la présentation |
| D08 | Publier README, arbre, plans et marches à suivre dans le nouveau dépôt GitHub | Le dépôt est la référence des documents techniques ; Notion conserve décisions et pointeurs |

D01/D03/D04/D07/D08 proviennent de la demande du 26 décembre 2026 dans ce projet. D02/D05/D06 reprennent aussi les échanges précédents et la ratification enregistrée dans [35m, §13.2–13.3](https://app.notion.com/p/44070f92670b8163b401df1a775ce9c2).

## Choix proposés dans ce cadrage

| ID | Proposition | Raison | Révision possible |
| --- | --- | --- | --- |
| P01 | 18 familles, avec sous-familles et capacités | Frontières explicites, notamment entre information, décision, relation et institution | Fusion/scission si les premières briques montrent un meilleur découpage |
| P02 | F00 réduit ; ordonnanceur F01 substituable par celui de l’hôte | Autonomie réelle et intégration progressive | Affiner les contrats à partir de deux usages indépendants |
| P03 | Python et bibliothèque standard comme première référence | Lisibilité, essais locaux, absence de dépendances lourdes | Mesurer puis porter les calculs qui le justifient |
| P04 | Un propriétaire par fait ; commandes et engagement coordonné | Éviter doubles stocks, dépenses, effets et états contradictoires | Implémentations de stockage différentes possibles sans changer le sens |
| P05 | Premier coordinateur dans un seul processus | Réduire le coût et rendre les transactions contrôlables | Distribution seulement sur besoin et protocole distincts |
| P06 | Profils E/N/S de reproductibilité | Séparer exactitude discrète, tolérances numériques et équivalence statistique | Chaque capacité déclare son propre domaine testé |
| P07 | Console/import sans interface, rendu logiciel facultatif | Satisfaire la contrainte CPU ; ne pas bloquer les moteurs sur le choix graphique | Choisir le client natif après essai sur cible |
| P08 | Fonctionnement local et hors ligne par défaut | Limiter dépendances et faciliter les tests ; aucune IA nécessaire aux effets de base | Adaptateurs réseau/IA facultatifs, sans dépendance de chargement |
| P09 | Deux premières épreuves : cellules et relations sans carte | Détecter tôt les dépendances spatiales ou d’univers cachées | Ajuster les petits exemples, conserver la diversité |
| P10 | Migrations capacité par capacité, sans suppression immédiate | Maintenir les jeux fonctionnels pendant le développement | Bascule après contrats, conversion, comparaison et reprise |

Ces choix ne sont pas présentés comme des demandes supplémentaires imposées par Quentin. Ils constituent la réponse technique proposée à son mandat.

## Hypothèses à éprouver

- **H01 — Grille initiale de 0,5 m**, comparée à 1 m ; dimensions d’objets et interfaces indépendantes, données creuses. Acceptée comme point de départ antérieur, pas optimum mesuré.
- **H02 — Quantum logique initial de 1/120 s** dans un profil de petit jeu animé ; autres résolutions autorisées selon les échanges. Aucun calcul global à 120 Hz.
- **H03 — Cadences indicatives** de rendu vers 60 Hz, physique locale à un pas adapté, décisions à événements/rythmes plus lents. Ce sont des points d’essai, pas des exigences du Chromebook.
- **H04 — Nim pour certaines boucles mesurées**, liaison native par lots si nécessaire ; pas de traduction intégrale simultanée.
- **H05 — JSON strict pour les premiers échanges**, SQLite comme adaptateur possible ; formats binaires ultérieurs selon mesure.

Une décision de modèle ou de fidélité est enregistrée. Elle ne varie pas silencieusement avec la charge CPU, la caméra ou la présence d’une fenêtre.

## À trancher au bon moment

Avant distribution : licence et droits de réemploi. Avant première version exécutable : version minimale de Python, formats numériques/identités/horloges précis et petite enveloppe de sauvegarde. Avant optimisation : mesures réelles sur le Chromebook, dépendances adaptées à ARM64 et coût d’installation. Avant bascule d’un client : matrice de compatibilité et données non convertibles.

Aucun choix de GPU, moteur graphique généraliste, moteur de physique externe ou service IA n’est nécessaire pour commencer C01.

## Corrections issues de la revue de conception

La revue de ce lot a précisé : lecture sans avance implicite ; recalcul des propositions quand une frontière est détectée plus tôt ; acquisition des réservations seulement à l’engagement ; fournisseurs minimaux pour éprouver l’autonomie ; protection de l’ordre causal lors d’arrondis ; compression ludique compatible avec énergie et puissance ; politique mécanique pour les changements de masse ; différence entre congestion simulée et charge CPU ; différence entre transaction immédiate atomique et opération métier durable.

Ces corrections sont des améliorations des contrats, pas des bugs déjà corrigés dans un moteur existant.
