# F16 — Présentation, interaction et adaptateurs d'application

**Statut : profil graphique C10a, adaptateurs de placement C02c et d'interaction C02d implémentés, API expérimentale ; extensions proposées.** Cette famille rend les états observables et traduit les intentions de l'utilisateur en commandes. Elle ne contient pas les règles du monde. Voir [les contrats](../ARCHITECTURE_ET_CONTRATS.md), [le temps](../TEMPS_ET_CAUSALITE.md) et [l'exécution CPU](../PORTABILITE_ET_DEPENDANCES.md).

## 1. Responsabilité et sous-familles

- **Vues de lecture** : projections cohérentes d'états, sélection et filtrage.
- **Présentations textuelles** : console, rapports, tableaux, journaux et exports.
- **Présentations spatiales** : plans 2D, isométrie, coupes et vues 3D simplifiées.
- **Présentations abstraites** : relations, chronologies, populations et réseaux.
- **Interaction** : sélection, commandes, prévisualisation et explication des refus.
- **Animation** : interpolation visuelle, transitions, indications d'action et effets cosmétiques.
- **Adaptateurs hôtes** : fenêtre native, client web optionnel et pont vers un moteur existant.
- **Accessibilité et diagnostic** : échelles, légendes, informations textuelles et inspection.

L'identité graphique d'un univers, ses textes, palettes et ressources appartiennent à l'application ou à ses contenus. F16 peut définir les points de branchement ; il ne rend pas obligatoire une esthétique spatiale ou médiévale.

## 2. Primitive et données

Une **définition graphique** décrit une ressource réutilisable : primitives locales, dimensions, apparence et ancrage. Une **instance graphique** choisit cette définition et lui donne une position, une orientation et, si nécessaire, une référence vers une identité métier. La **vue** choisit caméra, coupe et sélection.

La définition antérieure de **projection datée d’un fait observé** est conservée pour son rôle précis : représenter un état fourni par une simulation. La date ou la révision se rattache à ce fournisseur lorsqu’elle est nécessaire ; elle n’est pas obligatoire pour afficher une brique statique. La présentation ne devient pas une seconde sauvegarde des stocks ou des relations.

| Élément | Nécessaire | Conditionnel ou optionnel |
| --- | --- | --- |
| Définition graphique | Nom, formes locales, dimensions, apparence par défaut | Ancrages spécialisés, variantes, textures |
| Instance graphique | Définition, identité d’affichage, pose | Identité métier référencée, état visuel |
| Vue | Projection, caméra, sélection | Coupe, filtres, informations de cohérence du fournisseur |
| Projection d’un fait | Identité ou valeur exposée, cohérence de la lecture | Date, révision, provenance selon le moteur branché |
| Interaction métier | Commande visée et cible | Préconditions et révision attendue selon le port |
| Animation | États visuels et durée de présentation | Interpolation et effets cosmétiques |

Le [profil C10a](../C10A_BRIQUES_GRAPHIQUES.md) donne un catalogue et une façade directement utilisables. Il n’exige pas de construire une horloge, un propriétaire de commandes ou un registre d’unités pour dessiner une forme.

Une pose affichée peut interpoler deux états connus. Elle ne remplace jamais la pose physique utilisée pour une collision ou un test d'accès. Lorsqu’une action métier est demandée depuis une ancienne vue, l’adaptateur transmet la révision attendue si le port concerné l’exige ; le moteur peut refuser l’action si la situation a changé. La sélection seule reste un état de présentation.

Le contrôle optionnel de placement [C02c](../C02C_OCCUPATION_SPATIALE.md) prépare les formes d’occupation candidates avant publication. Le profil de l’atelier choisit explicitement les boîtes graphiques ; un autre client peut fournir une forme métier différente. Les refus gardent la pose précédente. Le contrôle de fraîcheur de l’adaptateur évite de consulter un index ancien après une modification extérieure.

[C02d](../C02D_INTERACTIONS_ET_MOUVEMENT.md) ajoute des interactions multiobjet. L'adaptateur prépare toutes les instances, l'index et les profils avant publication, au lieu d'enchaîner des mutations individuelles. Les plans deviennent périmés si la scène, le catalogue, l'index ou un profil change. La configuration d'une capacité n'est pas une couleur ou un réglage de caméra ; elle reste une donnée explicite de la composition.

## 3. Autorité et invariants

F16 possède caméra, sélection, disposition des panneaux, caches de dessin et progression des animations. Il ne possède ni stock, ni vitesse physique, ni relation sociale, ni calendrier du monde. Lire un état, déplacer une caméra ou exporter une image ne déclenche pas d'évolution métier.

Le nombre de lectures et de rafraîchissements n'affecte pas les événements simulés. Les effets cosmétiques utilisent des données ou un flux pseudo-aléatoire séparé, sans consommer celui de la simulation. Une requête demandant une information différée doit respecter sa date de validité ou demander une synchronisation par le contrat prévu ; elle ne calcule pas clandestinement un nouvel état.

La vue d'un personnage peut être filtrée par F08. Afficher une croyance n'est pas afficher un fait certain. Une vue d'administration peut accéder à davantage de données selon le profil, mais cette permission n'est pas implicite dans toutes les interfaces.

## 4. Contrat et temporalité

Les opérations conceptuelles sont `construire_vue`, `recevoir_snapshot`, `recevoir_diff`, `rendre`, `sélectionner` et `soumettre_commande`. Le rendu prend une vue déjà cohérente. Un diff indique sa révision de base ; si elle manque, le client redemande une vue complète.

Les horloges de présentation et de simulation sont séparées. Le client peut réduire sa fréquence de dessin, figer une animation ou reprendre une vue sans modifier les échéances. Une pause du monde peut laisser les menus et animations d'interface actifs. La vitesse demandée par l'utilisateur est une commande au coordinateur, pas une multiplication locale des vitesses dans le rendu.

Si le CPU est occupé, les vues intermédiaires peuvent être remplacées par une vue plus récente selon une politique déclarée. Les événements métier importants restent dans le journal ; ils ne disparaissent pas parce qu'aucune image ne les a représentés.

## 5. Couplages et fonctionnement autonome

| Famille | Usage | Condition |
| --- | --- | --- |
| F00 / F01 | Types, commandes, dates et révisions | Contrats de lecture et d'action connus |
| F02–F05 | Géométrie, supports, champs et réseaux | Unités, repères et niveaux de détail déclarés |
| F08 | Observations, croyances et visibilité | Séparation du point de vue et de l'état réel |
| F09–F12 | Actions, relations, institutions et échanges | Projections dédiées ; pas d'accès aux structures internes |
| F14 | Représentation exposée | Le rendu ne décide pas seul de la résolution simulée |
| F15 / F17 | Relecture, capture et inspection | Lecture neutre ; commandes désactivées en relecture passive |

F16 doit fonctionner avec un fichier de vues d'exemple ou un fournisseur factice. Inversement, les autres familles fonctionnent sans F16. Une interface console peut piloter une expérience sans fenêtre ; un client graphique se branche plus tard sur les mêmes commandes utiles.

## 6. CPU, granularité visuelle et limites

Le profil graphique par défaut C10a est livré avec des volumes simples, une vue oblique, une coupe et des outils de manipulation. La console reste un adaptateur possible, sans être un passage obligatoire avant le graphique. Les détails hors vue peuvent être omis du dessin sans être retirés de la simulation. Une cellule de 0,5 m n'impose ni un objet graphique par cellule ni l'affichage permanent de toutes ses faces.

Le premier adaptateur natif utilise Canvas Tk et ses objets de dessin conservés ; l’export SVG fonctionne sans fenêtre. Tk est une dépendance système du seul adaptateur graphique. Le parcours et les limites sont décrits dans C10a et dans le guide de portabilité, à vérifier sur le Chromebook. La disponibilité des paquets et la cadence restent inconnues tant qu'elles n'ont pas été mesurées. Un moteur GPU externe peut être branché par une autre application ; aucune dépendance GPU ne remonte vers les composants.

C10a conserve la géométrie dérivée par instance et les polygones projetés par vue. Sans modification, il ne reprojecte ni ne redessine. Une modification de pose ou de définition invalide les instances concernées ; caméra, zoom ou coupe invalident la vue. Un parcours ou un tri de références peut subsister lors d’une modification. Les futurs caches de textures auront leurs propres limites. Les graphes sociaux affichent une sélection utile au lieu d'imposer tous les liens à l'écran. Les mêmes limites valent pour un navigateur : l'existence d'un client web ne garantit pas une consommation faible.

## 7. Plan de développement

| Lot | Livrable | Dépendances | Critères de passage |
| --- | --- | --- | --- |
| **F16.0 — C10a** | Catalogue graphique, instances, mesures, vue CPU et manipulation | Aucune autre famille obligatoire ; liens métier facultatifs | Grand objet unique, calculs dérivés conservés, sélection visible et manipulation native |
| **F16.1** | Projections versionnées et console locale | F00 ; port d'un composant | Lecture sans mutation ; commande refusée clairement si périmée ; aucune dépendance graphique |
| **F16.2** | Vues spatiales et abstraites CPU | F16.0 ou fournisseur graphique ; port spatial ou relationnel seulement selon la vue | Coupe et filtrage neutres ; caches bornés ; charge mesurée |
| **F16.3** | Animation et interactions cohérentes | F16.2 ; dates et états temporels seulement pour les animations qui les utilisent | Même histoire avec plusieurs cadences de rendu ; sélection sur ancienne vue contrôlée |
| **F16.4** | Adaptateurs hôtes et relecture | F16.3 ; F15/F17 selon usage | Console et client graphique utilisent les mêmes contrats ; moteur autonome sans client |

La première recette est un petit catalogue générique de formes plaçables, dont un volume de 6 × 3 × 2 m conservé en une seule instance. Une pièce médiévale, un caisson de colonie et un réseau relationnel restent des épreuves d’intégration ultérieures. L'objectif est une lecture et une interaction utiles sur CPU, sans imposer la même représentation visuelle à chaque famille.

## Raccord mécanique disponible en C04b

La façade facultative `GraphicMechanics` relie les objets entiers du catalogue à leurs masses et vitesses explicites. Elle prépare la scène, l’occupation et l’état mécanique, puis les publie ensemble. Une représentation graphique qui ne peut pas reproduire exactement la géométrie contrôlée est refusée, sans translation supplémentaire ni déplacement vers la grille.

La caméra, le zoom et la visibilité restent indépendants des forces. Les valeurs inchangées et les projections conservées restent réutilisables. Le [guide C04b](../C04B_APPUI_ET_DEPLACEMENT.md) fournit un exemple Python ; la façade ne nécessite aucune fenêtre et n’ajoute pas de boucle d’animation imposée.
