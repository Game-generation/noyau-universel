# Temps, rythmes et causalité

**Statut : contrat proposé.** Ce document complète [F01](families/F01-temps.md). Le temps est une frontière commune ; il n’est pas une fréquence unique imposée à toutes les briques.

## 1. Six notions à ne pas confondre

| Notion | Usage | Autorité |
| --- | --- | --- |
| Temps réel écoulé | Limiter le coût d’une frame ou d’une tranche de travail | Application hôte, horloge monotone |
| Temps de simulation | Dater les effets du monde | Ordonnanceur choisi |
| Pas d’intégration | Calculer une évolution continue | Solveur, borné par son contrat |
| Échéance de processus | Fin de travail, arrivée, réveil, révision d’un choix | Processus qui la publie |
| Calendrier | Date culturelle, saisons, jours et années | Profil de monde et conversions |
| Temps propre ou local | Durée dans un référentiel ou un domaine particulier | Extension qui établit la conversion |

Le temps de rendu utilise des projections du monde ; il ne constitue pas un temps physique supplémentaire. Une animation peut être jouée plus lentement pour la lisibilité sans changer la date des événements. Une pause arrête l’avance simulée, pas nécessairement l’interface.

Un mois n’est pas une durée fixe par définition. « Au début du mois suivant » est une règle de calendrier ; « après 30 jours de durée simulée » est une durée. L’une ne doit pas être remplacée implicitement par l’autre.

## 2. Référence d’échange et granularité

Dans le contrat C01, un instant échangé porte `clock_id` et un compte entier de tics. La définition `Clock` associe cet identifiant à une époque et, lorsque cette conversion a un sens, à une durée rationnelle de tic en secondes. L’hôte doit associer un identifiant à une seule définition dans une composition : réutiliser le même identifiant avec une autre époque ou un autre quantum ne rend pas les instants compatibles. Le contrôle des définitions lors du raccordement de fournisseurs est une capacité à établir ; aucun registre mondial n’est requis. Une durée abstraite de tour peut rester dans son propre domaine. Les bornes des entiers, les règles de débordement et d’arrondi sont spécifiées avant un port natif.

**Premier profil proposé : 120 tics par seconde pour la coordination d’un petit jeu animé.** Il permet des multiples de 30 et 60 Hz. Il ne prouve ni qu’un moteur doit calculer à 120 Hz, ni que cette résolution convient à toute physique.

Trois situations doivent être séparées :

1. Un travail finit à 5 minutes : un événement à cette date suffit si rien ne le modifie entre-temps.
2. Un corps nécessite des sous-pas plus fins : le solveur les effectue localement et annonce les événements qu’ils détectent.
3. Un effet entre modules doit être daté plus finement que 1/120 s : la composition choisit une horloge d’échange plus fine, ou un contrat d’intervalle d’erreur explicitement accepté. Le sous-pas local seul ne rend pas les échanges plus précis.

Le profil temporel est choisi au chargement d’une simulation et conservé. Changer sa résolution à chaud est une migration avec vérification des échéances et de leur ordre. Les conversions exactes utilisent des rapports rationnels ; une conversion non exacte rapporte l’erreur et applique une politique spécifiée. Il n’existe pas de tic minimal universel imposé par l’écran.

Une conversion approchée conserve l'intervalle d'incertitude de la date. Si l'incertitude peut inverser des effets non commutatifs ou franchir une frontière pertinente, la composition affine l'horloge, demande une datation plus précise ou applique une politique d'ambiguïté explicitement admise. Un rang stable ne résout que les égalités dont le modèle autorise le départage.

## 3. Ordre des événements

Deux événements ayant la même date ne sont pas nécessairement simultanés dans leur effet. Le contrat proposé les ordonne par `(instant, phase, rang_stable)` dans une même horloge. Les phases appartiennent au profil, le rang est persistant et ne dépend pas de l’ordre d’itération d’un dictionnaire ou d’un thread.

Quand l’intention du modèle exige une véritable décision simultanée, tous les participants lisent le même état validé ; leurs propositions sont arbitrées ensemble. Le tri d’événements n’est alors pas un substitut à cette règle.

**Ordre livré dans C01.** Une nouvelle entrée à la date courante peut rester dans la phase courante avec un rang ultérieur. Une phase strictement antérieure à celle déjà atteinte est refusée. Ainsi, après l’acquittement de A en `(5, 0)`, l’hôte peut encore planifier B en `(5, 0)` : son rang le place après A. La frontière acquittée à 5 n’atteste donc pas la fermeture du tic 5. Une lecture de progression distingue l’absence momentanée d’entrée, le prochain travail connu et un résultat attendant son acquittement.

**Fermeture de production.** Une file momentanément vide ne prouve pas que tous les producteurs ont fini d’émettre pour cette date ou cette phase. Un profil qui exige une fermeture doit définir qui peut encore produire, qui annonce sa fin et quel instant devient irrévocable. Cette politique n’est pas fournie par C01. La convention « tout nouvel effet à date égale passe à la phase suivante » peut être choisie par une composition ; elle n’est pas la règle actuelle de la file et ne doit pas interdire implicitement des événements simultanés déjà planifiés.

Une chaîne d’événements instantanés a une limite déclarée et une erreur diagnostiquable. Elle ne revient pas modifier une phase passée. Le traitement unitaire de C01c laisse à l’hôte la possibilité d’intercaler une conséquence : si A en phase 0 produit C en phase 1 et que B attend en phase 2, C doit passer avant B. Une future optimisation par lots devra conserver cette possibilité ou déclarer un autre contrat de simultanéité. Les commandes en retard sont rejetées, reportées ou rejouées selon une politique choisie ; elles ne sont pas antidatées sans trace.

La documentation de [SimPy sur l’ordonnancement](https://simpy.readthedocs.io/en/latest/topical_guides/time_and_scheduling.html) montre l’importance d’un départage stable lorsque plusieurs événements partagent une date. Notre politique de phases et de transactions reste propre à ce projet ; SimPy n’est pas imposé comme moteur.

## 4. Avancer sans oublier les interruptions

Chaque composant temporalisé fournit une prochaine échéance ou un **horizon de validité** : jusqu’à quelle date ses sorties restent utilisables sous des conditions déclarées. Une avance demande une cible ; l’ordonnanceur s’arrête à la première frontière pertinente : commande, événement, changement de régime, limite de prédiction, seuil ou fin de budget de calcul.

Les conditions peuvent être invalidées : une porte se ferme, un débit baisse, un acteur apprend une nouvelle, une ressource réservée devient inutilisable. Le composant recalcule alors son échéance et annule l’ancienne par identifiant/version. Une fin de travail périmée ne doit pas se produire une deuxième fois.

Le contrat `advance_until(target)` renvoie **la date réellement atteinte**, les événements et la raison de l’arrêt. Il ne peut pas annoncer la cible après n’avoir calculé qu’une partie de l’intervalle. Une requête ne déclenche jamais une avance métier : elle retourne une vue datée, une projection garantie pour l'instant demandé, ou « synchronisation nécessaire ». La synchronisation est une opération explicite de l'hôte ou de l'ordonnanceur, indépendante de la fréquence des lectures.

Si un solveur s'arrête avant la cible commune, les autres propositions qui la dépassent sont invalidées ou recalculées depuis la même vue engagée. La composante couplée n'engage que la première frontière effectivement atteinte. Les calculs préparés plus loin ne deviennent pas visibles.

### Exemple chiffré de convention

Un réservoir contient 40 unités ; un atelier en consomme 2 par minute dans ce profil de jeu. Sa rupture prévisible est à 20 minutes. Une livraison est prévue à 12 minutes. L’avance s’arrête à 12, engage la livraison, puis recalcule l’horizon de consommation. Si la livraison est annulée à 8 minutes, son événement est invalidé et la rupture reste à 20. Si une panne coupe l’atelier à 6 minutes, le modèle conserve 28 unités, puis suspend la consommation. Cet exemple est analytique ; aucun résultat de programme n’est revendiqué.

Une dynamique chaotique ou un procédé avec des entrées inconnues ne peut pas être avancé exactement par une simple formule de ce type. L’horizon doit rester court, ou un modèle agrégé différent doit être choisi et signalé.

## 5. Trois moyens d’avancer

| Mode | Conditions | Coût et limite |
| --- | --- | --- |
| Événements discrets | État constant ou évolution calculable jusqu’à une échéance | Ne nécessite pas de visiter chaque tic vide ; le coût dépend aussi de l’état conservé et de son traitement par le fournisseur |
| Intégration continue | Variables évolutives et erreurs bornées | Sous-pas nécessaires ; stabilité et seuils contrôlés |
| Évolution agrégée | Modèle de cohorte ou de zone, pertes de détail déclarées | Peut gagner beaucoup de temps, sans garantir la même trajectoire individuelle |

Le mode agrégé n’est pas un simple bouton d’accélération de l’intégrateur. [F14](families/F14-resolution.md) décrit les quantités préservées, les détails perdus, les identités protégées et les conditions du changement de représentation.

L’affichage ne choisit pas le mode de simulation. Une politique de détail peut dépendre d’un intérêt explicite de jeu, mais sa décision est enregistrée, reproductible et testée ; bouger la caméra seule ne change pas l’histoire.

## 6. Temps ludique et travail

Une fabrication peut avoir une durée de jeu courte tandis que les déplacements gardent une vitesse plausible. Il suffit que le procédé précise son travail demandé, ses débits, ses ressources, ses étapes et son coefficient de convention. Il est inutile de prétendre que le calendrier s’écoule physiquement de la même façon pour chaque activité.

Trois paramètres distincts sont prévus :

- **Vitesse de lecture** : combien de temps simulé l’application cherche à produire par seconde réelle.
- **Durée du procédé** : quantité de travail/coût/temps fixée par le modèle du jeu.
- **Calendrier affiché** : conversion choisie pour les jours, saisons ou tours.

Le coefficient ludique précise ce qu'il modifie : quantité de travail demandée, productivité, durée minimale ou autre paramètre. Il ne contourne pas les contraintes des ports actifs. Dans un modèle exigeant 600 J avec une alimentation limitée à 10 W, la durée minimale est de 60 s ; six secondes exigeraient de changer explicitement une donnée ou le modèle.

Multiplier le premier ne doit pas multiplier une seconde fois la vitesse de fabrication. Modifier le second est une modification de règle et doit être conservé dans la sauvegarde. Un calendrier dont un jour passe en quelques minutes doit préciser quelles évolutions biologiques ou sociales utilisent ce calendrier ; sinon deux familles partageraient le mot « jour » sans partager la même durée.

## 7. Budget CPU et retard

Une boucle interactive traite un budget de travail puis rend la main. Si la machine n’avance pas assez vite, elle réduit d’abord les rafraîchissements ou affiche une vitesse simulée réellement plus faible. Elle ne supprime pas des événements ni n’augmente arbitrairement le pas physique pour masquer le retard.

La baisse de fidélité peut être une politique volontaire, documentée, sauvegardée et validée. Elle n’est pas une conséquence cachée du matériel. Les entrées utilisateur sont datées à leur acceptation dans la chronologie simulée ; leur horodatage réel ne sert qu’à l’interface et aux mesures.

L’article original de Glenn Fiedler, [Fix Your Timestep!](https://gafferongames.com/post/fix_your_timestep/), explique pourquoi un pas dépendant directement de l’affichage peut modifier la simulation et pourquoi le rattrapage doit être borné. Nous en retenons la séparation et le budget ; le présent système ajoute l’ordonnancement multi-rythme, plutôt que d’imposer une intégration uniforme.

## 8. Référentiels et temps propre

La navigation spécialisée peut gérer temps inertiel et temps propre. Leur conversion dépend alors de la trajectoire ; ce n’est pas un coefficient fixe global. L’extension publie une correspondance valable sur un intervalle, une erreur admissible et les événements qui l’invalident.

Une société embarquée peut dater ses quarts dans son temps local ; une arrivée de message suit la convention de propagation déclarée. Des dates de deux horloges ne sont comparables que lorsque la composition possède une conversion valable. Une simulation médiévale peut ignorer toute cette extension et utiliser une seule horloge.

## 9. Ce que la sauvegarde doit contenir

Outre les états des familles : horloges et époques, dates atteintes, files d’événements et annulations, phases/rangs, échéances en cours, réservations, versions de règles, état des générateurs aléatoires de simulation, coefficients de temps et politiques de conversion. Les échéances dérivables peuvent être recalculées seulement si le contrat garantit le même résultat et le vérifie.

Les essais compareront une avance directe à des avances interrompues, avec et sans rendu, avec reprise au milieu d’un travail et à la frontière de deux événements. Une différence due au modèle numérique est évaluée dans son profil de tolérance ; une consommation doublée ou une inversion causale est une erreur.
