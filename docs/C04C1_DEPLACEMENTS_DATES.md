# C04c.1 — Déplacements prescrits dans le temps

**API expérimentale introduite en `0.1.0a16` — 26 décembre 2026.** Après la livraison de C03b, cette première tranche répond au besoin de règles coordonnées/temps : donner un départ, une destination et une durée ou une vitesse maximale, puis obtenir la position à une date choisie.

Le module [`noyau.locomotion`](../noyau/locomotion.py) fournit un **segment analytique immuable**, en deux ou trois dimensions. Il réutilise les points et unités exacts de C02a, les dates de F01 et le codec F00. Il fonctionne avec la bibliothèque standard, sans moteur graphique, GPU, navigateur, agent ou mécanique de forces.

## 1. Ce qui est calculé et ce qui reste à l’hôte

Une règle et deux points définissent une proposition de mouvement. La consultation du plan renvoie une position et une progression ; elle ne publie aucune pose dans le monde et ne fait avancer aucune horloge. Le même calcul peut servir à un individu, un véhicule, un curseur de simulation ou un autre mobile entier.

Les dimensions de l’objet et la grille de construction de 0,5 m ne découpent pas ce segment. Le plan ne consulte ni l’occupation ni les forces. L’hôte reste responsable de la pose autoritaire, des événements susceptibles de changer le trajet et des contrôles de passage qu’il active. Un échantillon marqué `arrived` décrit le plan à la date demandée ; il n’est pas un reçu d’exécution d’une action.

[C04c.2](C04C2_PARCOURS_ET_ATTENTES.md) compose désormais ces segments avec des attentes ; [C04c.3](C04C3_EXECUTION_ET_INTERRUPTION.md) fournit leur exécution interruptible facultative. L’admission du trajet reste C04c.4 dans le [plan commun](PLAN_AVANCEMENT.md). C04c.1 se limite au calcul du segment et à l’échange de sa définition.

## 2. Deux règles pratiques

| Règle | Construction | Convention |
| --- | --- | --- |
| Durée imposée | `DurationRule(duration: Duration)` | Parcourir le segment sur ce nombre de tics logiques ; aucune conversion en secondes obligatoire |
| Vitesse maximale | `SpeedRule(clock: Clock, maximum: int \| Fraction)` | Choisir le plus petit nombre entier de tics permettant de respecter la vitesse euclidienne maximale |

`SpeedRule` exige une horloge dont `quantum_seconds` est déclaré et une vitesse strictement positive. `maximum` est exprimé **dans l’unité des coordonnées du plan, par seconde**. Une règle de valeur 2 utilisée avec des coordonnées en mètres signifie 2 m/s ; avec des coordonnées en centimètres, elle signifie 2 cm/s. La règle ne conserve pas une unité de longueur indépendante et n’effectue aucune conversion automatique.

Les deux points doivent posséder le même identifiant de repère, le même nombre de coordonnées et exactement la même définition d’unité. Deux unités convertibles restent à convertir explicitement avant la construction du plan. Une règle de durée doit utiliser la même horloge que le départ ; une règle de vitesse doit déclarer cette horloge. Les instants de consultation utilisent également cette identité d’horloge.

### Arrivée et vitesse réellement utilisée

Pour une durée de `N` tics, la progression dans l’intervalle actif vaut `(tic_consulté - tic_départ) / N`. Chaque coordonnée est calculée depuis les extrémités d’origine : `origine + progression × (destination - origine)`. Les précédentes consultations n’interviennent pas dans cette formule.

Pour une vitesse maximale `v` et un quantum de `q` secondes par tic, le plan retient le plus petit entier `N` tel que la distance euclidienne soit inférieure ou égale à `N × q × v`. La comparaison est effectuée exactement sur les carrés rationnels, y compris lorsque la distance elle-même est irrationnelle. Le calcul n’arrondit pas une racine flottante pour décider l’arrivée.

Cette convention arrondit l’arrivée vers un tic assez tardif et répartit le déplacement uniformément sur la durée retenue. La vitesse effective peut donc être inférieure à `maximum`. Le profil ne se déplace pas à vitesse maximale jusqu’à la destination pour ensuite attendre une fraction de tic. Si le jeu exige une autre convention, il lui faudra une autre règle explicitement définie.

## 3. API du plan et de l’échantillon

`plan_move(origin, destination, start, rule)` construit un `MovePlan`. Le constructeur `MovePlan(origin, destination, start, rule)` effectue les mêmes validations. Les entrées sont conservées comme valeurs immuables ; `finish` et `duration` sont dérivés à la construction.

| Attribut ou méthode | Sens |
| --- | --- |
| `origin`, `destination` | Points exacts fournis |
| `start` | Instant de départ |
| `rule` | Règle de durée ou de vitesse choisie |
| `finish` | Instant d’arrivée calculé |
| `duration` | Durée effective en tics |
| `sample(at)` | Échantillon pur à l’instant demandé |
| `to_wire()` / `MovePlan.from_wire(value)` | Échange de la définition validée du segment |

`MoveSample` contient `at`, `position`, `progress` et `status`. `at` reste la date demandée, même après l’arrivée ; `finish` est la date d’arrivée du plan. `progress` est une fraction exacte entre 0 et 1.

| Date consultée | Position | Progression | Statut |
| --- | --- | --- | --- |
| Avant `start` | Origine | 0 | `pending` |
| De `start` inclus à `finish` exclu | Interpolation analytique | De 0 inclus à 1 exclu | `active` |
| À partir de `finish` | Destination exacte | 1 | `arrived` |

Consulter le futur puis revenir lire une date antérieure ne modifie rien. Il n’existe pas de curseur d’exécution interne à déplacer. Le plan peut ainsi être consulté indépendamment de la fréquence de dessin ou du nombre de lectures de l’application.

### Exemple autonome : durée logique en trois dimensions

```python
from fractions import Fraction

from noyau.contracts import StableId
from noyau.locomotion import DurationRule, plan_move
from noyau.spatial import Point
from noyau.temporal import Clock
from noyau.values import Unit


def ident(value):
    return StableId("exemple", value)


metre = Unit(ident("metre"), ident("longueur"))
clock = Clock(ident("horloge-logique"), ident("origine-temps"))
origine = Point(ident("repere"), (1, 2, 3), metre)
destination = Point(origine.frame, (5, 2, 3), metre)
plan = plan_move(origine, destination, clock.instant(10), DurationRule(clock.duration(8)))
assert plan.finish == clock.instant(18)
assert plan.sample(clock.instant(9)).status == "pending"
assert plan.sample(clock.instant(50)).position == destination
lecture = plan.sample(clock.instant(12))
assert lecture.position.coordinates == (Fraction(2), Fraction(2), Fraction(3))
assert (lecture.progress, lecture.status) == (Fraction(1, 4), "active")
assert plan.sample(clock.instant(12)) == lecture
assert plan.origin == origine
```

### Exemple autonome : diagonale et arrivée sans vitesse excessive

```python
from fractions import Fraction

from noyau.contracts import StableId
from noyau.locomotion import SpeedRule, plan_move
from noyau.spatial import Point
from noyau.temporal import Clock
from noyau.values import Unit


def ident(value):
    return StableId("exemple", value)


metre = Unit(ident("metre"), ident("longueur"))
clock = Clock(ident("horloge"), ident("origine-temps"), Fraction(1, 10))
origine = Point(ident("repere"), (0, 0), metre)
destination = Point(origine.frame, (1, 1), metre)
plan = plan_move(origine, destination, clock.instant(0), SpeedRule(clock, 1))
assert plan.duration == clock.duration(15)
assert plan.finish == clock.instant(15)

# La distance au carré vaut 2 m² : 14 tics ne suffisent pas à 1 m/s.
assert Fraction(14, 10) ** 2 < 2 <= Fraction(15, 10) ** 2
lecture = plan.sample(clock.instant(5))
assert lecture.progress == Fraction(1, 3)
assert lecture.position.coordinates == (Fraction(1, 3), Fraction(1, 3))
assert plan.sample(clock.instant(15)).position == destination
assert plan.sample(clock.instant(100)).status == "arrived"
```

## 4. Attente, instantané et cas nuls

Une durée positive avec origine égale à destination représente une **attente sur place** : la progression temporelle augmente, le statut reste `active` jusqu’à la fin et la position ne change pas. Cette convention est une primitive pour les futurs parcours avec attente ; elle ne fournit pas encore une commande de pause ou de reprise.

Une durée nulle est admise uniquement si les points sont égaux. Le plan est alors `arrived` dès son départ. Un segment non nul sur zéro tic est refusé avec `zero_duration_motion`. Avec une règle de vitesse, une distance nulle donne aussi une durée nulle ; la vitesse déclarée reste strictement positive. Il faut utiliser une durée positive pour demander une attente.

### Exemple autonome : attendre puis distinguer un déplacement impossible

```python
from fractions import Fraction

from noyau.contracts import ContractError, StableId
from noyau.locomotion import DurationRule, plan_move
from noyau.spatial import Point
from noyau.temporal import Clock
from noyau.values import Unit


def ident(value):
    return StableId("exemple", value)


unit = Unit(ident("unite-carte"), ident("distance-carte"))
clock = Clock(ident("horloge"), ident("origine-temps"))
point = Point(ident("repere"), (0, 0), unit)
attente = plan_move(point, point, clock.instant(2), DurationRule(clock.duration(6)))
lecture = attente.sample(clock.instant(5))
assert (lecture.position, lecture.progress, lecture.status) == (point, Fraction(1, 2), "active")
assert attente.sample(clock.instant(8)).status == "arrived"
instantane = plan_move(point, point, clock.instant(2), DurationRule(clock.duration(0)))
assert instantane.sample(clock.instant(2)).status == "arrived"

try:
    plan_move(point, Point(point.frame, (1, 0), unit), clock.instant(2), DurationRule(clock.duration(0)))
except ContractError as error:
    assert error.code == "zero_duration_motion"
else:
    raise AssertionError("Le déplacement non nul en zéro tic doit être refusé")
```

## 5. Bornes numériques et refus explicites

Le profil reprend les valeurs rationnelles exactes de C02a : numérateur réduit signé sur 64 bits, dénominateur réduit positif sur 64 bits. Dates et durées sont des entiers non négatifs bornés sur 64 bits. Les flottants, booléens utilisés comme nombres et sous-classes non canoniques sont refusés aux frontières concernées.

Les différences et carrés intermédiaires peuvent demander des entiers plus larges que les valeurs publiques. L’implémentation Python les calcule exactement, puis vérifie la durée et la date finales. Un port doit préserver ce calcul sans débordement intermédiaire ni substitution d’un arrondi susceptible d’accélérer l’arrivée.

Des extrémités représentables ne garantissent pas que toute fraction intermédiaire le sera dans le profil public. `sample` refuse une position dont le numérateur ou le dénominateur réduit dépasse les bornes, avec `unrepresentable_position`. Il ne l’arrondit ni en flottant ni sur la grille. Les lectures qui réussissent conservent les mêmes résultats, quel que soit l’ordre des consultations.

| Diagnostic | Situation |
| --- | --- |
| `clock_mismatch` | Règle ou consultation dans une autre horloge |
| `frame_mismatch` / `dimension_mismatch` | Repères différents ou nombres de coordonnées différents |
| `unit_mismatch` | Unités distinctes : conversion explicite nécessaire |
| `unit_conflict` / `incompatible_dimension` | Définition d’unité contradictoire ou dimensions d’unité incompatibles |
| `no_time_scale` / `invalid_speed` | Vitesse sans quantum en secondes, ou maximum non positif |
| `zero_duration_motion` | Déplacement non nul demandé en zéro tic |
| `integer_range` | Durée ou fin hors bornes, ou entrée numérique hors profil |
| `unrepresentable_position` | Position exacte intermédiaire hors profil rationnel |

Les erreurs de types, schéma et codec conservent également leurs diagnostics. Un refus ne laisse pas un plan partiellement publié : construction et consultation sont des opérations sans mutation d’un propriétaire externe.

## 6. Échange de définition et portage

Les règles et le plan ont chacun un schéma fermé de version 1 : `noyau.locomotion_duration_rule`, `noyau.locomotion_speed_rule` et `noyau.move_plan`. La version de schéma est un entier JSON ; les tics et composantes rationnelles utilisent les chaînes décimales canoniques du dépôt.

Le plan exporte uniquement `origin`, `destination`, `start` et `rule`, avec son schéma et sa version. L’import recalcule `duration`, `finish` et les différences utiles : aucune seconde valeur de fin ne peut contredire les entrées. `MoveSample` est une vue dérivée sans format de sauvegarde propre.

Cet aller-retour conserve la définition d’un calcul. Il ne prouve pas qu’un mobile a réellement parcouru ce trajet, n’exporte pas une progression engagée dans le monde et ne fournit pas une reprise d’action après interruption. La progression engagée et sa reprise locale relèvent désormais de [C04c.3](C04C3_EXECUTION_ET_INTERRUPTION.md) et de son adaptateur facultatif ; elles restent distinctes de cet échange de définition.

### Exemple autonome : échange du plan et recalcul de l’arrivée

```python
from fractions import Fraction

from noyau import codec
from noyau.contracts import StableId
from noyau.locomotion import MovePlan, SpeedRule, plan_move
from noyau.spatial import Point
from noyau.temporal import Clock
from noyau.values import Unit


def ident(value):
    return StableId("exemple", value)


metre = Unit(ident("metre"), ident("longueur"))
clock = Clock(ident("horloge"), ident("origine-temps"), Fraction(1, 4))
origine = Point(ident("repere"), (0, 0, 0), metre)
destination = Point(origine.frame, (3, 4, 0), metre)
plan = plan_move(origine, destination, clock.instant(2), SpeedRule(clock, 2))
texte = codec.dumps(plan.to_wire())
repris = MovePlan.from_wire(codec.loads(texte))
assert repris == plan
assert repris.duration == clock.duration(10)
assert repris.finish == clock.instant(12)
assert repris.sample(clock.instant(7)).position.coordinates == (Fraction(3, 2), Fraction(2), Fraction(0))
assert codec.dumps(repris.to_wire()) == texte
assert "finish" not in repris.to_wire()
```

## 7. Intégration progressive et coût

Un jeu peut commencer par calculer ces plans à côté de son système de déplacement et comparer les positions attendues. Lorsqu’il les utilise, il garde une seule autorité sur la pose : l’adaptateur soumet une proposition datée à ce propriétaire, avec les préconditions nécessaires. Une lecture du plan reste une lecture, même si elle est demandée par le rendu.

Les positions se calculent depuis l’origine datée, sans boucle sur les tics précédents et sans accumulation de petits déplacements. Une nouvelle consigne demandera un nouveau segment depuis l’état réellement atteint. C04c.1 ne choisit pas cette origine à la place du jeu et n’annule pas une action précédente.

La construction conserve les extrémités, la règle et des différences dérivées ; elle n’alloue aucune cellule traversée. Une consultation calcule seulement les deux ou trois coordonnées concernées. Les validations, l’arithmétique exacte, l’export et la reconstruction des valeurs ont néanmoins un coût : aucune cadence Chromebook ou qualification ARM64 n’est déduite de ce profil fonctionnel.

Le contrôle des obstacles doit vérifier les portions réellement parcourues, y compris entre deux dates consultées. Le [contrat C02d](C02D_INTERACTIONS_ET_MOUVEMENT.md) constitue un fournisseur possible ; son raccord à ces coordonnées exactes, à ses mètres flottants et à la publication de la pose reste C04c.4. Les parcours fournis et attentes planifiées sont disponibles dans [C04c.2](C04C2_PARCOURS_ET_ATTENTES.md), puis les pauses commandées et changements de consigne dans [C04c.3](C04C3_EXECUTION_ET_INTERRUPTION.md). Réservations, recherche de chemin, foule et couplage aux forces gardent leurs propres étapes et critères.
