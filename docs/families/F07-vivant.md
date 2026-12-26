# F07 — Vivant, besoins et écologie

**Statut : proposition de conception et plan de développement.** Aucun modèle biologique ni aucune performance n'est encore validé par cette spécification. Les paramètres servent d'abord la cohérence du jeu ; une application scientifique devrait fournir sa propre calibration et sa validation.

## 1. Responsabilité et sous-familles

Cette famille représente les systèmes qui entretiennent un état vivant, leurs besoins, leurs capacités et leurs interactions avec un milieu. Elle doit convenir à une plante, un animal, une population abstraite ou un personnage. Aucun profil humain, organe particulier ou environnement terrestre n'est obligatoire.

- **Réserves et besoins** : réserve disponible, consommation, déficit, récupération, seuils et tolérances.
- **Compartiments et fonctions** : compartiment biologique, échange interne, fonction rendue, capacité limitée, inhibition ou compensation.
- **Expositions et réponses** : exposition reçue, accumulation, réponse, dommage et récupération paramétrés.
- **Cycle de vie** : apparition, croissance, maturation, reproduction, vieillissement, mort et devenir des restes.
- **Population** : effectifs, cohortes, transitions, natalité, mortalité et migrations comptabilisées.
- **Écologie locale** : habitat abstrait, accès à une ressource, compétition, interaction trophique et renouvellement.

F07 n'attribue pas une profession ou un statut juridique : F11 en est responsable. Elle ne choisit pas les actions d'un personnage : elle fournit à F09 des besoins et capacités. Une machine qui consomme de l'énergie relève normalement de F06 ; partager le mécanisme mathématique de réserve n'oblige pas à la déclarer vivante.

## 2. Granularité minimale

La primitive utile est **une variable d'état d'un système vivant, avec une règle d'évolution et une unité déclarées**. Un modèle minimal peut se réduire à une réserve et un seuil. Un autre peut ajouter plusieurs compartiments. La granularité est donc fonctionnelle ; le projet ne fixe ni cellule biologique minimale ni catalogue universel d'organes.

Une population peut être représentée par un effectif ou une distribution sans créer tous ses membres. Une colonie observée individuellement peut employer des identifiants persistants. Le passage entre ces représentations doit déclarer quelles propriétés sont conservées et lesquelles sont reconstruites ; il relève du contrat de F14.

| Élément | Nécessaire | Extension optionnelle |
| --- | --- | --- |
| Système vivant | Identifiant stable, profil de modèle et version, état de cycle de vie | Espèce fictive, généalogie, morphologie |
| Variable | Nom, unité ou échelle explicitement abstraite, valeur, domaine admissible | Distribution, incertitude, historique |
| Évolution | Entrées, règle, intervalle de validité, horodatage du dernier calcul | Dépendance à d'autres compartiments, saturation |
| Besoin | Condition de satisfaction et conséquence déclarée du déficit | Priorité perçue, préférences alimentaires |
| Population | Unité de comptage, effectif, critères de regroupement | Cohortes, spatialisation, individus suivis |

Les champs optionnels ne deviennent obligatoires que si un profil active un mécanisme qui les utilise. Un modèle sans reproduction ne doit pas demander de sexe, de partenaire ou de généalogie.

## 3. État de référence et invariants

F07 possède les réserves internes et états fonctionnels qu'elle simule. Un stock de nourriture entreposé demeure sous l'autorité du registre de ressources choisi par l'application ; son absorption devient un transfert confirmé. Il ne faut pas débiter une quantité chez F03 puis la débiter à nouveau chez F12. Si F03 représente la masse du corps, le couplage précise la conversion et les sorties : réserves nutritives, masse corporelle et énergie utile ne sont pas trois comptages interchangeables.

Les invariants attendus sont les suivants : réserves dans leur domaine ; consommations associées à des sources ; transitions de cycle de vie autorisées ; effectifs conservés hors événements explicites ; aucun individu présent simultanément dans deux cohortes exclusives. La mort termine certaines fonctions, mais ne supprime pas silencieusement l'identité, les créances, les relations ou la matière.

Une exposition n'est pas un diagnostic. Une baisse de capacité n'est pas automatiquement connue du personnage ou des autres : F08 définit cette connaissance. Les courbes de fatigue, blessure ou mortalité doivent porter une provenance et un statut de modèle de jeu lorsqu'elles n'ont pas été calibrées.

## 4. Contrat conceptuel et temps

Les opérations proposées sont `initialiser(profil, état)`, `recevoir_exposition(exposition)`, `prévoir_besoins(horizon)`, `avancer(jusqu'à)`, `demander_apport(ressource, quantité)` et `appliquer_reçu_transfert(reçu)`. Les noms sont descriptifs, pas une API publiée. Les sorties comprennent un nouvel état, des capacités disponibles, des demandes de ressources et des événements de transition. Un refus de ressource modifie le bilan prévu ; il n'est pas remplacé par une création implicite.

Les durées utilisent le contrat de temps F01. Un hôte peut fournir lui-même ce port : il n'est pas obligé d'installer un ordonnanceur global. Les besoins lents se calculent aux événements ou par évolution analytique lorsque la règle le permet. Une exposition brutale ou le franchissement prévisible d'un seuil impose un arrêt avant de poursuivre. Une courbe non linéaire exige un pas et une erreur admissible déclarés ; la durée d'une image n'intervient pas.

Le profil indique séparément la durée simulée, la compression choisie pour le jeu et la cadence de présentation. Accélérer la croissance d'une plante est une règle de scénario identifiable. Cela ne doit pas accélérer par accident le déplacement des personnages ou les échanges physiques associés.

## 5. Couplages et conditions

F00 fournit identités, quantités, erreurs et événements. Les autres liens passent par des ports ; F07 peut fonctionner avec une table d'apports externes et des horodatages fournis par un test.

| Famille | Échange utile | Condition d'activation et règle en cas d'absence |
| --- | --- | --- |
| F03 / F12 | Apports et restes, réservation de ressources | Choisir un registre de stock faisant autorité ; à défaut utiliser un réservoir local explicitement déclaré |
| F04 / F05 | Charge, température, composition du milieu, exposition | Unités, durée et domaine de réponse compatibles ; sans port, environnement fixé par le scénario |
| F06 | Temps de repos, soin, alimentation, culture | L'effet arrive après confirmation du processus ; une intention de soin n'est pas un soin réalisé |
| F08 | Symptômes observables et informations acquises | Projection autorisée des états ; pas d'accès automatique aux réserves cachées |
| F09 | Besoins et capacités influençant l'action | L'agent interprète les signaux ; F07 ne décide pas à sa place |
| F11 / F14 | Effectifs et transitions de cohortes | Identité, unité de compte et propriétaire de la population explicités ; aucun double comptage individu/cohorte |

Un modèle demandant une température réelle doit refuser un port qui fournit seulement une catégorie « agréable ». L'application peut installer une conversion déclarée, mais la bibliothèque ne doit pas en inventer une.

## 6. Exécution sur CPU et limites

Les calculs portent sur les systèmes actifs et les changements pertinents. Une forêt peut être agrégée par cohortes ; un animal suivi peut être détaillé. Les interactions écologiques sont limitées par voisinage ou graphe explicite. Une comparaison systématique de tous les organismes entre eux ne constitue pas le mode par défaut.

Les profils donnent un maximum de compartiments, de liens et d'événements par intervalle, une politique d'éviction des historiques et une réponse au dépassement de budget. Une baisse de détail doit être annoncée et sauvegardée. Elle ne doit pas discrètement rendre un organisme immortel ou créer des ressources. Aucun objectif chiffré de population sur Chromebook n'est acquis avant mesure sur le matériel cible.

## 7. Plan de développement

| Lot | Livrable | Dépendances d'entrée | Critères de passage |
| --- | --- | --- | --- |
| **F07.1** | Réserve, besoin, apport confirmé, seuil et récupération | Contrats F00 et temps F01 | Bilan vérifiable ; refus d'apport ; résultats indépendants du nombre de lectures de l'état |
| **F07.2** | Compartiments, fonctions et expositions paramétrables | F07.1 | Inactivité d'un compartiment sans corruption des autres ; vérification des unités ; seuil détecté au bon instant admissible |
| **F07.3** | Cycle de vie et processus de croissance/reproduction | F07.2 ; port F06 si processus externe | Coût et durée déclarés ; événement unique de naissance/mort ; reprise de sauvegarde sans répéter la transition |
| **F07.4** | Cohortes et interactions écologiques parcimonieuses | F07.1 ; contrat F14 | Conservation des effectifs et ressources ; limites de précision documentées ; budget mesuré |
| **F07.5** | Profils d'exemple et adaptations | F07.2–4 selon exemple | Un exemple individuel, un végétal, un modèle agrégé ; mêmes contrats dans des univers différents |

Les tests doivent inclure un apport insuffisant, une exposition interrompue, une forte accélération temporelle, un intervalle sans événements et une reprise juste avant un seuil. Les comparaisons entre pas fins et calculs agrégés portent sur des erreurs annoncées, pas sur une égalité supposée.

## 8. Trois usages possibles

Un équipage spatial combine réserve d'oxygène interne abstraite, environnement fourni par F05 et réduction de certaines capacités. Un village médiéval combine fatigue, nourriture et croissance des cultures avec des profils différents. Une simulation écologique sans personnages représente seulement des cohortes, des ressources et des transitions.

Ces exemples partagent des contrats et des mécanismes configurables. Ils ne supposent ni les mêmes durées, ni la même précision, ni les mêmes fonctions biologiques. Le premier succès recherché est de pouvoir retirer F08, F09 ou F11 sans empêcher ces modèles de s'exécuter.
