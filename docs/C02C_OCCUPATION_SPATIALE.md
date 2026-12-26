# C02c — Occupation spatiale et contrôle du placement

**Profil pratique d’occupation sur CPU, API expérimentale.** Une pièce garde son identité et sa taille. Le composant décrit les volumes qu’elle occupe, retrouve les recouvrements et permet à une politique explicite de décider d’un placement. Il fonctionne sans fenêtre, GPU, physique ni horloge.

Le [profil graphique C10a](C10A_BRIQUES_GRAPHIQUES.md) fournit l’apparence et les outils. C02c fournit une autre responsabilité : savoir quels volumes se recouvrent dans un domaine déclaré connu. Le jeu reste responsable des droits de construire, de la consommation de matière et de la réalisation du travail.

## 1. Une forme entière, plusieurs usages

Une occupation possède une identité, une catégorie et une ou plusieurs boîtes alignées sur les axes. Ces boîtes décrivent une union de volumes ; elles ne sont pas autant de corps physiques ou de processus.

| Cas | Description retenue | Conséquence |
| --- | --- | --- |
| Bloc de 6 × 3 × 2 m | Un occupant, une boîte | Aucune subdivision en objets-cellules |
| Ouverture avec deux montants et une traverse | Un occupant, trois boîtes | L’espace entre les montants reste libre |
| Conduit de quelques centimètres | Une boîte fine aux dimensions propres | Le pas de placement ne l’épaissit pas |
| Assemblage détaillé représenté simplement | Forme choisie par son fournisseur | Son nombre de pièces matérielles reste indépendant |

Les blocs de l’index fournissent des candidats ; le contrôle final examine les parties. L’enveloppe graphique de C10a conserve son rôle de mesure d’encombrement : elle ne bouche pas le passage d’une ouverture dans C02c. Le module ne calcule pas le volume de matière de l’union, et ne déduit aucune masse.

La forme d’occupation n’est pas nécessairement l’apparence. Le profil de l’atelier choisit explicitement de reprendre les boîtes graphiques transformées. Un autre jeu peut fournir une forme différente, par exemple pour ignorer un détail décoratif ou réserver un dégagement.

## 2. Convention de coordonnées et de recouvrement

| Sujet | Convention |
| --- | --- |
| Dimensions | Trois axes ; X/Y au sol et Z vers le haut dans le profil fourni |
| Unité | Mètre pour toutes les coordonnées, dimensions et tolérances |
| Repère | Un repère nommé par index ; `frame="world"` par défaut |
| Nombres | Entiers ou flottants convertis en flottants finis ; booléens refusés |
| Boîte | Borne inférieure et borne supérieure strictement distinctes sur chaque axe |
| Contact | Faces, arêtes et sommets en contact sont permis |
| Recouvrement | Profondeur commune strictement supérieure à la tolérance sur chacun des trois axes |
| Tolérance | `0.0` m par défaut dans le cœur ; `1e-9` m explicitement choisi dans l’atelier |
| Domaine connu | Un volume rectangulaire déclaré ; contenance contrôlée sans tolérance |

Sur un axe, la profondeur commune vaut `min(haut_A, haut_B) - max(bas_A, bas_B)`. Une profondeur nulle est un contact. Une profondeur exactement égale à la tolérance ne constitue pas un recouvrement dans ce profil.

La tolérance est un choix annoncé de l’application. Elle peut rendre négligeable une pénétration très faible, y compris celle d’un élément plus fin que ce seuil. Elle n’est pas reprise implicitement des arrondis aux pixels ou du calcul d’emprise de C10a. Le cœur à tolérance nulle reste disponible pour distinguer toute intersection positive représentable.

Les coordonnées négatives sont admises. L’index utilise des divisions vers le bas pour repérer les blocs ; il ne tronque pas une coordonnée négative vers zéro. Les bornes non finies, inversées ou devenues indiscernables sont refusées ; les dimensions fournies à `from_size` doivent rester positives et finies.

[C02a](C02A_ADRESSES_ET_INTERFACES.md) conserve ses adresses, unités et transformations exactes. Lorsque l’hôte les utilise, il transforme les coordonnées vers le repère choisi, les convertit en mètres, puis effectue explicitement leur conversion vers le profil flottant de C02c. Ce lot n’ajoute pas de passerelle automatique et n’impose pas `StableId`, `FrameSet` ou `Unit` à chaque boîte.

## 3. Registre géométrique et politique de placement

Le registre accepte une description de géométrie, même si plusieurs occupations se recouvrent. Cela permet de charger ou d’inspecter une scène existante et d’appliquer des règles différentes selon l’usage.

**Enregistrer un occupant ne constitue donc pas une autorisation de le placer.** La requête `query` expose les recouvrements ; `check` les interprète selon une politique choisie. Par défaut, tout recouvrement détecté bloque. `OverlapPolicy(allowed_pairs=..., allow_all=...)` peut permettre certaines paires de catégories : l’autorisation est symétrique, quel que soit l’ordre des occupants.

Une catégorie vient du profil client. Une couleur, le nom d’une brique, sa visibilité ou l’état de la caméra n’accordent aucune autorisation. Même `allow_all=True` ne transforme pas un domaine inconnu ou une requête incomplète en placement valide.

| Résultat de requête | Signification |
| --- | --- |
| `ids` | Identités recouvrantes retrouvées, sans doublons |
| `known` | Toutes les parties demandées sont dans le domaine déclaré connu |
| `complete` | Réponse géométrique complète dans ce domaine et budget respecté |
| `reason` | Motif d’incomplétude, notamment région inconnue ou budget atteint |
| `revision` | Révision du registre interrogé |
| Compteurs | Candidats, tests de paires, visites de blocs et éventuel parcours de repli |

Une requête qui sort du domaine donne `known=False`, `complete=False` et `reason="unknown_region"`. Elle peut malgré tout retrouver des occupations connues ; leur absence ne prouve pas que le reste est libre. Ce motif reste prioritaire si le budget de calcul est aussi atteint.

Le registre refuse d’enregistrer une occupation hors de son domaine connu. Un autre index ou un futur fournisseur de régions pourra étendre l’espace disponible. Cette limitation ne modélise ni un mur ni une frontière physique.

## 4. API du composant autonome

Les types sont fournis par [`noyau.occupancy`](../noyau/occupancy.py).

| Opération | Rôle |
| --- | --- |
| `Bounds(lower, upper)` | Définir une boîte par ses deux coins |
| `Bounds.from_size(size, at=(0, 0, 0))` | Définir la même boîte directement par ses dimensions |
| `Occupant(id, parts, category="solid", frame="world")` | Décrire une occupation entière et ses volumes |
| `OccupancyIndex(known_bounds, ...)` | Créer un registre borné dans un repère déclaré |
| `index.with_occupant(occupant)` | Produire le registre avec cet ajout ou remplacement |
| `index.without(id)` | Produire le registre sans cet occupant |
| `index.query(parts, frame=None, exclude_id=None, max_pair_tests=None, tolerance=None)` | Chercher les recouvrements, en excluant éventuellement l’objet déplacé ; tolérance locale facultative sans changer l'index |
| `index.check(candidate, policy=OverlapPolicy())` | Décider selon le domaine, la complétude et la politique |
| `index.get(id)` / `items()` / `stats()` | Lire les occupants immuables et les compteurs du registre |

Les paramètres de construction séparent la forme du coût de recherche : `bucket_size=4.0`, `tolerance=0.0`, `max_items=10000`, `max_cells_per_item=64`, `max_pair_tests=100000` et `max_total_references=250000`. Ces valeurs sont les réglages par défaut. Les limites du profil sont de 128 parties par occupation, 10 000 occupants, 256 blocs par occupation avant repli, 1 000 000 tests de paires, 250 000 références d’index et 1 024 paires de catégories. Une requête peut abaisser son budget de tests jusqu’à zéro ; elle ne peut pas dépasser celui du registre. Le pas de placement de la scène graphique ne change aucun de ces paramètres automatiquement.

## 5. Exemple sans interface

```python
from noyau.occupancy import Bounds, Occupant, OccupancyIndex

index = OccupancyIndex(Bounds((-10, -10, -1), (20, 20, 10)))
whole = Occupant("bloc", (Bounds.from_size((6, 3, 2)),))
index = index.with_occupant(whole)

# Une ouverture est un seul occupant avec trois volumes.
opening = Occupant("ouverture", (
    Bounds.from_size((0.12, 0.12, 2), at=(8, 0, 0)),
    Bounds.from_size((0.12, 0.12, 2), at=(8.88, 0, 0)),
    Bounds.from_size((0.76, 0.12, 0.12), at=(8.12, 0, 1.88)),
))
index = index.with_occupant(opening)

# Le conduit traverse le trou sans toucher les montants.
pipe = Occupant("conduit", (
    Bounds.from_size((0.05, 1, 0.05), at=(8.5, -0.4, 0.7)),
))
assert index.check(pipe).allowed

# Une autre proposition pénètre le montant gauche.
blocked = Occupant("piece", (
    Bounds.from_size((0.2, 0.04, 0.5), at=(8.02, 0.04, 0.5)),
))
decision = index.check(blocked)
assert not decision.allowed
assert "ouverture" in decision.conflicts

# Un contact exact avec le grand bloc reste permis.
touching = Occupant("voisin", (
    Bounds.from_size((1, 1, 1), at=(6, 0, 0)),
))
assert index.check(touching).allowed

unknown = index.query((Bounds.from_size((1, 1, 1), at=(19.5, 0, 0)),))
assert not unknown.known and not unknown.complete
assert unknown.reason == "unknown_region"
```

Le contrôle n’a enregistré ni le conduit ni les propositions refusées. Pour publier un candidat admis dans ce registre autonome, l’hôte conserve le résultat de `index.with_occupant(candidate)`. Dans une application possédant plusieurs états liés, il utilise leur adaptateur de composition.

## 6. Calcul et stockage selon les changements

L’index regroupe les références dans des blocs grossiers de 4 m par défaut. Ce sont des accélérateurs de recherche, distincts des cellules de placement de 0,5 m. Un grand objet peut couvrir plusieurs blocs tout en gardant un seul enregistrement d’occupation.

Si sa couverture dépasse `max_cells_per_item`, le grand objet est conservé dans l’ensemble de repli, une seule fois. La requête le considère avec ses autres candidats. Une requête très étendue peut elle-même employer un parcours de repli borné au lieu d’énumérer un nombre démesuré de blocs. Les résultats restent comparables à une recherche exhaustive ; le repli ne signifie pas « aucun conflit ».

Les instantanés sont immuables. `with_occupant` et `without` produisent un nouveau registre ; les enregistrements et couvertures inchangés sont réutilisés. Un lecteur qui détient l’ancien registre garde une lecture cohérente. Un changement identique peut conserver le même instantané.

La mise à jour recalcule la couverture de l’occupation concernée. Des dictionnaires de références peuvent néanmoins être copiés, et une recherche peut encore rencontrer de nombreux candidats. **La re-indexation locale ne garantit pas un coût total constant.** `stats()` distingue occupants, blocs, références indexées et grands objets ; `coverage_computations` compte les calculs de couverture des modifications dans l’histoire de cet instantané. Le champ `candidates` d’une requête compte les candidats retenus, pas nécessairement tous inspectés si son budget est atteint. Ces compteurs ne constituent pas une mesure d’images par seconde sur Chromebook.

Une limite de capacité est un refus explicite. L’index précédent reste disponible et inchangé ; un budget de requête atteint produit une réponse incomplète. Les données géométriques ne sont jamais tronquées silencieusement pour faire entrer un candidat.

## 7. Liaison avec l’atelier graphique

La façade [`GraphicPlacement`](../noyau/graphics_placement.py) relie la scène C10a au contrôle d’occupation. Le profil choisit de convertir les boîtes graphiques transformées en volumes occupés. Cette convention est explicite et locale à l’adaptateur ; elle n’introduit pas une dépendance du cœur d’occupation vers le rendu.

| Opération | Résultat et portée |
| --- | --- |
| `GraphicPlacement(scene, index, policy=OverlapPolicy(), categories=None)` | Relier la scène à un index ; `categories` associe explicitement les noms de briques aux catégories |
| `placement.place(...)` | Contrôler puis placer ; paramètres de pose identiques à C10a, avec politique facultative pour cet appel |
| `placement.update(id, ...)` | Contrôler une modification géométrique ou appliquer un changement purement visuel |
| `placement.remove(id)` | Retirer de la scène et de l’index une instance gérée par l’adaptateur |
| `placement.index` | Lire l’instantané courant après contrôle de fraîcheur |
| `placement.synchronize()` | Adopter explicitement les changements externes de scène ou de catalogue |

`place` et `update` retournent `PlacementResult(accepted, instance, decision)`. Une décision expose `allowed`, `reason`, `conflicts` et le résultat géométrique `overlap`. Pour une absence de changement utile ou un changement purement visuel, `decision` vaut `None`.

La construction de l’adaptateur et `synchronize()` enregistrent la géométrie déjà fournie, y compris d’éventuels recouvrements ; elles ne certifient pas sa conformité à une politique. Des obstacles indépendants déjà présents dans l’index sont conservés, avec des identités distinctes de celles de la scène. Toute opération sur une projection devenue périmée lève `StalePlacementError` jusqu’à une synchronisation explicite. Une synchronisation sans changement ne parcourt pas les instances.

Pour un placement ou un déplacement, l’adaptateur prépare les volumes candidats et le prochain instantané d’index. Il vérifie le domaine, le budget et la politique avant de modifier la scène. Après la modification valide de la scène, il publie le nouvel index par affectation. Un refus conserve la pose et l’occupation précédentes, ainsi que leurs révisions.

La caméra, la coupe et la sélection restent des états de présentation. Masquer un objet ne libère pas sa place. Changer une couleur ne modifie pas son volume. La scène et son catalogue ne doivent pas être modifiés en contournant le protocole de l’adaptateur : leur cohérence est contrôlée avant les opérations qui en dépendent.

```python
from noyau.graphics import Scene, box_brick
from noyau.graphics_placement import GraphicPlacement
from noyau.occupancy import Bounds, OccupancyIndex

scene = Scene()
scene.catalogue.define(box_brick("grand-volume", (6, 3, 2)))
placement = GraphicPlacement(scene, OccupancyIndex(
    Bounds((-20, -20, -2), (20, 20, 10)), tolerance=1e-9,
))
assert placement.place("grand-volume", id="a").accepted
before_revision, before_index = scene.revision, placement.index
refused = placement.place("block", at=(1, 1, 1), id="b")
assert not refused.accepted
assert scene.revision == before_revision and placement.index is before_index
```

L’atelier conserve ses outils de création d’une boîte à dimensions X/Y/Z, de placement, rotation, déplacement et retrait. L’onglet **Règles** affiche la zone connue : X/Y de −8 à 24 m, Z de −4 à 16 m. La case **Recouvrements à la pose** modifie la politique des créations et rotations, sans permettre une sortie de cette zone. Depuis C02d, les translations emploient leurs capacités et règles d'interaction propres. Les refus expliquent la cause et laissent l’objet à sa dernière position admise. La grille assiste le placement ; la politique contrôle le résultat.

```bash
python3 -m noyau.graphics_tk
python3 -m noyau.graphics_tk --smoke
```

La fenêtre utilise Tk lorsqu’il est disponible. L’occupation, les décisions et les exemples Python ci-dessus n’ont besoin d’aucun affichage. La recette native de CI exerce le parcours de manipulation sous affichage logiciel ; elle ne qualifie pas les performances sur l’appareil cible.

## 8. Vérification et limites

**Vérification locale : 375 tests réussis, dont 52 nouveaux tests C02c** (27 pour le cœur, 25 pour l’adaptateur). L’oracle exhaustif utilise des intervalles rationnels sur 108 requêtes et trois tailles de blocs. Neuf [vecteurs de conformité](../tests/fixtures/c02c-vectors.json) donnent des cas attendus pour un futur portage. Le [relevé sur 1 000 objets](../receipts/c02c-counts-2026-12-26.json) distingue stockage et travail ; le [reçu de livraison](../receipts/c02c-2026-12-26.json) donne l’environnement et les commandes. Le job `graphics-native` de la [CI](../.github/workflows/ci.yml) exerce la vraie fenêtre, les refus sans effet, la politique et le retrait ; son résultat attaché au commit fait autorité pour la recette native. Aucune cadence Chromebook n’est qualifiée.

Ce lot contrôle les positions proposées. Il ne vérifie pas le volume parcouru entre deux positions : déplacer directement un objet au-delà d’un obstacle n’est pas un trajet validé. La collision continue, les forces, la gravité, les appuis, la navigation et les droits de construction appartiennent à d’autres capacités.

[C02d](C02D_INTERACTIONS_ET_MOUVEMENT.md) fournit désormais le contrôle continu d'une translation linéaire et des interactions configurables par objet. Le contrat C02c reste celui d'une position finale ; l'application choisit explicitement le parcours adapté.

Il ne fournit pas de réservation temporelle, de transaction entre propriétaires métier, de simulation de chaque cellule ni de nouveau format portable de sauvegarde. Les conventions, domaines et tolérances sont exposés pour préparer une autre implémentation sans confondre égalité du dessin, exactitude des valeurs C02a et résultat du contrôle d’occupation.
