# C02a — Adresses, repères statiques et interfaces déclarées

**État : preuve exécutable de référence, 26 décembre 2026.** Le module
[`noyau.spatial`](../noyau/spatial.py) fournit une première tranche de
[F02 — Espaces](families/F02-espaces.md). Il dépend uniquement des contrats,
du codec et des valeurs F00, ainsi que de la bibliothèque standard Python.
Il fonctionne sans GPU, navigateur, boucle d'animation ou ordonnanceur.

La primitive commune est une adresse dans un support identifié. Une adresse
peut désigner un lieu abstrait sans géométrie. Un profil de grille est facultatif.
Les repères permettent des changements de coordonnées statiques exacts ; les
interfaces fournissent deux vues opposées d'une même liaison déclarée.

Cette preuve ne stocke pas un monde, ne déclare pas de corps matériel et ne
calcule ni collision, ni force, ni trajet. Elle ne contient aucune hypothèse
propre à un vaisseau, un village, un moteur graphique ou un jeu de gestion.

## 1. API et unités de responsabilité

| Valeur | Informations nécessaires | Opérations et portée |
| --- | --- | --- |
| `PlaceAddress` | `space`, `place` : deux `StableId` | Adresse opaque ; aucune coordonnée obligatoire |
| `CellAddress` | `space`, tuple d'indices entiers 2D ou 3D | Adresse mathématique ; aucune cellule allouée ou implicitement chargée |
| `Point` | `frame`, coordonnées rationnelles, `Unit` | Position exprimée dans un repère identifié |
| `Vector` | Même structure qu'un point | Déplacement spatial ; les translations ne le modifient pas |
| `Frame` | `id`, `space`, dimension, `Unit` | Parent facultatif, permutation signée et translation statiques |
| `FrameSet` | Tuple de définitions `Frame` | Forêt validée, `get(id)` et `transform(value, target, unit=None)` |
| `GridProfile` | Support `space`, `frame`, dimension, pas `Quantity` positif | `corner(address)` et `locate(point)`, sans stockage de cellules |
| `Endpoint` | Statut explicite et adresse | Région `known`, `unknown` ou `exterior` |
| `Interface` | Identifiant déclaré et deux extrémités distinctes | `view_from(address)` ; une seule identité partagée |
| `InterfaceView` | Interface et orientation `+1` ou `-1` | `source`, `target`, `id`, `reversed()` ; vue dérivée |
| `InterfaceSet` | Tuple de définitions `Interface` | Index par identité ; détection des doublons et des statuts contradictoires |

Les données sont immuables : tuples, valeurs gelées et index internes en lecture
seule. Un export construit des dictionnaires et listes indépendants ; modifier
cet export ne modifie pas les valeurs d'origine. Une importation ne conserve
aucune référence vers les conteneurs fournis par l'appelant.

Les frontières de composition demandent les types canoniques exacts. Un
sous-type de `Unit`, de `Point`, d'adresse ou d'interface ne devient pas
silencieusement une valeur de base après sérialisation. Les extensions métier
se construisent par composition, autour de ces valeurs. Les méthodes d'import
et d'export des valeurs spatiales refusent également les sous-classes.

## 2. Identités et espaces

`PlaceAddress(space, place)` distingue l'identité du support de celle du lieu.
Deux lieux ayant le même nom dans deux supports différents ne sont pas égaux.
Un `CellAddress` et un `PlaceAddress` restent deux formes d'adresse différentes,
même si l'application leur donne une signification apparentée.

`Frame.space` nomme le domaine métrique déclaré d'un repère. Un parent et son
enfant doivent partager cette identité, leur nombre de dimensions et la
dimension de leurs unités. Deux racines peuvent appartenir au même domaine :
cela n'invente aucune transformation entre elles. Une transformation exige un
ancêtre commun effectivement déclaré.

`GridProfile.space` nomme le support des **adresses de cellule**, tandis que
`GridProfile.frame` nomme le repère des **coordonnées**. Deux grilles de
granularités différentes peuvent ainsi partager un repère tout en conservant
des espaces d'adressage distincts. Le profil ne consulte aucun registre mondial
de repères : l'hôte choisit et vérifie cet assemblage explicite.

## 3. Profil numérique exact et borné

Le profil prend en charge deux ou trois dimensions. Une coordonnée accepte un
`int` Python exact ou une `Fraction` exacte, puis se normalise en fraction
réduite. Les booléens, flottants, sous-types numériques et listes utilisées à la
place d'un tuple de coordonnées sont refusés.

Les coordonnées publiques, les décalages et les échelles d'unités réutilisent
les bornes de F00 : numérateur dans `[-2**63, 2**63 - 1]`, dénominateur dans
`[1, 2**63 - 1]`, après réduction. Les indices de cellule sont des entiers
signés sur 64 bits. Les échelles d'unités et le pas de grille doivent être
strictement positifs. Un dépassement n'est ni tronqué ni arrondi.

Les calculs internes conservent leurs fractions exactes sans publier de valeur
intermédiaire bornée. Une translation peut donc produire temporairement une
valeur hors des 64 bits, puis une translation inverse la ramener dans le
profil. Seul le résultat public final doit rentrer dans les bornes. Un portage
doit conserver cette propriété, par exemple avec des entiers arbitraires ; des
intermédiaires 64 bits qui débordent ne sont pas équivalents.

Les unités sont explicites, multiplicatives et définies par F00 : identité,
identité de dimension et échelle rationnelle par rapport à la référence choisie.
Le module n'impose pas de catalogue de noms SI. L'application déclare par
exemple une dimension de longueur, un mètre d'échelle `1`, et un centimètre
d'échelle `1/100`. Deux définitions contradictoires du même identifiant d'unité
sont refusées lorsqu'elles se rencontrent dans un `FrameSet` ou une opération.
La détection n'est pas un registre global entre instances indépendantes.

### Transformations orthogonales statiques

`Frame.axes` est une permutation signée des axes numérotés de `1` à la dimension.
Chaque entrée décrit une composante de sortie dans le parent. En 2D,
`axes=(-2, 1)` transforme `(x, y)` en `(-y, x)`. En 3D, `(3, -1, 2)` transforme
`(x, y, z)` en `(z, -x, y)`.

Les réflexions sont admises, notamment `(-1, 2)`. Ces transformations sont donc
orthogonales ; elles ne sont pas toutes des rotations. Le profil n'accepte pas
d'angles arbitraires, de cisaillement ou d'interpolation flottante. Une évolution
vers de telles géométries demandera un autre profil numérique explicite.

Pour un repère enfant `c`, son parent `p`, la permutation signée `P` et les
échelles d'unités `s_c`, `s_p`, la convention est :

\[
x_p = (s_c / s_p)\,P(x_c) + t,
\qquad
v_p = (s_c / s_p)\,P(v_c).
\]

La translation `t`, stockée dans `Frame.offset`, s'exprime dans **l'unité du
parent**. Le vecteur n'en reçoit aucune. L'opération inverse soustrait la
translation pour un point, applique la permutation inverse, puis convertit
l'unité. `FrameSet.transform` parcourt seulement le chemin passant par le plus
proche ancêtre commun.

Une racine n'a pas de parent. Ses axes doivent être l'identité et son décalage
doit être nul : une transformation non triviale sur une racine serait ambiguë,
elle est donc refusée. Les arguments omis prennent ces valeurs neutres. Les
repères restent statiques ; aucune date de validité ni pose dynamique n'est
inventée.

### Exemple exécutable : points, vecteurs et aller-retour

Depuis la racine du dépôt, ce bloc peut être exécuté avec Python :

```python
from fractions import Fraction
from noyau.contracts import StableId
from noyau.spatial import Frame, FrameSet, Point, Vector
from noyau.values import Unit

def ident(value):
    return StableId("exemple", value)

length = ident("longueur")
metre = Unit(ident("m"), length)
centimetre = Unit(ident("cm"), length, Fraction(1, 100))
space = ident("domaine-metrique")
root = Frame(ident("reference"), space, 2, metre)
local = Frame(
    ident("local"), space, 2, centimetre, parent=root.id,
    axes=(-2, 1), offset=(10, -3),
)
frames = FrameSet((local, root))
point = Point(local.id, (200, 500), centimetre)
vector = Vector(local.id, (200, 500), centimetre)

assert frames.transform(point, root.id) == Point(root.id, (5, -1), metre)
assert frames.transform(vector, root.id) == Vector(root.id, (-5, 2), metre)
assert frames.transform(frames.transform(point, root.id), local.id) == point
assert frames.transform(frames.transform(vector, root.id), local.id) == vector
```

Le paramètre `unit` de `transform` permet de demander une autre unité compatible
pour le résultat. Sans ce paramètre, l'unité déclarée du repère cible est
utilisée. Le `Vector` de cette version représente un déplacement spatial ; les
vitesses, forces et autres grandeurs vectorielles de dimensions différentes
relèveront de contrats dédiés, pas d'un mélange avec l'unité des coordonnées.

## 4. Grille facultative et absence d'allocation implicite

`GridProfile` décrit un pas uniforme positif sur chaque axe, une origine nulle
et les axes du repère choisi. Une origine ou orientation différente peut être
déclarée par un autre repère. Ce profil ne crée aucun tableau dense, aucune
liste de cellules et aucun voisinage stocké.

`corner(address)` fournit le coin d'indices minimaux de la cellule mathématique.
`locate(point)` fournit les indices de la cellule qui contient le point, avec
des intervalles semi-ouverts `[i * pas, (i + 1) * pas[`. Le calcul utilise le
plancher mathématique, y compris pour les coordonnées négatives. Ces noms ne
promettent pas que la cellule existe, est connue, est libre ou peut être traversée.

```python
from fractions import Fraction
from noyau.contracts import StableId
from noyau.spatial import CellAddress, GridProfile, Point
from noyau.values import Quantity, Unit

def ident(value):
    return StableId("grille", value)

metre = Unit(ident("m"), ident("longueur"))
frame = ident("reference")
fine = GridProfile(ident("demi-metre"), frame, 2,
                   Quantity(Fraction(1, 2), metre))
coarse = GridProfile(ident("metre"), frame, 2, Quantity(1, metre))
point = Point(frame, (Fraction(3, 2), Fraction(-1, 4)), metre)

assert fine.locate(point) == CellAddress(fine.space, (3, -1))
assert coarse.locate(point) == CellAddress(coarse.space, (1, -1))
assert fine.corner(CellAddress(fine.space, (3, -1))) == Point(
    frame, (Fraction(3, 2), Fraction(-1, 2)), metre
)
```

Ce rapprochement de deux résolutions démontre un calcul d'adresses. Il ne prouve
pas encore la conservation d'un objet fin, de son volume ou de ses occupations
entre résolutions : cette preuve appartient à C02c. La granularité de 0,5 m
reste un choix de configuration, pas une constante du noyau.

## 5. Une interface, deux vues et des statuts explicites

Chaque `Endpoint` porte une adresse, quel que soit son statut :

| Statut | Interprétation dans l'instantané fourni |
| --- | --- |
| `known` | Région déclarée connue dans le périmètre de l'hôte |
| `unknown` | Région nommée dont les données ne sont pas connues ou disponibles |
| `exterior` | Limite extérieure expressément déclarée et nommée |

Un statut décrit la disponibilité spatiale de cet instantané. Il ne décrit ni
la connaissance d'un personnage, ni le vide matériel, ni une permission de
passage. Une région inconnue n'est pas assimilée à un extérieur. L'absence
d'une interface dans l'index produit `unknown_interface` ; elle ne crée pas une
liaison ou une région extérieure.

L'hôte attribue un identifiant canonique à chaque interface. Les extrémités sont
rangées dans un ordre canonique fondé sur la forme d'adresse, puis ses
identifiants ou indices. `view_from` donne une orientation à cette même valeur ;
`reversed()` échange la source et la destination sans créer une seconde frontière.
La vue `+1` part de la première extrémité canonique, la vue `-1` de la seconde.

```python
from noyau.contracts import StableId
from noyau.spatial import Endpoint, Interface, InterfaceSet, PlaceAddress

def ident(value):
    return StableId("topologie", value)

support = ident("lieux")
a = PlaceAddress(support, ident("a"))
b = PlaceAddress(support, ident("b"))
boundary = Interface(ident("interface-ab"),
                     Endpoint("known", a), Endpoint("unknown", b))
interfaces = InterfaceSet((boundary,))
forward = interfaces.get(boundary.id).view_from(a)
reverse = boundary.view_from(b)

assert forward.id == reverse.id == boundary.id
assert forward.source == reverse.target
assert forward.target == reverse.source
assert forward.reversed() == reverse
assert forward.target.status == "unknown"
```

`InterfaceSet` refuse deux définitions du même identifiant, même identiques. Il
refuse également des statuts contradictoires pour une même adresse dans un
instantané. Plusieurs interfaces d'identités différentes peuvent relier les
mêmes lieux : deux passages entre deux régions sont légitimes.

**La déduplication géométrique reste à construire.** Sans face, surface ou volume,
le module ne peut pas découvrir que deux identifiants désignent physiquement la
même frontière. L'hôte doit fournir cette identité commune. C02a garantit la
cohérence de ses deux vues et refuse les doublons d'identité ; il ne revendique
pas une subdivision géométrique sans double comptage. Aucune matière, surface
ou épaisseur n'est stockée ici.

## 6. Échange portable et diagnostics

Chaque valeur persistable propose `to_wire()` et `from_wire()`. `InterfaceView`
reste une vue dérivée : on conserve l'interface et on redemande sa vue depuis
une adresse. Le transport JSON utilise `noyau.codec.dumps` et
`noyau.codec.loads` ; aucun pickle ou objet Python arbitraire n'est accepté.

Les schémas sont fermés, avec `schema` et `version: 1` obligatoires. Les
fractions sont des couples `numerator` / `denominator` de chaînes décimales
canoniques, déjà réduites ; `2/4` est refusé à l'import. Les indices de cellule
utilisent également des chaînes décimales. Les dimensions et axes restent de
petits entiers JSON exacts.

Les constructeurs et imports des ensembles trient les définitions par
identifiant ; l'ordre de présentation d'une forêt ou d'un ensemble d'interfaces
ne change donc pas son export. Le constructeur d'interface trie ses extrémités.
Son import exige déjà cet ordre canonique et refuse un document inversé avec
`noncanonical_interface`. Un aller-retour valide conserve l'égalité des valeurs.

| Cas refusé | Code principal |
| --- | --- |
| Identité de repère absente, parent absent | `unknown_frame` |
| Deux racines sans chemin déclaré | `disconnected_frames` |
| Supports métriques ou supports de grille incompatibles | `space_mismatch` |
| Nombre de dimensions incohérent | `dimension_mismatch` |
| Définition d'unité contradictoire | `unit_conflict` |
| Dimensions d'unités différentes | `incompatible_dimension` |
| Cycle, profondeur excessive, définition dupliquée | `frame_cycle`, `frame_depth`, `duplicate_frame` |
| Transformation non neutre d'une racine, axes invalides | `invalid_root`, `invalid_axes` |
| Résultat hors des bornes numériques | `integer_range` |
| Point dans un autre repère que celui d'une grille | `frame_mismatch` |
| Interface absente, adresse sans extrémité correspondante | `unknown_interface`, `unknown_endpoint` |
| Identifiant d'interface dupliqué, disponibilité contradictoire | `duplicate_interface`, `availability_conflict` |

Ces codes sont portés par `ContractError`, comme dans F00. Le module valide
l'ensemble avant de le rendre utilisable et ne répare pas une définition
contradictoire. Lorsque plusieurs erreurs sont présentes, l'appelant ne doit
pas dépendre d'un ordre universel de diagnostic.

## 7. Bornes, coût CPU et indépendance

Les limites de ce profil de référence sont explicites :

| Ressource | Limite |
| --- | --- |
| Dimensions | 2 ou 3 |
| Définitions par `FrameSet` | 256 |
| Repères sur une chaîne, racine comprise | 64 |
| Définitions par `InterfaceSet` | 1 024 |
| Document JSON | Budgets cumulés de F00, dont 1 048 576 octets et 65 536 nœuds |

Les ensembles vides sont permis. Les budgets du codec s'appliquent à
l'instantané **entier**, à la construction comme à l'import. Ils peuvent refuser
un ensemble avant le maximum de définitions, selon sa taille sérialisée. Ces
limites ne doivent donc pas être présentées comme une capacité garantie de
1 024 interfaces arbitrairement volumineuses.

Pour `n` repères et une profondeur maximale `h`, la validation topologique
parcourt au plus `O(n*h)` repères, en plus du tri et de la sérialisation bornée.
Une transformation parcourt `O(h)` repères avec deux ou trois composantes. Les
opérations rationnelles ont un coût dépendant de la taille de leurs entiers
intermédiaires ; exactitude ne signifie pas coût machine constant. Les profils
de grille travaillent sur une adresse à la fois, sans coût proportionnel à
l'étendue du monde.

Aucune famille temporelle, relationnelle, transactionnelle ou de livraison
n'est importée par `noyau.spatial`. Le test d'import démarre un processus Python
sans site packages et vérifie que seuls `noyau.codec`, `noyau.contracts`,
`noyau.values` et `noyau.spatial` sont chargés. Ce lot établit l'autonomie sur CPU ;
il ne prétend pas mesurer le temps d'exécution ou la consommation d'un Chromebook.

## 8. Vérification et suite du travail

La commande de recette locale est :

```sh
python3 -B -S -m unittest tests.test_spatial -v
```

Les 32 tests couvrent notamment les 8 permutations signées en 2D et les 48 en
3D, comparées à un oracle par matrices denses ; les points et vecteurs sont
contrôlés séparément. Ils vérifient les trajets inverses et entre branches, les
conversions d'unités, les racines déconnectées, les cycles, les bornes, les
fractions intermédiaires temporairement hors limites, les grilles négatives,
l'immuabilité, les statuts et les deux vues d'une interface.

[`tests/fixtures/c02a-vectors.json`](../tests/fixtures/c02a-vectors.json) fournit
20 cas transportables avec résultats ou codes d'erreur attendus écrits
indépendamment du calcul d'export du module. Ils servent de points de comparaison
pour un portage dans un autre langage ; ils ne constituent pas une preuve
exhaustive de toute implémentation future.

Les prochaines tranches doivent conserver ces limites de responsabilité :

La [tranche C02c](C02C_OCCUPATION_SPATIALE.md) est désormais disponible comme profil d’occupation en mètres, sans modifier ce contrat exact. La conversion depuis C02a reste explicite chez l’hôte.

1. **Géométrie et occupation C02c** : formes, empreintes, recouvrement, interfaces
   géométriques et preuves de conservation entre résolutions. Les adresses de
   C02a deviennent des références ; elles ne deviennent pas des corps physiques.
2. **Repères mobiles** : choisir un propriétaire unique des poses et des
   instantanés datés. L'ajout d'un temps de validité ne rend pas F01 obligatoire
   pour une carte statique.
3. **Navigation et réseaux** : interpréter les liaisons via des capacités ou
   prédicats explicites. Une interface déclarée ne promet ni ouverture, ni
   accessibilité, ni débit.
4. **Adaptateurs de simulation** : fournir les identités et unités depuis l'hôte,
   remplacer progressivement une capacité existante, et comparer les résultats
   avant de changer son autorité. Les recettes spécialisées viennent après les
   preuves de la brique commune.

Le plan général reste dans [PLAN_AVANCEMENT.md](PLAN_AVANCEMENT.md), et la
méthode de remplacement progressif dans
[INTEGRATION_PROGRESSIVE.md](INTEGRATION_PROGRESSIVE.md). C02a ne change pas le
propriétaire du monde de l'application et ne déclenche aucun événement caché.
