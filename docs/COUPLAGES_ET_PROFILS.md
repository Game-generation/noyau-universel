# Couplages conditionnels et profils d’utilisation

**Statut : conception proposée.** Une famille est indépendante par sa responsabilité. Son raccordement à d’autres est un choix de composition, vérifié avant l’exécution. Voir [architecture](ARCHITECTURE_ET_CONTRATS.md).

## 1. Ce qu’un raccordement doit déclarer

Une connexion indique le service producteur et sa version, le consommateur, les données échangées, unités et repères, horloges et dates de validité, fréquence/échéance, visibilité, transformation, autorité d’écriture, erreurs et politique d’absence. Elle indique aussi son profil de fidélité et les effets qu’elle peut déclencher.

Lire une donnée ne donne pas le droit de la modifier. Une notification ne garantit pas que son destinataire ait déjà terminé ses calculs. Une règle de conversion de température en fatigue, ou de pénurie en défiance, est une composante versionnée du profil : elle n’est ni obligatoire ni une loi universelle.

Les modes **désactivé**, **inerte**, **simple**, **détaillé** et **indisponible** restent distincts. Un composant simple doit respecter le même sens contractuel sur les capacités qu’il annonce ; s’il change les délais ou les garanties, la négociation du profil doit le reconnaître.

## 2. Matrice des principales interactions

La table décrit des connexions possibles. Elle n’est pas un graphe d’imports obligatoires. Les fiches ajoutent les interactions propres à chaque famille.

| Connexion | Ce qui circule | Condition d’activation | Invariant à vérifier |
| --- | --- | --- | --- |
| F02 ↔ F03 | Emprises, surfaces, assemblages | Occupation spatiale souhaitée | Interface unique, matière non dupliquée |
| F02 ↔ F04 | Formes, repères, pose validée | Dynamique spatiale active | Une pose propriétaire ; index mis à jour à la bonne révision |
| F03 ↔ F04 | Masse, inertie, forces/contraintes | Modèle mécanique demandant ces données | Modification de masse propagée explicitement |
| F02 ↔ F05 | Voisinage, portes, connexions | Réseau lié à une géométrie | Invalidation des seules connexions touchées |
| F03 ↔ F05 | Quantités réservées/transférées | Réseau transportant une matière stockée | Bilan incluant réserves, transit, sources et rejets |
| F04 ↔ F05 | Pression, gravité, énergie mécanique | Loi spécialisée compatible | Pas d’addition d’unités ni de double force |
| F03/F05 ↔ F06 | Ressources, débits et produits | Travail consommant des ressources | Réservation, consommation et produit cohérents |
| F06 ↔ F09 | Intention, acceptation, progression, résultat | Décideur automatique ou humain | Intention distincte de l’effet réalisé |
| F07 ↔ F03/F05 | Apport et exposition | Modèle vivant consommateur | Apport confirmé une fois ; bilan externe/interne cohérent |
| F07 ↔ F09 | Besoins et capacités | Décisions sensibles à l’état vivant | Besoin ne devient pas action réussie |
| F07 ↔ F11 | Naissance, décès, migration de cohorte | Démographie biologique active | Un seul registre d’effectifs |
| F08 ↔ autres domaines | Faits observables et réception | Règles de visibilité et canaux présents | Pas de connaissance omnisciente par défaut |
| F08 ↔ F10 | Acte connu et attribution | Profil social sensible à ce type d’acte | Date de connaissance distincte de la date de l’acte |
| F10 ↔ F09 | Relation consultée, interaction proposée | Politique d’agent choisie | Relation ne donne pas automatiquement un droit |
| F10 ↔ F11 | Liens, appartenance et événements collectifs | Institutions sensibles aux relations | Mandat formel distinct de confiance personnelle |
| F11 ↔ F12 | Droits, obligations et décisions | Économie soumise à une institution | Obligation créée distincte d’un paiement effectué |
| F03/F06 ↔ F12 | Disponibilité, propriété, livraison, travail | Échanges matériels ou services | Le titre de propriété ne déplace pas physiquement le lot |
| F08/F06/F11 ↔ F13 | Savoirs, procédés et contraintes | Génération informée par l’état du monde | Proposition distincte de réalisation |
| F13 ↔ F02/F03/F10/F11 | Candidats et commandes de création | Validateurs des cibles disponibles | Réalisation atomique ou chantier déclaré |
| F14 ↔ domaine choisi | Représentation, bilans et identités | Deux modèles compatibles documentés | Ni double population ni détail historique inventé |
| F15 ↔ module avec état | Export, versions et reprise | Simulation sauvegardable | État visible et engagements invisibles cohérents |
| F16 ↔ services publics | Vues et commandes | Interface facultative | Affichage sans mutation ni tirage métier |
| F17 ↔ toutes capacités | Traces, mesures, assertions | Inspection ou validation choisie | Observer ne modifie pas les conséquences |

**À l’intérieur d’une famille**, les sous-services suivent les mêmes règles : la topologie F05 peut être réutilisée par plusieurs lois de flux, mais leurs quantités ne partagent pas nécessairement un solveur ; F10 peut consulter une projection de ses liens sans déclencher leur vieillissement ; F06 distingue un plan d’étapes et l’exécuteur de l’étape active.

## 3. Exemples de profils réellement autonomes

| Profil | Capacités actives | Fournisseurs simples possibles | Familles absentes sans blocage |
| --- | --- | --- | --- |
| **Relations abstraites** | Identités, dates, liens et événements ; observations facultatives | Liste d’actes et de témoins fournie par l’hôte | Toute géométrie, matière, physique, économie et UI |
| **Société agrégée** | Groupes, cohortes, normes, relations et échanges abstraits | Besoins/richesses en variables de modèle ; événements de calendrier | Corps individuels, contact, carte et rendu 3D |
| **Atelier médiéval** | Pièce, objets, stocks, recettes et travail | Sol fixe ; énergie de travail simple ; décideur humain | Orbites, temps propre, moteur relationnel détaillé |
| **Laboratoire du Germe** | Assemblages, passages, réseaux, tâches et commandes | Atmosphère par compartiment, travailleurs abstraits | Relativité, politique mondiale, rendu accéléré |
| **Pièce du Vaisseau** | Repère, champ effectif, objets, appuis, mouvement | Vol fourni par un adaptateur de l’existant | Économie, société et génération complète du monde |
| **Économie de troc** | Droits, lots/ressources abstraites, offres et engagements | Registre de ressources sans masse ni volume | Monnaie, carte, agents autonomes et mécanique |

Un fournisseur « simple » n’est pas un simulacre de module détaillé. Il annonce les propriétés qu’il sait garantir. Ainsi une production journalière peut garantir un bilan de stock sans donner une trajectoire d’ouvrier ; le consommateur ne doit pas lui demander cette trajectoire.

La sauvegarde, l’ordonnanceur et l’observation sont des services fournis par la bibliothèque ou par l’hôte selon le profil. Une fonction pure de relation ou de géométrie n’a pas à importer SQLite pour être appelée.

## 4. Quatre parcours de convergence

### A. De la porte au droit de passage

Une porte est d’abord une interface spatiale ouverte/fermée. F03 peut lui ajouter un matériau et une usure. F04 peut lui ajouter une contrainte mécanique. Un profil de droits demande à F11 si un acteur peut l’ouvrir. F09 choisit un trajet, mais son exécution revalide l’ouverture et le droit à la date d’usage.

Si F11 est absent, le profil doit avoir choisi une règle locale de passage. S’il était requis et tombe en erreur, l’accès ne devient pas libre par défaut. Une relation amicale F10 peut influencer une décision d’autorisation via une règle, mais ne constitue pas elle-même un droit.

### B. Du travail au produit puis à la confiance

F09 propose une réparation. F06 réserve les moyens, applique les étapes et confirme le résultat. F03 met à jour l’objet ; F08 transmet les observations. F10 peut modifier une relation si une promesse ou une attente était représentée. Un succès non observé n’a pas à être connu par tous. Un devis accepté n’est pas une réparation réussie.

Cette chaîne peut être tronquée : une simulation industrielle conserve F03/F06 ; une simulation relationnelle reçoit un événement de réparation de son hôte ; une société abstraite utilise un procédé agrégé. Les frontières restent les mêmes.

### C. De la cohorte à un individu persistant

F11 tient l’effectif d’une cohorte. F07 peut proposer des transitions biologiques. F14 retire une unité de la cohorte et matérialise un individu sous contraintes lorsqu’un profil le demande ; il conserve les comptes et les liens déjà déterminés. Une identité déjà rencontrée ne peut pas être remplacée par une nouvelle personne lors d’un zoom ultérieur.

Une moyenne de compétences ou d’opinions ne permet pas de retrouver les individus historiques. Le détail ajouté porte son statut d’échantillon conventionnel. Les dépendances de groupe et la structure des liens utiles au modèle doivent être conservées ou déclarées perdues.

### D. De la gravité spécialisée au service générique

Un champ uniforme de sol, un habitat sous accélération et un repère en chute libre répondent à un même besoin d’accélération locale correctement interprétée. Le service indique les repères, la date et la vitesse nécessaires. Le solveur de vol peut rester spécifique au Vaisseau et fournir ces données par port.

La composition sépare gravitation externe, accélération du repère, rotation et contact. L’appui du sol n’est pas supprimé par une règle de chute libre empruntée à une autre scène. Les effets de rotation dépendant de la vitesse exigent réellement cette entrée ; une fonction qui possède un paramètre facultatif ne prouve pas que le jeu l’alimente.

## 5. Convergences à tester avant d’ajouter des modèles

Les composants peuvent s’accorder sur les formats tout en divergeant sur le sens. Il faut donc éprouver, pour chaque profil : deux demandes du même stock ; une commande répétée ; un droit expirant pendant un trajet ; un message reçu après un changement de chef ; un événement découvert par un solveur avant la date demandée ; une sauvegarde au milieu d’un transfert ; l’absence d’un partenaire facultatif ; une panne d’un partenaire requis.

Les tests ne demandent pas que tous les profils donnent le même monde. Ils demandent que chaque profil respecte ses règles annoncées, et qu’un changement de profil soit explicite, versionné et migrable dans les domaines déclarés.
