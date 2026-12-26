# C04c.4 — Admission spatiale des parcours datés

API expérimentale introduite en 0.1.0a19. Le profil facultatif `prescribed-route/block/v1` relie [C04c.3](C04C3_EXECUTION_ET_INTERRUPTION.md) au contrôle continu de [C02d](C02D_INTERACTIONS_ET_MOUVEMENT.md). Il vérifie les portions réellement parcourues, pas la corde entre deux positions consultées. Un refus ne publie ni pose, ni progression, ni date, ni préfixe de parcours.

## Utilisation

Le module [route_admission.py](../noyau/route_admission.py) ne charge ni rendu, ni mécanique, ni agents. L'application crée un `RouteExecution`, un `InteractionWorld` et rattache un occupant par son identité. `SpatialRouteExecution` copie le contrôleur fourni : le contrôleur original ne devient pas un second écrivain de cette composition. La position exacte du contrôleur interne fait autorité ; l'occupation est sa projection dérivée. L'hôte doit sérialiser les appels.

```python
from fractions import Fraction

from noyau.contracts import StableId
from noyau.interactions import InteractionWorld
from noyau.locomotion import DurationRule
from noyau.occupancy import Bounds, OccupancyIndex, Occupant
from noyau.route_admission import SpatialRouteExecution
from noyau.route_execution import RouteExecution
from noyau.routes import MoveTo, WaitFor
from noyau.spatial import Point
from noyau.temporal import Clock
from noyau.values import Unit

def ident(value):
    return StableId("exemple", value)

metre = Unit(ident("metre"), ident("length"))
clock = Clock(ident("clock"), ident("epoch"), Fraction(1, 120))
frame = ident("coordinates")
def point(x, y=0):
    return Point(frame, (x, y), metre)

index = OccupancyIndex(Bounds((-10, -10, -10), (20, 20, 20)))
index = index.with_occupant(Occupant("mobile", (Bounds.from_size((1, 1, 1)),)))
index = index.with_occupant(Occupant("mur", (Bounds((4, 0, 0), (4.125, 1, 1)),)))
execution = SpatialRouteExecution(RouteExecution(clock, point(0)),
                                  InteractionWorld(index), "mobile", metre=metre)
assert execution.start([MoveTo(point(8))], DurationRule(clock.duration(120))).accepted
before = execution.state
blocked = execution.advance(clock.instant(120))
assert not blocked.accepted and blocked.reason == "blocked_contact"
assert execution.state is before

# L'hôte modifie explicitement le monde à la frontière actuelle.
execution.set_world(execution.state.world.without("mur"))
assert execution.advance(clock.instant(120)).accepted
assert execution.state.position == point(8)
assert execution.state.world.index.get("mobile").parts[0].lower == (8, 0, 0)
```

Les méthodes `prepare_start`, `prepare_advance`, `prepare_pause`, `prepare_resume`, `prepare_stop`, `prepare_replace` reprennent les paramètres de C04c.3, avec `expected_revision` pour la révision de la composition, `max_pair_tests` et `max_portions` facultatifs. Elles retournent un plan sans mutation. `commit(plan)` accepte uniquement un plan local encore courant et accepté ; la répétition du même plan reste sans effet tant que son résultat est courant. Les raccourcis sans préfixe retournent **le plan**, et engagent seulement s'il est accepté. Les diagnostics sont accessibles dans `reason`, `checks`, `pair_tests`. Une valeur d'entrée invalide ou un calcul non représentable peut lever une erreur avant publication. Aucun reçu durable ni journal n'est imposé.

`state.execution` expose le temps et la progression C04c.3 ; `state.world` expose le monde cohérent ; `state.position` est une lecture de la position de l'exécution. La révision de la composition est locale et inclut les changements de monde. Elle est distincte de celle du contrôleur temporel.

## Convention métrique et calcul

L'application déclare explicitement le même objet Unit comme mètre et l'association du Point initial avec la forme métrique initiale de l'occupant. Le point peut être un ancrage arbitraire, pas nécessairement un coin de la boîte. Le repère du Point est mis en correspondance avec celui de l'index, sans rotation ni changement implicite d'échelle. En 2D le déplacement est XY et l'épaisseur Z de la forme est conservée. Les routes de 3D peuvent déplacer les trois axes.

`SpatialAnchor` conserve cette forme et ce point de référence. Une position rationnelle donne la translation exacte des bornes binaires de référence. Le noyau continu C02d est réutilisé : collecte de candidats par enveloppe arrondie vers l'extérieur, tests affines stricts sur fractions, tolérance déclarée par l'index. Le volume publié est une enceinte flottante arrondie vers l'extérieur à partir de la référence, jamais le cumul de petits déplacements arrondis. Chaque extrémité effectivement contrôlée est également vérifiée comme forme publiée. La projection peut être plus large de quelques ULP près des seuils numériques : une situation limite peut être refusée conservativement, et une subdivision différente peut ajouter un contrôle d'extrémité. Une translation trop petite pour changer cette enceinte conserve néanmoins sa position exacte. Une géométrie non représentable est refusée par erreur avant publication. Ce profil ne prétend pas à l'équivalence de toutes les décisions à la frontière des tolérances.

Le contrôle utilise les segments du parcours antérieur, même quand une commande future arrête ou remplace ce parcours. Les portions portent leurs dates réelles, avec temps de pause exclu et arrivée plafonnée à sa date réelle. Les attentes ne déclenchent pas de contrôle spatial : elles ne constituent pas une preuve de dégagement stationnaire. Les étapes de durée nulle sont ignorées. Une trajectoire à deux segments qui revient à son origine doit tout de même contrôler les deux segments.

Tous les obstacles sont stationnaires pendant la préparation. Le profil respecte `can_move`, mais ne déclenche jamais une poussée, une pénétration ou un remplacement implicite, même si les capacités C02d sont activées. Le contact sans pénétration est permis selon le modèle C02d. Une collision, une région inconnue ou un budget insuffisant refusent tout le pas. L'hôte peut modifier les obstacles via `set_world` à la date courante, ce qui invalide les préparations existantes ; la forme de l'acteur doit rester exactement cohérente avec l'ancre. Un acteur absent au rattachement (`unknown_actor`) ou supprimé par un changement du monde (`pose_mismatch`) est refusé explicitement. Cette opération peut introduire un obstacle dans une position occupée : elle ne certifie pas un dégagement stationnaire ; la prochaine translation contrôlée vérifie le nouveau monde. Pour abandonner une consigne bloquée, l'hôte peut arrêter à la date courante validée, puis faire avancer le contrôleur immobile. Il ne faut pas traiter une date demandée mais refusée comme une date effectivement atteinte.

## Coût et conservation

L'index de fin des segments permet de commencer directement à l'étape atteinte. Le coût porte sur les portions traversées et les candidats géométriques, jamais sur le nombre de tics ou de cellules couvertes. Le budget des paires est partagé entre la phase large, la phase continue et les contrôles d'extrémité. Le budget des portions borne les intervalles positifs traversés, y compris les attentes. Un budget épuisé ne prouve pas l'absence d'obstacle.

Puisque seul le mobile change dans ce profil, les portions interrogent toutes le même index en excluant son identité ; seule la forme finale est inscrite dans le nouvel index. Les autres occupants et leurs couvertures sont réutilisés. Les dictionnaires de références peuvent encore être copiés. Les rapports du plan sont temporaires si le client les abandonne. Aucun débit sur Chromebook n'est annoncé.

La sauvegarde reste facultative. `detached_execution()` produit une copie indépendante à exporter avec [C04c.3](C04C3_EXECUTION_ET_INTERRUPTION.md). Pour reprendre exactement cette composition, le jeu conserve aussi son monde et l'ancre d'origine (Point et Occupant de référence) dans son propre format. Il restaure le contrôleur puis crée un nouveau SpatialRouteExecution en fournissant `anchor=`; la projection doit correspondre à l'occupant effectivement restauré. Sans ancre fournie, le rattachement crée explicitement une nouvelle référence à partir de l'état courant. Il ne valide pas une ancienne trajectoire non conservée. Aucun format mondial de sauvegarde supplémentaire n'est imposé.

## Frontière

Pas de recherche de chemin, réponse dynamique à l'impact, collision continue entre plusieurs mobiles simultanés, intégration graphique ou commande automatique de l'horloge globale. Le profil bloquant ne choisit pas un préfixe jusqu'au premier impact. Les autres modèles d'interaction peuvent être développés séparément. Les tests de conformité sont dans [test_route_admission.py](../tests/test_route_admission.py).

## Vérifications

Les [tests de composition](../tests/test_route_admission.py) couvrent notamment les obstacles minces, les coins, les attentes, les budgets, la reprise, le changement de monde, l’ancre et un saut d’un milliard de tics sans boucle par tic. Un [oracle indépendant](../tests/test_route_admission_oracle.py) évalue les recouvrements sur les intervalles définis par les temps critiques, pour des scènes 2D et 3D à coordonnées dyadiques ; il confronte aussi les avances denses aux avances globales. Ces scènes n’exigent aucun rendu ni sauvegarde. Le [reçu](../receipts/c04c4-2026-12-26.json) distingue la première CI effectivement réussie de la validation du dernier commit via la PR. Le test natif existant reste un contrôle de non-régression, pas une preuve d’intégration de C04c.4 dans Tk.
