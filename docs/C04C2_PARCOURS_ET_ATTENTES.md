# C04c.2 — Parcours fournis et attentes

**API expérimentale introduite en `0.1.0a17` — 26 décembre 2026.** Un parcours réunit des destinations et des attentes explicites. Le jeu peut fournir une règle commune et la remplacer sur certaines étapes. La brique calcule la position prévue à une date choisie, sans avancer un personnage, créer un journal ou sauvegarder automatiquement le parcours.

Le module [`noyau.routes`](../noyau/routes.py) compose les segments de [C04c.1](C04C1_DEPLACEMENTS_DATES.md). Il utilise leurs points 2D/3D, leurs dates et leurs règles de durée ou de vitesse. Aucun agent, moteur de forces, carte d'occupation ou affichage n'est requis.

## 1. Une suite de destinations, sans recherche de chemin

`MoveTo(destination, rule=None)` demande un segment depuis la position finale de l'étape précédente. Si sa règle est absente, la règle commune du parcours est utilisée. `WaitFor(duration)` attend sur place pendant la durée indiquée et ne dépend pas de la règle commune.

`plan_route(origin, steps, start, rule=None, *, max_steps=256)` construit un `RoutePlan`. Le constructeur `RoutePlan` accepte les mêmes arguments. `steps` est une liste ou un tuple d'étapes ; le parcours en conserve une copie immuable. Les points et règles immuables peuvent être partagés entre plusieurs parcours ou mobiles.

| Entrée | Convention |
| --- | --- |
| `origin` | Point de départ dans un repère et une unité déclarés |
| `steps` | Ordre fourni par le jeu, composé de `MoveTo` et `WaitFor` |
| `start` | Date logique de départ |
| `rule` | Règle commune facultative pour les `MoveTo` sans règle propre |
| `max_steps` | Budget de construction choisi par l'hôte, de 0 à 16 384 ; défaut 256 |

Une `DurationRule` commune fixe une durée **pour chaque déplacement qui l'utilise**, pas une durée pour l'ensemble du parcours. Une `SpeedRule` commune exprime une vitesse maximale dans l'unité des coordonnées par seconde. Chaque segment conserve l'arrondi d'arrivée de C04c.1. Une étape `MoveTo` sans règle propre ni règle commune est refusée ; aucune vitesse « humaine » n'est déduite d'un nom ou d'une apparence.

L'itinéraire reste celui fourni. Un coin n'est pas remplacé par une diagonale entre le départ et l'arrivée. La grille de placement de 0,5 m ne subdivise ni les étapes ni l'objet qui suivrait ce parcours.

### Exemple autonome : un coin, puis une attente

```python
from fractions import Fraction

from noyau.contracts import StableId
from noyau.locomotion import DurationRule
from noyau.routes import MoveTo, WaitFor, plan_route
from noyau.spatial import Point
from noyau.temporal import Clock
from noyau.values import Unit


def ident(value):
    return StableId("exemple", value)


unit = Unit(ident("unite-carte"), ident("distance"))
clock = Clock(ident("horloge"), ident("epoque"))
origine = Point(ident("repere"), (0, 0), unit)
coin = Point(origine.frame, (4, 0), unit)
arrivee = Point(origine.frame, (4, 4), unit)
parcours = plan_route(
    origine, [MoveTo(coin), WaitFor(clock.duration(2)), MoveTo(arrivee)],
    clock.instant(10), DurationRule(clock.duration(4)),
)
assert parcours.duration == clock.duration(10)
assert parcours.finish == clock.instant(20)
assert parcours.sample(clock.instant(12)).position.coordinates == (Fraction(2), Fraction(0))
attente = parcours.sample(clock.instant(15))
assert (attente.position, attente.status, attente.step_index) == (coin, "waiting", 1)
assert (attente.progress, attente.step_progress) == (Fraction(1, 2), Fraction(1, 2))
assert parcours.sample(clock.instant(16)).step_index == 2
assert parcours.sample(clock.instant(18)).position.coordinates == (Fraction(4), Fraction(2))
assert parcours.sample(clock.instant(20)).position == arrivee
assert parcours.sample(clock.instant(20)).status == "arrived"
```

## 2. Lire le parcours à une date

Le plan expose `origin`, `steps`, `start` et `rule`, puis les valeurs dérivées `segments`, `destination`, `duration` et `finish`. `segments` est un tuple de `MovePlan`, comprenant les attentes comme segments immobiles. Les dates de fin et l'index de recherche sont calculés une fois à la construction.

`sample(at)` retourne une vue `RouteSample` :

| Champ | Sens |
| --- | --- |
| `at` | Date demandée, dans la même horloge |
| `position` | Position prévue à cette date |
| `progress` | Fraction du **temps total** écoulé ; une attente la fait augmenter |
| `status` | `pending`, `moving`, `waiting` ou `arrived` |
| `step_index` | Index de l'étape active à partir de zéro, ou `None` avant/après le parcours |
| `step_progress` | Fraction du temps de l'étape active, ou `None` avant/après le parcours |

Avant le départ, la position reste l'origine et la progression vaut zéro. À la fin ou après, elle reste la destination et la progression vaut un. Pendant une étape immobile, le statut est `waiting`, y compris si cette étape est un `MoveTo` vers le point courant avec une durée positive.

Une frontière appartient à l'étape suivante de durée positive. Les étapes de durée nulle sont franchies à cette frontière sans déplacement instantané : C04c.1 refuse toujours un segment non nul sur zéro tic. Un parcours vide ou composé uniquement d'étapes nulles est arrivé dès son départ.

La progression est temporelle, pas une mesure de distance parcourue ou de travail effectué. Une vue `arrived` décrit le calcul à une date ; elle ne prouve pas qu'un objet a effectivement exécuté le parcours.

### Exemple autonome : règle partagée et réglage d'une étape

```python
from fractions import Fraction

from noyau.contracts import StableId
from noyau.locomotion import DurationRule, SpeedRule
from noyau.routes import MoveTo, WaitFor, plan_route
from noyau.spatial import Point
from noyau.temporal import Clock
from noyau.values import Unit


def ident(value):
    return StableId("exemple", value)


metre = Unit(ident("metre"), ident("longueur"))
clock = Clock(ident("horloge"), ident("epoque"), Fraction(1, 2))
origine = Point(ident("repere"), (0, 0), metre)
a = Point(origine.frame, (3, 0), metre)
b = Point(origine.frame, (3, 4), metre)
c = Point(origine.frame, (3, 6), metre)
regle_commune = SpeedRule(clock, 2)
etapes = [MoveTo(a), WaitFor(clock.duration(1)),
          MoveTo(b, DurationRule(clock.duration(2))), MoveTo(c)]
parcours = plan_route(origine, etapes, clock.instant(0), regle_commune)
etapes.clear()  # La liste de l'appelant ne devient pas l'état du parcours.
assert len(parcours.steps) == 4
assert tuple(segment.duration.ticks for segment in parcours.segments) == (3, 1, 2, 2)
assert parcours.finish == clock.instant(8)
assert parcours.sample(clock.instant(3)).status == "waiting"
assert parcours.sample(clock.instant(5)).position.coordinates == (Fraction(3), Fraction(2))
assert parcours.sample(clock.instant(7)).position.coordinates == (Fraction(3), Fraction(5))
assert parcours.rule is regle_commune
```

## 3. Consultation directe et budget explicite

Une consultation cherche l'étape active dans les dates de fin ordonnées, puis évalue seulement ce segment. Elle ne rejoue pas les tics ni les étapes déjà terminées et ne conserve pas un historique des consultations. Les dates peuvent être interrogées dans un ordre quelconque. Les caches de bornes restent réutilisés tant que la définition immuable du parcours est la même.

Le nombre d'étapes est vérifié avant leur préparation. Si `len(steps)` dépasse `max_steps`, la construction échoue avec `route_budget_exceeded`. Elle ne renvoie ni un préfixe de parcours ni une arrivée artificielle. Un budget nul permet un parcours vide ; il ne rend pas un parcours non vide achevé. Ce budget limite une définition fournie, sans prétendre borner à lui seul tous les temps CPU.

Les règles de C04c.1 restent applicables : un seul repère, le même nombre de coordonnées et exactement la même définition d’unité, des tics bornés et une horloge commune. Les définitions complètes d'horloge portées par les règles de vitesse effectivement utilisées doivent être cohérentes. Partager un identifiant ne permet pas de déclarer simultanément deux durées différentes pour le même tic. Les conversions d'unité ou d'horloge restent à effectuer explicitement par l'hôte.

Une position intermédiaire hors du profil rationnel portable est refusée avec `unrepresentable_position`, sans arrondi implicite. La construction reste atomique au sens local : une étape invalide ne laisse aucun parcours partiellement retourné et ne modifie aucun état du jeu.

### Exemple autonome : bornes, étapes nulles et budget

```python
from fractions import Fraction

from noyau.contracts import ContractError, StableId
from noyau.locomotion import DurationRule
from noyau.routes import MoveTo, WaitFor, plan_route
from noyau.spatial import Point
from noyau.temporal import Clock
from noyau.values import Unit


def ident(value):
    return StableId("exemple", value)


unit = Unit(ident("unite"), ident("distance"))
clock = Clock(ident("horloge"), ident("epoque"))
origine = Point(ident("repere"), (0, 0), unit)
coin = Point(origine.frame, (2, 0), unit)
arrivee = Point(origine.frame, (2, 2), unit)
etapes = [WaitFor(clock.duration(0)), MoveTo(origine, DurationRule(clock.duration(0))),
          MoveTo(coin), WaitFor(clock.duration(0)), MoveTo(arrivee)]
parcours = plan_route(origine, etapes, clock.instant(3), DurationRule(clock.duration(2)))
assert parcours.sample(clock.instant(3)).step_index == 2
assert parcours.sample(clock.instant(5)).step_index == 4
lecture = parcours.sample(clock.instant(6))
assert lecture.position.coordinates == (Fraction(2), Fraction(1))
for tic in (7, 4, 3, 5, 2, 6, 9):
    parcours.sample(clock.instant(tic))
assert parcours.sample(clock.instant(6)) == lecture
assert parcours.sample(clock.instant(2)).step_index is None
assert parcours.sample(clock.instant(7)).step_progress is None
vide = plan_route(origine, [], clock.instant(3), max_steps=0)
assert vide.sample(clock.instant(3)).status == "arrived"
try:
    plan_route(origine, etapes, clock.instant(3), DurationRule(clock.duration(2)), max_steps=2)
except ContractError as error:
    assert error.code == "route_budget_exceeded"
else:
    raise AssertionError("Le budget ne doit pas transformer un parcours incomplet en arrivée")
```

## 4. Sauvegarder seulement quand le jeu en a besoin

**Construire et consulter ce parcours n'impose aucune sauvegarde.** Il n'a pas d'identité d'action, de reçu, de file d'événements ou de journal. Le jeu peut l'utiliser temporairement, le remplacer ou le recalculer depuis ses propres données. Il ne faut pas sauvegarder les positions de toutes les images pour pouvoir retrouver une position prévue.

L'export `to_wire()` est explicite. Le schéma fermé `noyau.route_plan`, version 1, conserve uniquement `origin`, `start`, `rule` et `steps`, avec les champs `schema` et `version`. Une étape de déplacement contient `kind: "move"`, `destination` et `rule` ; une attente contient `kind: "wait"` et `duration`. Une règle absente est `null`. Les formats des points, dates et règles restent ceux des briques utilisées.

Les segments préparés, les bornes, la fin, les échantillons et le budget de l'hôte ne sont pas exportés. `RoutePlan.from_wire(value, *, max_steps=256)` reconstruit ces données dérivées avec le budget choisi au chargement. Le fichier ne décide pas combien d'étapes son lecteur doit accepter.

Le budget JSON global n'est contrôlé qu'à l'export/import du parcours complet. Une définition utilisable en mémoire peut dépasser cette limite : son export échoue alors explicitement, sans invalider les consultations. Chaque `MovePlan` préparé conserve toutefois la validation de son petit enregistrement C04c.1 ; cette tranche ne supprime pas ce coût existant. L'export est un échange de définition en mémoire, sans écriture de fichier ni stockage durable.

### Exemple autonome : exporter les entrées et reconstruire les résultats

```python
from fractions import Fraction

from noyau import codec
from noyau.contracts import StableId
from noyau.locomotion import SpeedRule
from noyau.routes import MoveTo, RoutePlan, WaitFor, plan_route
from noyau.spatial import Point
from noyau.temporal import Clock
from noyau.values import Unit


def ident(value):
    return StableId("exemple", value)


metre = Unit(ident("metre"), ident("longueur"))
clock = Clock(ident("horloge"), ident("epoque"), Fraction(1, 4))
origine = Point(ident("repere"), (0, 0, 1), metre)
a = Point(origine.frame, (2, 0, 1), metre)
b = Point(origine.frame, (2, 2, 1), metre)
parcours = plan_route(origine, [MoveTo(a), WaitFor(clock.duration(2)), MoveTo(b)],
                      clock.instant(2), SpeedRule(clock, 2))
record = parcours.to_wire()
assert set(record) == {"schema", "version", "origin", "start", "rule", "steps"}
texte = codec.dumps(record)
repris = RoutePlan.from_wire(codec.loads(texte), max_steps=8)
assert repris.finish == clock.instant(12)
assert repris.sample(clock.instant(7)).status == "waiting"
assert repris.sample(clock.instant(10)).position.coordinates == (Fraction(2), Fraction(1), Fraction(1))
assert repris.sample(clock.instant(10)) == parcours.sample(clock.instant(10))
assert codec.dumps(repris.to_wire()) == texte
```

## 5. Intégration progressive et limites

Cette brique fournit une définition et un calcul de position. Une application peut commencer par comparer le parcours à son fournisseur existant, puis garder ses commandes et son propriétaire de pose pendant qu'elle remplace seulement ce calcul. Le rendu peut consulter le résultat sans décider de la vitesse de simulation.

La conservation dépend du jeu : un trajet prévu mais sans effet engagé peut être abandonné et recalculé après chargement ; des effets déjà publiés doivent rester cohérents avec l'état repris. Un déplacement payé, une réservation retenue ou un événement qui doit encore être livré demande une politique de conservation ou d'annulation adaptée. Ce sont des choix d'intégration, sans obligation d'historique exhaustif ni de persistance identique pour toutes les familles. Voir [F15](families/F15-persistance.md) et le [guide d'intégration](INTEGRATION_PROGRESSIVE.md).

[C04c.3 : exécution et interruptions](C04C3_EXECUTION_ET_INTERRUPTION.md) relie maintenant progression et position autoritaire dans un propriétaire facultatif, avec une reprise adaptée au profil retenu. Les consultations pures de C04c.2 restent autonomes. **C04c.4** raccordera ensuite le contrôle facultatif des portions réellement parcourues. Une consultation actuelle ne détecte pas les obstacles entre deux dates ; elle ne recherche pas de chemin et ne réserve aucun passage. Accélération prescrite, rotations, foule, fatigue et couplage aux forces gardent leurs propres contrats.

La construction prépare une fois chaque étape ; les lectures réutilisent ces segments et leur index temporel. Les exports et reprises parcourent leur définition. Le coût numérique dépend du profil exact et du nombre d'étapes ; aucune cadence Chromebook ou qualification ARM64 ne découle du seul comportement fonctionnel. Les preuves sont séparées dans les [tests du contrat](../tests/test_routes.py), les [vecteurs de référence](../tests/fixtures/c04c2-vectors.json) et le [banc CPU](../benchmarks/c04c2_routes.py).
