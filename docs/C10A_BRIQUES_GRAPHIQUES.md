# C10a — Briques graphiques : convention et utilisation

**Profil graphique par défaut de la bibliothèque.** C10a fournit des définitions réutilisables, un catalogue, des instances plaçables et une vue interactive sur CPU. Les conventions ci-dessous permettent de composer immédiatement une scène, puis de remplacer son apparence ou son adaptateur de rendu.

Une brique graphique décrit une représentation. L'application choisit si elle désigne un objet matériel, une zone, un acteur ou une simple indication. Une grille aide au placement et aux requêtes ; elle ne découpe pas automatiquement chaque objet en petits objets simulés.

## 1. Convention commune

| Sujet | Convention du profil |
| --- | --- |
| Unité | Mètre pour les positions et dimensions de la scène |
| Axes | X et Y au sol, Z vers le haut |
| Origine d'une définition | Repère local `(0, 0, 0)` ; une boîte simple commence à cette origine |
| Placement par les outils | Accrochage à une grille de **0,5 m**, configurable à la création de la scène |
| Géométrie visuelle | Dimensions libres : un élément fin n'impose pas de raffiner toute la grille |
| Orientation | Quarts de tour autour de Z ; `R90(x, y) = (-y, x)` |
| Transformation | Échelle sur les axes locaux, puis rotation, puis translation |
| Vue fournie | Projection orthographique oblique, zoom, déplacement et coupe par hauteur |
| Apparence fournie | Formes simples et palette ; aucun téléchargement de ressources nécessaire |
| Actualisation | À la modification ; aucune boucle périodique nécessaire pour une scène statique |

L'origine est un ancrage déclaré, pas un recentrage automatique. Tourner une définition peut placer une partie de sa géométrie à des coordonnées locales négatives. La même transformation sert au dessin, à l'enveloppe et à la sélection.

Le pas de grille est une convention de travail. L'API peut recevoir une position plus fine ; les outils interactifs appliquent explicitement l'accrochage. Les briques emploient leurs dimensions propres et peuvent couvrir une fraction de cellule ou plusieurs cellules.

## 2. Définition, instance, vue et liaison

| Élément | Rôle | Ce qu'il conserve |
| --- | --- | --- |
| `Box` | Primitive graphique | Taille, décalage local et couleur |
| `Brick` | Définition réutilisable | Nom de catalogue et liste de primitives locales |
| `Catalogue` | Ressources disponibles | Définitions et révisions nécessaires à leur remplacement |
| `GraphicInstance` | Exemplaire placé | Identité, définition choisie, pose, échelle, visibilité et éventuel `entity_id` |
| `Scene` | Composition graphique | Instances et résultats géométriques dérivés |
| `Viewport` | Paramètres d'une vue | Dimensions d'affichage, échelle, origine, coupe et fond |
| `RenderCache` | Projection et sélection | Faces projetées et correspondance avec les instances |
| `CanvasRenderer` | Adaptateur natif | Objets de dessin Tk et leurs mises à jour |

Une définition peut servir à de nombreuses instances. Une brique composée contient plusieurs primitives graphiques ; ces primitives ne deviennent pas autant d'agents, de corps physiques ou de processus. Une instance reste sélectionnable par son identité commune.

`entity_id` est une liaison facultative vers un élément métier. Elle n'ajoute pas automatiquement une masse, une collision, un stock ou un comportement. L'application choisit quelle définition fait autorité pour chaque propriété et quels résultats doivent être transmis à un autre composant.

La **projection datée** définie dans [F16](families/F16-presentation.md) garde son rôle lorsqu'on affiche un état du monde. Une ressource graphique statique n'a pas besoin d'une horloge. Si le jeu possède déjà la pose d'un objet, son adaptateur met à jour la représentation ; la scène graphique ne devient pas une seconde autorité sur son mouvement.

## 3. Un grand objet reste un grand objet

Un bloc graphique de **6 × 3 × 2 m** fournit :

- une définition réutilisable et une instance placée ;
- une seule boîte graphique, sans génération de petites pièces ;
- une empreinte de **12 × 6 = 72 cellules** sur la grille de 0,5 m ;
- un volume d'encombrement de **36 m³**.

Le nombre 72 est calculé à partir d'un intervalle d'indices. Il n'exige ni 72 objets-cellules ni une simulation de chacun d'eux. Le volume de 36 m³ décrit l'enveloppe du bloc : il ne prouve pas qu'il contient 36 m³ de matière et ne permet pas de déduire sa masse.

Pour une brique composée, le volume englobant peut inclure des espaces vides. Une coque, une structure ajourée et un bloc plein peuvent donc avoir la même enveloppe graphique tout en ayant des bilans matériels différents.

## 4. Première utilisation en Python

Les entrées de façade sont dans `noyau.graphics`. Cet exemple n'exige ni fenêtre, ni navigateur, ni autre moteur :

```python
from noyau.graphics import Catalogue, Scene, box_brick

catalogue = Catalogue()
catalogue.define(box_brick("grand-volume", (6, 3, 2), color="#7c9aad"))

scene = Scene(catalogue, grid=0.5)
instance = scene.place("grand-volume", at=(0, 0, 0), id="volume-1")
measure = scene.measure(instance.id)

assert len(scene.instances()) == 1
assert len(scene.world_boxes(instance.id)) == 1
assert measure.size == (6, 3, 2)
assert measure.footprint == (0, 0, 12, 6)
assert measure.cell_count == 72
assert measure.bounding_volume == 36
```

L'empreinte `(x0, y0, x1, y1)` est un intervalle **demi-ouvert d'indices de cellules** : les bornes supérieures sont exclues. Une instance déplacée ou tournée conserve son identité ; ses mesures dérivées sont recalculées lorsqu'on les demande après la modification.

| Opération | Usage |
| --- | --- |
| `Box(size, at, color)` | Définir une partie dans le repère local de la brique |
| `Brick(name, parts)` | Assembler des parties graphiques sous un nom réutilisable |
| `box_brick(name, size, color)` | Construire directement une définition à une boîte |
| `Catalogue.define(brick)` | Ajouter une définition ou remplacer explicitement celle du même nom |
| `Catalogue.get(name)` / `names()` | Choisir et consulter les ressources disponibles |
| `default_catalogue()` | Obtenir le catalogue fourni par la bibliothèque |
| `Scene(catalogue=None, grid=0.5)` | Créer une scène avec le catalogue fourni ou celui de l'appelant |
| `scene.place(name, at, id=..., turns=..., scale=..., entity_id=...)` | Placer une instance ; l'identité peut être fournie ou attribuée par la scène |
| `scene.update(id, at=..., turns=..., scale=..., visible=...)` | Modifier les paramètres d'une instance |
| `scene.remove(id)` / `get(id)` / `instances()` | Retirer ou consulter les instances |
| `scene.world_boxes(id)` | Lire les boîtes transformées, mises en cache |
| `scene.measure(id)` | Lire taille, volume englobant, empreinte et nombre de cellules |
| `snap(value, step=0.5)` | Accrocher une coordonnée dans un outil de placement |

Les arguments omis de `update` conservent leur valeur. Remplacer une définition sous le même nom modifie les instances qui l'utilisent à leur prochaine actualisation ; définir à nouveau une valeur identique ne constitue pas un changement utile.

## 5. Afficher et sélectionner

`noyau.graphics_view` expose `Viewport`, `RenderCache` et `CanvasRenderer`. La vue reçoit la scène et projette ses instances ; elle ne modifie aucun état métier.

Après `cache.update(scene, viewport)`, `cache.pick(x, y)` retourne l'identité de l'instance visible sous les coordonnées d'écran, ou `None`. `cache.to_svg(selected=None)` exporte la vue courante. Une autre présentation peut utiliser les mêmes définitions sans reprendre le stockage interne du cache.

`RenderCache.update` retourne un `RenderUpdate` avec les faces, les identités `changed`/`removed`, l'indicateur `unchanged` et les nombres `projected_instances`/`polygons`. `projected_instances` compte les instances reprojetées pendant cet appel ; `polygons` décrit les faces de la vue, y compris celles conservées en cache. `CanvasRenderer(canvas).update(scene, viewport, selected=None)` traduit les changements vers un canevas Tk ; son résultat expose notamment `created`, `updated`, `deleted`, `reordered` et `draw_calls`.

La coupe choisit ce que la vue montre. Elle ne retire pas les parties cachées de la description ni de la simulation. La sélection est un état d'interface ; demander une action métier sur cette sélection reste une opération de l'application.

### Fenêtre native

Depuis la racine du dépôt :

```bash
python3 -m noyau.graphics_tk
```

La fenêtre propose les onglets **Briques**, **Sélection** et **Vue**. Dans Briques, saisir **X/Y/Z** puis « Créer la boîte et la choisir » définit une seule pièce et active son placement ; le clic suivant la pose. Le catalogue et les modes **Placer** et **Sélectionner** restent disponibles. Le clic place ou sélectionne ; le glissement déplace sur la grille. Dans la zone de dessin, **R** tourne, **Suppr** retire et les flèches déplacent la sélection ; ces raccourcis ne modifient pas un objet pendant la saisie de dimensions. Les boutons donnent également accès aux rotations, retraits, zooms, déplacements de vue et à la coupe.

Depuis C02c, l’atelier ajoute l’onglet **Règles** : zone connue et politique de recouvrement. Un placement géométriquement refusé conserve la scène. L’API `Scene` reste utilisable seule pour la présentation libre ; `Scene.preview_boxes(...)` prépare une géométrie candidate sans modifier ses instances ni ses caches. La composition `GraphicPlacement` est détaillée dans le [guide d’occupation](C02C_OCCUPATION_SPATIALE.md).

Depuis [C02d](C02D_INTERACTIONS_ET_MOUVEMENT.md), l'onglet **Interactions** configure les capacités par objet et les translations contrôlées. `Scene.prepare_patch(...)` et `commit_patch(...)` fournissent une publication préparée de plusieurs instances ; ils ne sont pas eux-mêmes une autorisation métier. `GraphicInteractions` relie le trajet et ses règles à ce patch. Création et rotation restent des contrôles de pose finale ; le remplacement avec substituts explicites est disponible dans la façade Python.

L'adaptateur demande une installation de Python disposant de **Tk** et d'un affichage utilisable. Tk est une dépendance native facultative de cette fenêtre, pas une dépendance de simulation ni un paquet Python à télécharger pour chaque brique. Le modèle et l'export restent utilisables sans ouvrir de fenêtre.

```bash
python3 -m noyau.graphics_tk --svg scene.svg
python3 -m noyau.graphics_tk --smoke
```

L'export produit une vue inspectable sans lancer la fenêtre. `--smoke` sert à vérifier le parcours de l'adaptateur natif dans un environnement avec affichage, notamment sous Xvfb en CI. Il ne constitue pas une mesure de fluidité sur le Chromebook.

## 6. Calculer selon les changements

Le profil distingue la géométrie transformée d'une instance et sa projection dans une vue. Les caches suivent ces deux responsabilités.

| Changement | Travail nécessaire |
| --- | --- |
| Aucun changement de scène, de vue ou de sélection | Aucun recalcul géométrique, aucune reprojection, aucun appel de dessin |
| Pose ou échelle d'une instance | Recalcul de cette instance et reprojection dans les vues concernées |
| Définition de catalogue remplacée | Invalidation des instances qui utilisent cette définition |
| Instance retirée | Retrait de ses résultats dérivés et de ses objets de dessin |
| Caméra, zoom, taille d'affichage ou coupe | Invalidation de la projection de la vue ; la géométrie de scène reste réutilisable |
| Sélection seule | Modification de l'indication de sélection, sans recalcul du modèle |

Après une modification locale, un tri ou un parcours global de références peut encore être nécessaire pour établir l'ordre visible. **Une seule instance reprojetée ne signifie donc pas un coût total constant.** Les compteurs rendent ce travail observable ; ils ne sont pas une promesse de cadence indépendante du matériel.

Une [preuve reproductible sur 1 000 instances](../receipts/c10a-changes-2026-12-26.json), produite par `python3 -B -S benchmarks/c10a_changes.py --count 1000`, compte le travail : 0 reprojection / 0 appel de dessin au repos ; 1 reprojection / 3 mises à jour de coordonnées pour déplacer une instance ; 0 reprojection pour une sélection seule. Elle utilise un adaptateur de comptage, sans prétendre mesurer les images par seconde ni la fenêtre native.

Cette stratégie ne lance pas une simulation de chaque partie à chaque image. Elle conserve les définitions et calcule les résultats dérivés lorsque leurs entrées changent. La fréquence d'affichage ne définit ni le pas physique ni la durée d'une fabrication.

Le bilan pur de [C02b](C02B_NOMENCLATURE_STATIQUE.md) reste appelé à la demande. C10a n'installe pas un cache métier incrémental universel : la masse, les quantités et leurs dépendances restent dans le composant qui en possède l'autorité.

## 7. Rôle des contrats existants

[C02a](C02A_ADRESSES_ET_INTERFACES.md) conserve ses adresses, repères et interfaces exacts. C10a choisit un profil de présentation plus direct : coordonnées flottantes finies et arrondi aux pixels. Il ne remplace ni les valeurs F00 ni leurs règles d'échange par des approximations silencieuses. Un adaptateur convertit explicitement les données nécessaires au dessin.

Le calcul d'empreinte emploie une tolérance de **quatre ulp** autour d'un indice entier après division de la coordonnée par le pas : elle suit la précision du nombre flottant représenté. Il garantit ensuite une plage non vide sur chaque axe, même pour un détail très fin. Cette convention évite une cellule supplémentaire due à l'arithmétique flottante ordinaire sans faire disparaître un élément ; elle ne remplace pas un contrat de géométrie exacte ou une règle de collision.

[C02b](C02B_NOMENCLATURE_STATIQUE.md) conserve la description matérielle et les bilans. Plusieurs boîtes dessinées peuvent représenter une seule pièce ; une boîte peut illustrer un assemblage. Cette liaison est choisie par l'application et ne se déduit pas de l'apparence.

[F16](families/F16-presentation.md) conserve caméra, sélection, animation et adaptateurs. Une vue datée demeure pertinente pour lire une simulation en évolution ; elle n'est pas obligatoire pour créer un catalogue graphique. Le renderer reste remplaçable sans transformer les ressources du catalogue en objets propres à une interface.

## 8. Vérification et limites de livraison

**Référence de livraison C10a : 323 tests réussis, dont 40 nouveaux tests C10a**, sans dépendance de test. Les 11 exemples Python documentaires s’exécutent, le paquet s’importe en environnement isolé sans Tk ni autre famille, et l’export SVG fonctionne sans affichage. Les [reçus de livraison](../receipts/c10a-2026-12-26.json) donnent les commandes et limites. Le job `graphics-native` de la [CI](../.github/workflows/ci.yml) ouvre une vraie fenêtre Tk sous Xvfb et exerce création, placement, sélection, rotation, déplacement, caméra/coupe et retrait ; son résultat attaché au commit fait autorité pour cette recette. La validation sur le Chromebook reste à effectuer sur cet appareil.

Ce profil fournit une convention exploitable et une référence CPU. Il ne fournit pas un solveur de collision, une loi de gravité, une réservation d'emplacement ou un catalogue universel de contenus. L’enveloppe aide les outils ; l’adaptateur [C02c](C02C_OCCUPATION_SPATIALE.md) accepte ou refuse désormais les placements de l’atelier selon ses formes d’occupation et sa politique.

Le renderer ordonne les faces par profondeur pour cette vue simple. Des objets interpénétrés ou des compositions complexes peuvent demander un autre traitement de visibilité ; la sélection suit l'image effectivement dessinée. Le profil ne prétend pas résoudre toute géométrie 3D.

Les extensions se choisissent à partir d'un usage concret : ressources dessinées plus riches, autre caméra, animations ou adaptateur externe. Le critère de passage reste de pouvoir choisir, composer, afficher et manipuler les briques avec les conventions fournies.
