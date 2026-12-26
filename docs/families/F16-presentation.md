# F16 — Présentation, interaction et adaptateurs d'application

**Statut : proposition de conception et plan.** Cette famille rend les états observables et traduit les intentions de l'utilisateur en commandes. Elle ne contient pas les règles du monde. Voir [les contrats](../ARCHITECTURE_ET_CONTRATS.md), [le temps](../TEMPS_ET_CAUSALITE.md) et [l'exécution CPU](../PORTABILITE_ET_DEPENDANCES.md).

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

La primitive est **une projection datée d'un fait observé**, reliée à son identité et sa révision. Elle peut être une ligne de texte, une forme spatiale ou une arête de relation. Une vue complète assemble ces projections sans devenir une autre sauvegarde du monde.

| Élément | Nécessaire | Optionnel |
| --- | --- | --- |
| Vue | Date logique, révision ou cohérence de groupe, champs exposés | Niveau de détail et provenance |
| Élément affiché | Identité cible ou valeur, type de représentation | Style, icône, géométrie, étiquette |
| Interaction | Commande visée, paramètres, cible et préconditions | Prévisualisation et confirmation propre au jeu |
| Animation | État visuel source/cible et durée de présentation | Courbe d'interpolation, effets cosmétiques |
| Filtre | Critères et portée de lecture | Point de vue d'un acteur, niveau d'accès d'un outil |

Une pose affichée peut interpoler deux états connus. Elle ne remplace jamais la pose physique utilisée pour une collision ou un test d'accès. Une sélection réalisée sur une ancienne vue produit une commande avec une révision attendue ; le moteur peut la refuser si la situation a changé.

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

La première présentation est textuelle. Une seconde utilise des formes simples, coupes et mises à jour des seules régions modifiées. Les détails hors vue peuvent être omis du dessin sans être retirés de la simulation. Une cellule de 0,5 m n'impose ni un objet graphique par cellule ni l'affichage permanent de toutes ses faces.

Le rendu raster natif est une option documentée dans le guide de portabilité, à tester sur le Chromebook. La disponibilité des paquets et la cadence restent inconnues tant qu'elles n'ont pas été mesurées. Un moteur GPU externe peut être branché par une autre application ; aucune dépendance GPU ne remonte vers les composants.

Les caches de vues, textures et géométries sont bornés et invalidés par révision. Les graphes sociaux affichent une sélection utile au lieu d'imposer tous les liens à l'écran. Les mêmes limites valent pour un navigateur : l'existence d'un client web ne garantit pas une consommation faible.

## 7. Plan de développement

| Lot | Livrable | Dépendances | Critères de passage |
| --- | --- | --- | --- |
| **F16.1** | Projections versionnées et console locale | F00 ; port d'un composant | Lecture sans mutation ; commande refusée clairement si périmée ; aucune dépendance graphique |
| **F16.2** | Vues spatiales et abstraites CPU | F16.1 ; un port spatial et un port relationnel | Coupe et filtrage neutres ; caches bornés ; charge mesurée |
| **F16.3** | Animation et interactions cohérentes | F16.2 ; contrat temporel F01 | Même histoire avec plusieurs cadences de rendu ; sélection sur ancienne vue contrôlée |
| **F16.4** | Adaptateurs hôtes et relecture | F16.3 ; F15/F17 selon usage | Console et client graphique utilisent les mêmes contrats ; moteur autonome sans client |

Les scènes de recette sont une pièce médiévale, un caisson de colonie et un réseau relationnel sans carte. L'objectif est une lecture et une interaction utiles sur CPU, sans imposer la même représentation visuelle à chaque famille.
