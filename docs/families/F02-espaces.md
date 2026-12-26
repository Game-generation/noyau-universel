# F02 — Espaces, topologies et référentiels

**Statut : tranches statiques C02a et C02c implémentées, API expérimentale ; extensions proposées.** Les contrats associés précisent la partie disponible ; les autres capacités et lots restent un plan de développement. Cette famille peut servir à une carte de cases, à un bâtiment, à un réseau de lieux abstraits ou à un espace continu. Elle ne contient aucune règle propre au Vaisseau ou au Germe.


La [livraison C02a](../C02A_ADRESSES_ET_INTERFACES.md) fournit `noyau.spatial` : adresses abstraites ou de cellules, points/vecteurs, transformations orthogonales statiques exactes et interfaces à deux vues. La grille est facultative et ne stocke aucune cellule. Les 32 tests comprennent un oracle de matrices et des vecteurs portables. L’identité canonique d’une interface est déclarée par l’hôte : détecter automatiquement deux faces géométriquement identiques reste un travail ultérieur, comme la navigation.

La [livraison C02c](../C02C_OCCUPATION_SPATIALE.md) fournit `noyau.occupancy` : formes bornées en mètres, domaine connu, index immuable et requêtes de recouvrement. Le profil flottant reçoit des coordonnées déjà normalisées ; C02a reste utile pour les transformations exactes avant conversion explicite. L’adaptateur `noyau.graphics_placement` contrôle l’atelier C10a. Réservations temporelles, navigation et dynamique restent séparées.

[C02d](../C02D_INTERACTIONS_ET_MOUVEMENT.md) réutilise cet index pour retrouver les rencontres d'une translation linéaire et préparer les effets autorisés par objet. Le trajet relève de la cinématique F04 ; la configuration des effets converge avec F03/F06. Les numéros de familles restent des responsabilités, sans duplication des poses ni subdivision du grand objet.

**C04c — Déplacements prescrits dans le temps, premières tranches disponibles après C03b.** Les règles coordonnées/temps appartiennent à F04.A et F01. F02 leur fournit, si nécessaire, un repère, une vue d’occupation ou un parcours ; il ne choisit pas leur vitesse et ne conserve pas une deuxième position. Segments et parcours fournis fonctionnent sans attendre la navigation F02.4. Voir le [découpage C04c](../PLAN_AVANCEMENT.md).

## 1. Rôle et frontières

F02 répond à « où ? », « dans quel repère ? », « qu'est-ce qui est adjacent ? » et « quelles zones se recouvrent ? ». Elle expose les supports de requêtes spatiales, les frontières et la connectivité. Une cellule représente une subdivision de l'espace ; ce n'est ni un objet matériel, ni un corps rigide, ni un habitant, ni nécessairement une unité de stockage physique.

Le déplacement effectif appartient à F04 pour un corps dynamique, ou à un fournisseur de locomotion choisi par le jeu pour un déplacement abstrait. Les permissions sociales de passage viennent de F11 ; les propriétés d'un mur viennent de F03 ; l'étanchéité hydraulique est interprétée par F05. F02 ne devine aucune de ces règles à partir d'une couleur ou d'un nom d'objet.

## 2. Arbre des sous-familles

- **F02.A — Coordonnées et métriques** : axes et dimensions ; coordonnées locales entières ; positions continues ; distances et voisinages ; conversions d'unités explicites.
- **F02.B — Référentiels** : identité du repère ; parent ; transformation locale ; instants de validité ; projections entre repères ; rattachement d'un espace à un objet mobile.
- **F02.C — Supports spatiaux** : grille régulière ; cellules clairsemées ; graphe de lieux ; géométrie continue ; connexions entre supports distincts.
- **F02.D — Frontières et interfaces** : face orientée ; séparation intérieure/extérieure ; ouverture ; port de passage ; surface partagée ; connectivité conditionnelle.
- **F02.E — Occupation et contenance** : empreinte d'un objet ; sous-volume ; inclusion ; chevauchement autorisé ou interdit ; réservation d'emplacement.
- **F02.F — Requêtes et index** : recherche de voisins ; sélection par volume ; parcours de graphe ; invalidation locale ; index de navigation dérivés.
- **F02.G — Régions et niveaux de détail** : partition de stockage ; région chargée ; frontière entre résolutions ; vue agrégée, en coopération avec F14.

Ces branches sont des capacités ; elles ne justifient pas sept paquets obligatoires. Un graphe de trois lieux peut fonctionner sans maillage et sans géométrie de collision.

## 3. Granularité minimale utile

La primitive minimale est une **adresse dans un espace identifié**. Selon le fournisseur, cette adresse est un identifiant de lieu, un tuple entier de cellule, ou une position continue associée à un repère. Deux adresses numériquement égales dans des espaces différents ne sont pas égales.

Le profil graphique fourni emploie une grille de placement de **0,5 m de côté**, configurable à la création de la scène. Une tuile de 1 m occupe alors plusieurs cellules ; un caisson de 6 m peut rester une pièce entière. Une composition détaillée n’est ajoutée que si son usage la demande. Un conduit de 5 cm peut traverser une cellule par une géométrie et des ports propres, sans réduire la grille entière à 5 cm. En trois dimensions, réduire chaque longueur de cellule de moitié multiplie par huit le nombre de cellules d'un même volume rempli : le raffinement global n'est donc pas le mécanisme de détail par défaut.

Une frontière séparant deux cellules possède une identité canonique unique. Chaque cellule peut en consulter une vue orientée, mais la surface, son épaisseur et sa matière ne sont pas comptées deux fois. Une interface extérieure référence une limite explicite ; l'absence de cellule chargée ne signifie pas automatiquement « vide extérieur ».

Il n'existe pas de plus petite distance universelle imposée à tous les modèles. La précision, les tolérances de recouvrement et les limites de coordonnées appartiennent au profil spatial. Les changements d'échelle doivent préserver les identités et les quantités, selon F14.

## 4. Données nécessaires et options

| Primitive | Données nécessaires | Options et conditions |
| --- | --- | --- |
| Espace | Identifiant stable, type de support, dimension, unité, version du profil | Métadonnées de région, limites, partition de stockage |
| Adresse | Identifiant d'espace et coordonnées ou identifiant de lieu | Orientation, précision ou région de validité |
| Repère | Identifiant, parent éventuel, transformation définie et convention d'axes | Historique, interpolation de présentation ; vitesse et accélération fournies par F04 |
| Cellule | Adresse et état d'existence explicite | Tags, liens de voisinage dérogatoires ; aucun matériau obligatoire |
| Interface | Identifiant, extrémités, orientation, géométrie ou capacité de passage | Ouverture, connecteur, politique de traversée ; propriétés physiques externes |
| Occupation | Identifiant de l'occupant, support, empreinte et règle de chevauchement | Sous-volume, tolérance, réservation temporelle |

Les mesures géométriques utilisent des unités explicites, notamment m, m² et m³ pour le profil SI. Une rotation doit avoir une représentation et une convention annoncées. Une chaîne de repères ne peut contenir de cycle. Les coordonnées locales ne sont pas converties silencieusement en coordonnées globales de précision insuffisante.

**Autorité.** F02 possède la topologie, les attaches statiques et les index dérivés. Si F04 est activé, F04 possède les poses des corps mobiles ; F02 reçoit des instantanés datés pour ses requêtes. Il est interdit de stocker deux poses concurrentes présentées comme définitives. Une géométrie visuelle plus fine peut exister dans F16, mais elle ne modifie pas une collision ou un passage.

## 5. Contrats d'utilisation

Les noms suivants sont conceptuels :

- `locate(address, at)` vérifie la résolution et le repère d'une adresse ; une région inconnue produit un résultat « non disponible », pas une position inventée.
- `neighbors(address, profile)` décrit une connectivité géométrique. Le profil de locomotion et les permissions peuvent ensuite filtrer les transitions.
- `query_overlap(shape, frame, at)` retourne des identifiants et une version de lecture.
- `transform(point_or_vector, from_frame, to_frame, at)` distingue un point d'un vecteur et rejette les transformations absentes ou périmées.
- `propose_topology_change(change, expected_revision)` prépare une modification ; la validation et la publication passent par la transaction de l'application.

Les événements utiles sont `TopologyChanged`, `InterfaceChanged`, `OccupancyChanged` et `RegionAvailabilityChanged`. Ils transportent les identifiants et révisions affectés. Ils ne demandent pas à tous les consommateurs de relire tout le monde.

Un résultat de chemin est daté et révisable. Une porte qui se ferme peut invalider une route ; elle ne doit pas téléporter un agent de l'autre côté. L'algorithme de cheminement reste remplaçable : les clients dépendent du contrat de trajet et de son coût déclaré, non de l'implémentation d'un algorithme précis.

## 6. Temps et couplages conditionnels

F02 n'a pas besoin d'une boucle permanente. Une carte statique répond à des requêtes synchrones. Les réservations, repères mobiles et accès temporaires utilisent F01. Les changements de topologie sont appliqués à une frontière de transaction connue ; une lecture voit une version cohérente.

| Famille partenaire | Contrat échangé | Condition d'activation et limite |
| --- | --- | --- |
| F03 — Matière | Géométrie, contenance, interfaces matérielles | Si les lieux contiennent des objets ; F02 n'en possède pas la masse |
| F04 — Dynamique | Repère, pose datée, candidats de proximité | Si le mouvement est physique ; un repère mobile n'impose pas de simuler chaque cellule comme un corps |
| F05 — Réseaux | Connexions, ouvertures et volumes | Si la connectivité spatiale influence un flux ; F05 calcule le flux |
| F06 — Processus | Réservations d'emplacement et accessibilité | Si une tâche doit se dérouler quelque part |
| F08 — Information | Géométrie visible et obstacles | Si la perception est spatiale ; visibilité et connaissance restent distinctes |
| F09 — Agents | Trajets, coûts et validité | Si les agents se déplacent ; la décision de partir ne relève pas de F02 |
| F11 — Société | Prédicat de droit d'accès | Si une règle sociale limite le passage ; distinction entre porte fermée et passage interdit |
| F13/F14 | Propositions spatiales et changements de résolution | Seulement via les mêmes validations que les commandes ordinaires |

C02a emploie les types F00. C02c emploie seulement la bibliothèque standard et une convention de coordonnées explicitement normalisées ; il ne charge ni ordonnanceur ni rendu. Les capacités datées utilisent les contrats temporels nécessaires ou leur fournisseur hôte. Aucune famille sociale ou matérielle ne devient obligatoire pour une requête statique.

## 7. Mise en œuvre sur CPU

Le stockage initial sera clairsemé et partitionné. Les régions vides ne deviennent pas des millions d'objets Python. Les blocs de stockage ont une taille indépendante de la cellule de jeu. Les index sont reconstruisibles, versionnés et invalidés localement. Un mur répétitif peut être représenté par une plage ou une géométrie compacte.

Chaque requête coûteuse accepte une limite de travail ou retourne une continuation explicite. Une recherche interrompue n'est pas déclarée impossible. Les listes de résultats ont un ordre stable si elles influencent la simulation. La parallélisation, optionnelle, ne change pas la règle de résolution des conflits d'occupation.

## 8. Plan de développement

| Lot | Livrable | Dépendances | Critères d'acceptation |
| --- | --- | --- | --- |
| **F02.1 — Adresses et repères** | Types d'adresse, transformations, unités et conventions | F00 ; horodatage F01 si dynamique | Aller-retour entre repères dans une tolérance annoncée ; rejet des cycles et mélanges d'espaces ; cas 2D et 3D |
| **F02.2 — Cellules et interfaces** | Grille clairsemée, graphe de lieux, frontières uniques | F02.1 | Même interface vue depuis deux cellules ; régions absentes explicites ; subdivision sans duplication de surface |
| **F02.3 — Occupation et requêtes** | C02c : formes, index et contrôle de placement ; réservations ensuite | Repère commun et coordonnées normalisées ; C02a si conversion nécessaire ; C10a seulement pour l’adaptateur graphique | Sous-cellule et grands objets ; oracle exhaustif ; résultats partiels explicites ; refus préservant scène et index |
| **F02.4 — Navigation et invalidation** | Contrat de trajet, prédicats et révisions | F02.3 ; F01 pour réservations datées | Porte modifiée en route ; reprise sans téléportation ; accès social facultatif ; coût borné sur scène de référence |
| **F02.5 — Espaces connectés** | Passage entre repères et supports ; adapter de scène | F02.4 ; F04/F14 seulement dans les recettes concernées | Pièce médiévale, caisson du Germe et intérieur de véhicule mobile utilisent les mêmes contrats sans branchement sur le nom du jeu |

**Première preuve C02a.** Ne livrer que l’adresse, la transformation statique entre repères et les deux vues orientées d’une même interface. Une grille, une forme et un index ne deviennent obligatoires que lorsqu’une opération les réclame. Ce premier essai utilise deux régions abstraites et ne demande ni masse, ni moteur de mouvement, ni rendu.

**Raccord futur à C04c.** Distinguer une suite de points déjà fournie, son exécution datée et la recherche d’un chemin. Le contrôle spatial vérifie les portions effectivement demandées, y compris les obstacles entre deux positions consultées. Si une porte ou une région change, les dépendances concernées sont invalidées ; le fournisseur de déplacement choisit explicitement arrêt, refus ou nouvelle demande de parcours. Un chemin périmé n’est jamais une autorisation de téléportation. La réservation temporelle d’une zone et les arbitrages entre mobiles feront l’objet d’un contrat propre.

**Preuve d’occupation C02c.** Revendiquer qu’un élément fin traverse une ou plusieurs cellules exige la tranche géométrique de F02.3 ; F02.1–2 seules ne suffisent pas. Comparer les recouvrements indexés à un parcours exhaustif des mêmes formes sur de petits cas, avec limites et tolérances explicites. Une version en grille de 1 m et une version de 0,5 m doivent conserver les objets suivis ; le nombre de références de couverture peut changer. Le statut inconnu d’une région reste distinct d’un espace libre. Les réservations datées et la construction sont des preuves ultérieures.

## 9. Scènes de preuve et limites

La première scène abstraite comporte deux régions, une frontière et ses deux vues. La preuve d’occupation ajoute une ouverture et un élément fin. Une simulation sans géométrie peut ensuite employer trois lieux et leurs liaisons. Les adaptations à une salle médiévale ou à un habitat mobile viendront lorsque leurs capacités seront disponibles ; elles ne sont pas des livrables initiaux. Toutes ces preuves doivent pouvoir fonctionner sans moteur graphique.

L'objectif initial n'est ni un maillage universel, ni une navigation de foule exhaustive, ni un solveur de terrain déformable. Un fournisseur incompatible doit être refusé clairement. Le choix de 0,5 m est la convention de placement fournie, à évaluer sur les usages ; les formes d’occupation et la physique ne sont pas limitées à cette précision.

[C04c.1](../C04C1_DEPLACEMENTS_DATES.md) réutilise les points 2D/3D de C02a pour calculer un segment daté ; [C04c.2](../C04C2_PARCOURS_ET_ATTENTES.md) en compose un parcours fourni avec attentes. [C04c.3](../C04C3_EXECUTION_ET_INTERRUPTION.md) en engage la progression et les interruptions dans un propriétaire facultatif de la position. Ces composants ne modifient pas l’occupation et ne prouvent aucun passage ; le raccord aux requêtes de trajet reste C04c.4. Une intégration ne doit pas juxtaposer deux propriétaires indépendants de la même pose et annoncer leur publication atomique.
