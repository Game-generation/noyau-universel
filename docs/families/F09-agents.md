# F09 — Agents, décisions et coordination

**Statut : proposition de conception et plan de développement.** Un agent désigne ici une unité qui choisit ou propose des actions. Il peut représenter un individu, un automate, une organisation ou un opérateur extérieur. Aucun modèle génératif n'est requis.

## 1. Responsabilité et sous-familles

F09 transforme une vue limitée de la situation en intentions et propositions d'action. Les domaines destinataires restent responsables de leur validation et de leur réalisation. Cette frontière permet d'utiliser la même politique dans un prototype abstrait puis dans une simulation plus détaillée.

- **Objectifs et préférences** : objectif actif, priorité, urgence, contraintes et critères de satisfaction.
- **Capacités d'action** : actions proposées par les domaines, préconditions consultables, coût estimé et résultats possibles.
- **Politiques de décision** : automate, règles, choix pondéré, fonction d'utilité, arbre de comportement ou planification bornée.
- **Intentions et plans** : engagement, séquence, interruption, réévaluation et abandon.
- **Allocation et coordination** : attribution de tâches, réservation, délégation, concurrence et résolution des conflits.
- **Apprentissage** : adaptation de paramètres ou acquisition d'une compétence selon une règle déclarée.
- **Contrôle extérieur** : commande du joueur, décision scriptée, conseiller externe et reprise par une politique locale.

F09 ne simule ni les forces d'un déplacement, ni la fabrication d'un objet, ni les relations entre personnes. Elle demande ces opérations à F04 pour l’exécution du déplacement, F02 pour les requêtes spatiales, F06 pour les processus ou F10 pour les relations. Une capacité annoncée est une possibilité à vérifier au moment de l'action ; elle n'est pas une garantie que l'environnement restera identique.

**Locomotion après C03b.** C04c.1–2 calculent le segment ou le parcours daté d’un individu ou de tout autre mobile ; [C04c.3](../C04C3_EXECUTION_ET_INTERRUPTION.md) en exécute la progression et les interruptions. Aucun agent F09 n’est requis : joueur, script et automate utilisent le même port. F09 pourra choisir une destination ou changer d’intention ; le propriétaire d’exécution reste responsable de la position réalisée. Une intention « arriver » n’est pas un avis d’arrivée. Voir le [plan et ses étapes](../PLAN_AVANCEMENT.md).

## 2. Granularité minimale

La primitive est **une intention choisie à un instant donné, à partir d'une vue et d'une politique identifiées**. Un agent minimal possède un identifiant, une politique, un état interne et un ensemble d'actions disponibles. Il n'a pas nécessairement de corps, de personnalité complexe, de besoins biologiques ou de coordonnées.

| Élément | Nécessaire | Extension optionnelle |
| --- | --- | --- |
| Agent | Identifiant stable, politique et version, état de contrôle | Corps, rôle social, propriétaire, personnalité |
| Vue | Instant, révision, données autorisées, durée de validité | Incertitudes, croyances et historique F08 |
| Objectif | Condition de satisfaction et état | Priorité, date limite, préférence et compromis |
| Proposition | Type d'action, paramètres, domaine destinataire, préconditions connues | Estimation de coût, alternatives, justification courte |
| Engagement | Identifiant de demande, état, reçu du destinataire | Réservation, dépendances de plan, compensation |

Le niveau le plus fin d'une décision n'est donc pas le mouvement d'un muscle. Une action peut être « atteindre ce point », « demander un entretien » ou « fournir dix unités avant demain ». Le profil d'exécution choisit comment la décomposer. Il doit rester possible de remplacer cette décomposition sans changer le sens de l'objectif.

## 3. Autorité et cycle d'action

Le cycle commun est : observer une vue, choisir une intention, soumettre une commande, recevoir une acceptation ou un refus, suivre l'exécution, puis réévaluer. Une proposition refusée ne produit aucun effet de domaine. Une commande acceptée peut devenir une tâche longue ; son acceptation ne vaut pas achèvement.

L'agent possède ses objectifs et son état de décision. Le propriétaire de la ressource possède la réservation. F06 possède l'avancement d'un processus qui lui a été confié. F12 possède une opération financière qu'il a acceptée. F09 ne maintient que leurs références et états connus ; il ne recalcule pas leur vérité en parallèle.

Les opérations conceptuelles sont `décrire_actions`, `fournir_vue`, `décider(budget)`, `soumettre_proposition`, `recevoir_résultat`, `interrompre_intention` et `changer_contrôleur`. Le résultat contient l'action proposée, les préconditions utilisées, un motif lisible de refus éventuel et le prochain besoin de réveil. Une explication courte peut aider au débogage ; elle n'a pas à contenir une trace de raisonnement interne.

Le passage du joueur à un automate doit préserver les demandes déjà acceptées. Sinon, deux contrôleurs pourraient continuer la même tâche. Une version ou un jeton de contrôle permet de rejeter les commandes d'un ancien contrôleur.

## 4. Temps, interruptions et limites de calcul

Le contrat F01 porte les délais, l'ordre des événements et les réveils. La fréquence de décision est propre au profil. Un personnage peut conserver une intention pendant un trajet et ne se réveiller qu'à l'arrivée, face à un obstacle ou à une alerte. Il n'a pas besoin de replanifier à chaque image ni à chaque pas physique.

Une décision coûteuse doit avoir un budget : nombre de candidats, profondeur de recherche, évaluations ou temps de calcul observé. Pour un profil reproductible, le choix dépend d'une borne de travail déterministe ; une limite de temps machine peut servir de garde opérationnelle, avec un résultat de dépassement explicite. L'ordre des agents ne doit pas introduire un avantage permanent non souhaité ; la politique d'arbitrage est enregistrée.

En cas d'indisponibilité d'un conseiller externe, l'hôte choisit à l'avance une politique de secours : attendre, garder l'intention valide ou utiliser une règle locale. Cette politique est une partie du comportement, pas une décision improvisée par le système d'intégration.

## 5. Couplages conditionnels et autonomie

F00 et le contrat temporel activé fournissent le socle. Le mode autonome est un automate recevant des événements et produisant des commandes vers un faux domaine de test. Il doit fonctionner sans rendu, carte, société, modèle biologique ou réseau distant.

| Famille | Informations ou effets échangés | Condition d'activation |
| --- | --- | --- |
| F02 / F04 | Destinations, accessibilité, coût ou exécution d'un mouvement | Le profil déclare si le déplacement est abstrait, topologique ou physique |
| F06 | Tâches, capacités de travail et progression | Réservation et résultat confirmés ; interruption avec politique explicite sur le travail déjà effectué |
| F07 | Besoins et capacités actuelles | Signaux accessibles selon le profil ; absence de F07 autorise des agents sans besoins biologiques |
| F08 | Vue des connaissances et événements reçus | Vision limitée ; accès omniscient seulement si explicitement sélectionné |
| F10 | Possibilités d'interaction et contexte relationnel | Une relation influence une préférence via une règle déclarée, jamais par un effet caché dans F09 |
| F11 | Rôles, mandats et autorisations | La décision peut proposer une action interdite ; le domaine décide du refus ou de l'infraction modélisée |
| F12 | Prix connus, budget et demandes d'échange | Distinction entre estimation, offre acceptée et paiement réalisé |

Une action impossible physiquement doit être rejetée par le domaine concerné même si l'agent la juge utile. À l'inverse, un droit institutionnel n'implique pas que l'agent possède les moyens matériels d'agir.

## 6. Apprentissage et externalisation

L'apprentissage minimal peut être une mise à jour paramétrée d'expérience ou d'estimation. F08 possède les connaissances acquises ; F06 peut posséder une compétence opérationnelle attachée à un exécutant, selon le profil. Le manifeste désigne une seule autorité pour chaque compétence, afin d'éviter deux valeurs contradictoires.

Une extension de langage ou d'apprentissage automatique peut fournir des propositions par le même port que l'automate. Elle ne reçoit pas une autorité générale sur le monde. Ses entrées, sorties exploitables, limites et comportement en cas d'erreur sont enregistrés selon les besoins de reprise. Une réponse textuelle réussie n'est pas une action réussie.

Les premières politiques seront petites, déterministes et inspectables. Leur remplacement par un planificateur plus riche doit pouvoir se faire agent par agent, avec conversion déclarée de l'état interne, sans modifier les contrats des domaines.

## 7. Plan de développement

| Lot | Livrable | Dépendances d'entrée | Critères de passage |
| --- | --- | --- | --- |
| **F09.1** | Agent minimal, automate, vue et proposition | F00, port temporel F01 pour les réveils | Fonctionnement sans monde spatial ; commande refusée sans effet ; réveils reproductibles |
| **F09.2** | Intentions persistantes et exécution asynchrone | F09.1, port de processus F06 facultatif | Acceptation distincte d'achèvement ; reprise d'une tâche ; interruption et résultat tardif correctement traités |
| **F09.2a — Raccord à C04c (prévu)** | Demande de destination, suivi d’arrivée ou d’arrêt, changement d’intention | F09.1–2 ; port C04c ; F02 seulement pour le choix de parcours activé | Mobile exécutable sans agent ; refus et arrivée distincts ; notification tardive d’un ancien trajet sans effet sur la nouvelle intention |
| **F09.3** | Allocation de tâches et réservations | F09.2, registre de ressources choisi | Deux agents ne consomment pas la même réservation ; abandon libère selon la politique ; absence de famine démontrée pour l'arbitre choisi |
| **F09.4** | Choix par utilité et planification bornée | F09.1–3 selon politique | Budget respecté ; égalités arbitrées explicitement ; dégradation vers une décision valide |
| **F09.5** | Remplacement de contrôleur et adaptateurs externes | F09.2, contrat de migration F15 | Ancien contrôleur invalidé ; panne d'extension supportée ; comportement local exécutable hors ligne |

La validation comprend une vue périmée, une ressource disparue, un chemin devenu impraticable, une annulation après acceptation, deux résultats identiques reçus et une politique qui atteint sa limite de recherche. Les objectifs de latence et de nombre d'agents seront fixés après mesure sur CPU.

## 8. Usages comparés

Un technicien spatial choisit entre inspection et réparation. Un artisan médiéval arbitre commandes, disponibilité de son atelier et repos. Une organisation sans individus simulés décide d'accepter un contrat et délègue sa réalisation à un processus abstrait.

Les trois utilisent intentions, préconditions, ressources et reçus. Ils peuvent changer de représentation ou d'algorithme de décision sans imposer cette évolution aux autres agents du monde. Cette indépendance rend possible une migration progressive vers le noyau commun.

Un demandeur peut déjà utiliser [C04c.1](../C04C1_DEPLACEMENTS_DATES.md) pour décrire un déplacement à durée imposée ou vitesse plafonnée, puis [C04c.2](../C04C2_PARCOURS_ET_ATTENTES.md) pour enchaîner des destinations et des attentes. [C04c.3](../C04C3_EXECUTION_ET_INTERRUPTION.md) permet de démarrer ou remplacer la consigne depuis la position effectivement atteinte. Le calcul ne choisit aucune destination et ne construit aucun agent. Une politique de décision peut donc proposer les entrées plus tard, sans devenir un prérequis à la règle de déplacement. Son raccord devra distinguer une intention nouvelle d’une ancienne notification ; les propositions locales C04c.3 ne sont pas un mécanisme de déduplication réseau.
