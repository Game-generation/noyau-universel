# F01 — Temps, événements et exécution

**Statut : conception proposée.** Le contrat temporel est commun ; l’ordonnanceur de cette bibliothèque est une implémentation facultative de ce contrat. Une application peut conserver le sien si elle respecte les garanties. Voir [temps et causalité](../TEMPS_ET_CAUSALITE.md).

**Tranche C01a disponible :** horloge logique, dates/durées, conversion exacte facultative en secondes, file ordonnée, annulation et reprise de cette file. Voir [l’API exacte](../C01A_FONDATIONS.md). La file prépare et confirme des livraisons ; elle ne traite pas les effets métier. Horizons de solveurs, effets composés, correspondances entre horloges, calendrier et parallélisme restent à développer.

**Composition C01c disponible :** un adaptateur facultatif relie cette file à un propriétaire de commandes, avec un résultat en cours et acquittement explicite. L’acquittement n’avance que jusqu’à la date de l’échéance ; le saut d’un intervalle vide est séparé. La reprise conserve les quotas de la file et vérifie aussi la correspondance avec les effets acceptés ou refusés. Voir [le contrat](../C01C_LIVRAISON_ET_REPRISE.md). Il ne s’agit pas d’un coordinateur de solveurs ou de plusieurs domaines métier.

**C01d–e consolident ce protocole :** bornes de révision des reprises, inspection de progression et réutilisation des données validées. Les budgets du document et de la réserve restent contrôlés avant publication. Voir [C01d](../C01D_CORRECTIONS_ET_INSPECTION.md) et [C01e](../C01E_EXECUTION_ET_BUDGETS.md).

## Sous-familles

- **Horloges** : domaine, époque, tic rationnel, instant, durée et comparaison.
- **Conversions** : calendrier, tour de jeu, horloge locale, temps propre via extension, intervalle de validité et erreur.
- **Ordonnancement** : échéance, priorité/phase déclarée, rang stable, annulation, répétition et réveil.
- **Transitions** : événement discret, intégration bornée, arrêt à un seuil, coordination de propositions simultanées.
- **Avance et suspension** : pas, avance jusqu’à une date, pause, vitesse souhaitée, budget CPU, raison d’arrêt.
- **Causalité** : identifiant de cause, date effective et d’observation, message tardif, cycles instantanés.
- **Reprise temporelle** : dates atteintes, files, rangs, annulations, horizons et processus en attente.

La plus petite primitive utile est un **instant dans un domaine temporel** et une transition ordonnée. Il n’existe pas de fréquence universelle de traitement des familles.

## Données requises et optionnelles

| Élément | Requis | Optionnel |
| --- | --- | --- |
| Horloge | ID, époque, unité/résolution, bornes | Calendrier et conversion en secondes |
| Événement | ID, date, cible, charge utile typée, rang | Cause externe, visibilité, groupe transactionnel |
| Système temporalisé | Date atteinte, prochaine frontière ou horizon valide | Solveur interne, détecteur de seuil, conversion locale |
| Avance | Cible, capacités nécessaires, limite de travail | Stratégie de rattrapage déclarée |
| Arrêt | Date réellement atteinte, raison, état de validité | Diagnostic numérique détaillé |

Un calendrier relève du profil, pas d’un nombre fixe de secondes par mois. Le quantum initial de 1/120 s est un essai pour la coordination d’un petit jeu animé. Il ne limite pas l’intégration interne. Si une conséquence échangée doit être datée plus finement, le profil doit adopter une représentation compatible avant de l’activer.

## Autorité et interfaces

L’ordonnanceur propriétaire publie les dates validées et l’ordre des événements. Les moteurs proposent des échéances ; ils ne changent pas directement l’heure mondiale. Un solveur publie la date réellement atteinte avec ses événements et erreurs. Le calendrier convertit, sans accélérer secrètement la physique.

Interfaces proposées : `schedule(event)`, `cancel(event_id, revision)`, `next_boundary()`, `advance_until(target, work_budget)`, `convert_time(...)`, `export_temporal_state()`. Une fonction pure peut recevoir simplement `(state, duration)` et renvoyer `(proposal, next_boundary)` ; elle n’a pas à importer tout l’ordonnanceur.

Invariants : pas d’effet dans le passé validé ; pas d’événement perdu ou doublement appliqué à la reprise ; ordre stable des événements de même date ; borne sur les cycles instantanés ; aucune annonce d’une date non calculée ; refus de comparer deux horloges sans correspondance valide. L’état visible appartient à une frontière engagée.

## Interactions et conditions

| Partenaire | Couplage | Condition |
| --- | --- | --- |
| F04 | Intégration et événements de contact | Sous-pas/erreur définis ; arrêt anticipé si un effet externe survient |
| F05/F06 | Débits, ressources et achèvements | Horizons invalidés lors d’un changement d’entrée |
| F07/F11 | Croissance, cohortes et échéances sociales | Durées et calendrier choisis, sans obligation de 120 calculs/s |
| F08/F10 | Réception d’une information et évolution de lien | Date de l’acte distincte de celle de son observation |
| F14 | Agrégation temporelle | Modèle d’avance et pertes explicitement acceptés |
| F15 | Sauvegarde/reprise | État de la file et phases inclus |
| F16 | Temps réel et affichage | Requêtes de lecture sans écriture métier |

Une simulation abstraite peut avancer seulement d’événement en événement. Un intégrateur peut fonctionner seul avec son horloge. La bibliothèque fournit une composition de référence, sans présumer que toutes les applications l’utiliseront.

## Coût CPU et modes de fonctionnement

Une file d’événements évite le parcours des tics vides. Les événements récurrents sont planifiés à la demande ; un compteur de consommation calculable ne crée pas un événement pour chaque micro-unité. Les invalidations doivent éviter l’accumulation indéfinie d’événements annulés.

L’avance rapide est limitée par les événements réellement nécessaires et par l’horizon prédit. Un modèle à sous-pas coûteux ne devient pas gratuit parce qu’on supprime l’affichage. La politique de budget rend la main, rapporte le retard et préserve l’ordre causal. Une simulation qui progresse moins vite que le temps réel reste valide si elle le signale ; une simulation qui saute des effets ne l’est pas.

Le premier exécuteur peut être séquentiel. Les tâches indépendantes pourront être calculées en parallèle sur une même vue, avec fusion stable et absence d’effets partagés avant engagement. Aucun gain de parallélisme n’est présumé sans mesure.

## Plan

| Lot | Livrable | Dépendances | Critères |
| --- | --- | --- | --- |
| F01.1 | Instant/durée/horloge et ordre total local | F00.1 | Conversions exactes ou erreur déclarée ; mêmes dates, même ordre |
| F01.2 | File, annulation, avance bornée et reprise | F01.1, contrat F15 minimal | Un événement annulé ne revient pas après reprise ; date atteinte exacte |
| F01.3 | Horizons, seuils et processus interrompables | F01.2, interfaces F04/F06 | Travail interrompu avant fin ; livraison avant rupture ; sous-pas non dépendant du rendu |
| F01.4 | Horloges multiples et calendrier | F01.3 | Pas de comparaison sans conversion ; événements locaux transférés dans la bonne chronologie |
| F01.5 | Calculs indépendants par lots et budget interactif | F01.2–4, F17 | Ordre discret conservé entre exécution séquentielle/parallèle ; retard déclaré sans perte d’effet |

## Cas d’épreuve

Un voyage spatial utilise éventuellement des temps propre et inertiel ; un atelier utilise des étapes de travail ; une institution révise un mandat à une date ; une relation change après réception d’une nouvelle. Les mêmes contrats d’échéance et de causalité s’appliquent, sans imposer la même résolution.

Comparer : une avance en une seule demande, plusieurs demandes, une reprise au milieu, des rendus de fréquences différentes, puis une interruption significative. L’égalité exacte n’est requise que pour les parties qui l’annoncent ; les tolérances numériques et différences de modèle sont séparées.

## Limites

Le service n’établit pas à lui seul qu’un horizon est physiquement ou socialement valide. C’est une obligation du composant producteur et de ses tests. L’accélération de lecture du temps ne remplace ni un modèle agrégé ni une décision de convention ludique.

Les conversions approchées conservent leur incertitude. Si elle peut changer l'ordre d'effets non commutatifs, appliquer la règle d'affinement ou d'ambiguïté du [contrat temporel](../TEMPS_ET_CAUSALITE.md) ; le rang stable ne remplace pas une datation suffisamment précise.
