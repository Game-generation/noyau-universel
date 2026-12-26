# C04c.3 — Exécution et interruption d’un parcours

**API expérimentale introduite en `0.1.0a18` — 26 décembre 2026.** Un contrôleur peut maintenant démarrer un parcours fourni, avancer à une date choisie, se mettre en pause, reprendre, s’arrêter ou recevoir une autre consigne. Il publie la position et la progression dans un même état immuable. Le fonctionnement courant ne demande ni journal, ni sauvegarde, ni propriétaire C01 complet.

Le module [`noyau.route_execution`](../noyau/route_execution.py) utilise les étapes et règles de [C04c.2](C04C2_PARCOURS_ET_ATTENTES.md). L’adaptateur [`noyau.route_execution_state`](../noyau/route_execution_state.py) ajoute un export facultatif. Le contrôle facultatif des obstacles est fourni séparément par [C04c.4](C04C4_ADMISSION_SPATIALE.md) ; les forces, la recherche de chemin et le rendu restent des capacités séparées.

## 1. Une position autoritaire et trois notions de temps

`RouteExecution(clock, position, *, now=None, max_steps=256)` crée un contrôleur au repos, en mode `idle`, avec une révision nulle. Sans `now`, la date initiale est le tic zéro de l’horloge fournie. `clock` et `max_steps` sont consultables sans pouvoir être remplacés. Le budget d’étapes est celui de C04c.2 : de 0 à 16 384, avec 256 par défaut.

`controller.state` retourne l’état courant sans avancer le temps. La lecture par une interface ou un rendu reste passive. Les commandes datées sont monotones ; revenir avant la date courante est refusé. Une même horloge conserve sa définition complète, y compris le quantum en secondes lorsqu’une règle de vitesse l’utilise.

| Champ de l’état | Sens |
| --- | --- |
| `now` | Date logique effectivement publiée par le contrôleur |
| `position` | Position courante qui fait autorité pour ce contrôleur |
| `mode` | `idle`, `running`, `paused`, `arrived` ou `stopped` |
| `revision` | Révision de l’état ; une publication qui change l’état l’incrémente |
| `route` | Parcours initial immuable pendant l’exécution ou la pause, sinon `None` |
| `elapsed` | Durée du parcours déjà consommée ; reste fixe en pause, sinon `None` hors parcours actif |
| `progress` | Fraction du temps total du parcours consommé ; `1` à l’arrivée, `None` en `idle` ou `stopped` |
| `phase` | `moving` ou `waiting` pendant un parcours actif ; `arrived` à l’arrivée ; sinon `None` |
| `arrived_at` | Date réelle de fin du parcours arrivé ; sinon `None` |

La date courante, le temps consommé dans le parcours et la date d’arrivée répondent donc à des questions différentes. Une pause peut laisser `now` avancer sans modifier `elapsed`. Une avance tardive peut publier `now=25` alors que le mobile est arrivé au tic 20. Une attente prévue par `WaitFor` consomme du temps de parcours ; une pause ne le consomme pas, même au milieu de cette attente.

Le contrôleur conserve seulement les faits courants. À l’arrivée, il libère sa référence au parcours et à ses index, garde la position finale, `progress=1` et `arrived_at`. À l’arrêt volontaire, il garde la position atteinte et abandonne la consigne ; aucune progression d’un parcours abandonné n’est annoncée.

### Exemple autonome : avancer, attendre et constater une arrivée antérieure

```python
from fractions import Fraction

from noyau.contracts import StableId
from noyau.locomotion import DurationRule
from noyau.route_execution import RouteExecution
from noyau.routes import MoveTo, WaitFor
from noyau.spatial import Point
from noyau.temporal import Clock
from noyau.values import Unit


def ident(value):
    return StableId("exemple", value)


unit = Unit(ident("unite-carte"), ident("distance"))
clock = Clock(ident("horloge"), ident("epoque"))
origine = Point(ident("repere"), (0, 0), unit)
coin = Point(origine.frame, (4, 0), unit)
destination = Point(origine.frame, (4, 4), unit)
execution = RouteExecution(clock, origine, now=clock.instant(10))
execution.start(
    [MoveTo(coin), WaitFor(clock.duration(2)), MoveTo(destination)],
    DurationRule(clock.duration(4)),
)
lecture = execution.state
assert execution.state is lecture  # Lire ne fait pas avancer.
execution.advance(clock.instant(15))
assert execution.state.position == coin
assert (execution.state.mode, execution.state.phase) == ("running", "waiting")
assert execution.state.elapsed == clock.duration(5)
assert execution.state.progress == Fraction(1, 2)
execution.advance(clock.instant(25))
assert execution.state.position == destination
assert execution.state.now == clock.instant(25)
assert execution.state.arrived_at == clock.instant(20)
assert (execution.state.mode, execution.state.progress) == ("arrived", Fraction(1))
assert execution.state.route is None and execution.state.elapsed is None
```

## 2. Commandes et pause sans reconstruction du parcours

Les raccourcis ci-dessous préparent puis engagent une opération. Ils retournent l’état publié. Le paramètre `at` omis désigne la date courante ; seul `advance` demande une date obligatoire. Toutes ces méthodes acceptent aussi `expected_revision=None`.

| Commande | Effet |
| --- | --- |
| `start(steps, rule=None, *, at=None)` | Construit un parcours depuis la position atteinte ; refuse si un parcours reste actif à cette date |
| `advance(at)` | Avance le contrôleur à la date demandée ; progresse uniquement en mode `running` |
| `pause(*, at=None)` | Avance jusqu’à la date puis suspend le parcours encore actif |
| `resume(*, at=None)` | Reprend un parcours suspendu depuis son temps consommé ; refuse en `idle` ou `stopped` |
| `stop(*, at=None)` | Avance jusqu’à la date puis abandonne un parcours encore actif |
| `replace(steps, rule=None, *, at=None)` | Remplace la consigne depuis la position atteinte, dans n’importe quel mode ; conserve la pause si elle était active |

`start` et `replace` reçoivent une liste ou un tuple de `MoveTo` et `WaitFor`, avec une règle commune facultative. Le contrôleur construit le `RoutePlan` et le garde tant qu’il est actif. Une reprise conserve ce même parcours et ses index ; elle ne redéfinit pas les dates de chaque segment. La consultation se fait à partir du temps consommé, rapporté au départ du parcours initial.

Suspendre ou arrêter après une arrivée conserve le mode `arrived` et sa date réelle. Reprendre un parcours déjà en marche ou arrivé ne fait qu’avancer la date si nécessaire. Un parcours de durée nulle arrive immédiatement, même lorsqu’il remplace une consigne suspendue. La fin projetée doit tenir dans les tics INT64 admis lors du départ ou de la reprise.

### Exemple autonome : suspendre au milieu d’une attente

```python
from fractions import Fraction

from noyau.contracts import StableId
from noyau.locomotion import DurationRule
from noyau.route_execution import RouteExecution
from noyau.routes import MoveTo, WaitFor
from noyau.spatial import Point
from noyau.temporal import Clock
from noyau.values import Unit


def ident(value):
    return StableId("exemple", value)


unit = Unit(ident("unite"), ident("distance"))
clock = Clock(ident("horloge"), ident("epoque"))
origine = Point(ident("repere"), (0, 0), unit)
coin = Point(origine.frame, (4, 0), unit)
destination = Point(origine.frame, (4, 4), unit)
execution = RouteExecution(clock, origine)
execution.start(
    [MoveTo(coin), WaitFor(clock.duration(4)), MoveTo(destination)],
    DurationRule(clock.duration(4)),
)
parcours_initial = execution.state.route
execution.pause(at=clock.instant(6))
assert (execution.state.mode, execution.state.phase) == ("paused", "waiting")
assert execution.state.elapsed == clock.duration(6)
execution.advance(clock.instant(20))
assert execution.state.position == coin
assert execution.state.elapsed == clock.duration(6)
execution.resume()
assert execution.state.route is parcours_initial
execution.advance(clock.instant(21))
assert execution.state.phase == "waiting"
execution.advance(clock.instant(24))
assert execution.state.position.coordinates == (Fraction(4), Fraction(2))
execution.advance(clock.instant(30))
assert execution.state.arrived_at == clock.instant(26)
assert execution.state.position == destination
```

## 3. Préparer une consigne puis publier un seul état

Les variantes `prepare_advance`, `prepare_start`, `prepare_replace`, `prepare_pause`, `prepare_resume` et `prepare_stop` acceptent les mêmes arguments que les raccourcis. Elles retournent un `ExecutionPlan` avec `before`, `after` et `operation`. La préparation ne modifie pas le contrôleur. `commit(plan)` publie son état complet si le plan appartient à cette instance et si son état source est encore courant.

Une commande datée prépare d’abord l’avance, puis sa transition. Si la construction du nouveau parcours, une position intermédiaire ou une autre validation échoue, **rien n’est publié, pas même l’avance préparée**. Un budget insuffisant ou une position hors du profil numérique ne laisse donc pas une nouvelle date accompagnée d’une ancienne consigne partiellement modifiée.

Un plan préparé devient périmé après une autre mutation. Réengager exactement le même objet plan est sans effet tant que son état `after` est encore courant ; après une nouvelle mutation, ce plan est refusé. Un plan préparé par une autre instance est également refusé. `expected_revision` permet en complément de refuser une décision extérieure fondée sur une ancienne lecture, avant sa préparation.

Ces garanties sont locales. Recréer une demande équivalente crée une nouvelle demande. Aucun historique de commandes, reçu illimité ou mécanisme de déduplication réseau n’est implicite. L’hôte sérialise les appels ; ce contrat ne fournit pas de verrou pour plusieurs fils d’exécution.

Les refus utilisent `ContractError`, avec un code exploitable par l’hôte :

| Code | Situation |
| --- | --- |
| `time_reversal` | La date demandée précède `state.now` |
| `revision_conflict` | La révision attendue n’est plus courante |
| `already_active` | `start` rencontre un parcours encore actif à la date demandée ; utiliser un remplacement explicite si c’est l’intention |
| `invalid_transition` | Une reprise est demandée en mode `idle` ou `stopped`, sans parcours à reprendre |
| `stale_plan` | Ni l’état source ni le résultat du plan n’est encore l’état courant |
| `foreign_plan` | Le plan appartient à une autre instance ; c’est aussi le cas d’un ancien plan présenté à un contrôleur restauré |

Les erreurs de budget, d’horloge, d’unité et de représentation des positions restent celles des briques utilisées. Elles ne publient aucun état partiel.

### Exemple autonome : remplacer une consigne et refuser une préparation périmée

```python
from fractions import Fraction

from noyau.contracts import ContractError, StableId
from noyau.locomotion import DurationRule
from noyau.route_execution import RouteExecution
from noyau.routes import MoveTo
from noyau.spatial import Point
from noyau.temporal import Clock
from noyau.values import Unit


def ident(value):
    return StableId("exemple", value)


unit = Unit(ident("unite"), ident("distance"))
clock = Clock(ident("horloge"), ident("epoque"))
origine = Point(ident("repere"), (0, 0), unit)
execution = RouteExecution(clock, origine)
execution.start([MoveTo(Point(origine.frame, (8, 0), unit))],
                DurationRule(clock.duration(4)))
nouvelle_destination = Point(origine.frame, (4, 6), unit)
regle = DurationRule(clock.duration(6))
ancien = execution.prepare_replace(
    [MoveTo(nouvelle_destination)], regle, at=clock.instant(2),
    expected_revision=execution.state.revision,
)
assert execution.state.now == clock.instant(0)
assert ancien.after.position.coordinates == (Fraction(4), Fraction(0))
execution.advance(clock.instant(1))
courant = execution.state
try:
    execution.commit(ancien)
except ContractError as error:
    assert error.code == "stale_plan"
else:
    raise AssertionError("Une préparation périmée ne doit pas être publiée")
assert execution.state is courant
nouveau = execution.prepare_replace(
    [MoveTo(nouvelle_destination)], regle, at=clock.instant(2),
    expected_revision=courant.revision,
)
assert execution.state is courant
execution.commit(nouveau)
publie = execution.state
assert publie.position.coordinates == (Fraction(4), Fraction(0))
assert publie.route.origin == publie.position
execution.commit(nouveau)
assert execution.state is publie  # Même plan, même résultat encore courant.
execution.advance(clock.instant(5))
assert execution.state.position.coordinates == (Fraction(4), Fraction(3))
execution.stop(at=clock.instant(6))
assert execution.state.position.coordinates == (Fraction(4), Fraction(4))
assert execution.state.mode == "stopped"
assert execution.state.route is None and execution.state.progress is None
```

## 4. Choisir ce que le jeu conserve

La conservation est indépendante de l’exécution. Un jeu peut garder le contrôleur seulement en mémoire, retenir une position pour son prochain chargement, reconstruire une intention depuis ses propres données ou exporter un point de reprise de cette exécution.

| Choix du jeu | Données conservées | Conséquence au chargement |
| --- | --- | --- |
| Exécution temporaire | Aucune donnée durable | L’application choisit un nouvel état initial |
| Position atteinte, intention abandonnée | Position, date et définition d’horloge disponible chez l’hôte | Nouveau contrôleur `idle` ; aucun parcours à reprendre |
| Reprise de l’exécution locale | `export_execution(controller)` | Même position, mode et temps de parcours consommé, avec nouvelle instance locale |

L’export utilise le schéma fermé `noyau.route_execution`, version 1 : `clock`, `now`, `revision`, `mode`, `position`, `route`, `elapsed` et `arrived_at`, avec `schema` et `version`. Les trois derniers champs sont `null` lorsqu’ils ne sont pas pertinents pour le mode. Le parcours actif est conservé par sa définition C04c.2. Progression, phase, segments, index, plans préparés, historique et budget local ne sont pas exportés.

`restore_execution(value, *, max_steps=256)` reconstruit les données dérivées et vérifie leur cohérence avec la position et le temps consommé. Le lecteur choisit son budget ; le fichier ne l’augmente pas. La nouvelle instance a sa propre identité locale : les plans préparés avant restauration ne sont pas réutilisables.

Un export dépassant le budget du codec échoue sans arrêter l’exécution en mémoire. L’adaptateur échange un enregistrement ; il n’écrit pas de fichier et ne garantit pas sa durabilité. Il ne restaure ni une scène graphique, ni un stock, ni les effets d’une autre famille. Abandonner l’intention de déplacement n’autorise pas à recréer une ressource déjà consommée ou à perdre un engagement que le jeu conserve ailleurs.

### Exemple autonome : reprendre exactement ou ne garder que la position

```python
from fractions import Fraction

from noyau import codec
from noyau.contracts import StableId
from noyau.locomotion import DurationRule
from noyau.route_execution import RouteExecution
from noyau.route_execution_state import export_execution, restore_execution
from noyau.routes import MoveTo
from noyau.spatial import Point
from noyau.temporal import Clock
from noyau.values import Unit


def ident(value):
    return StableId("exemple", value)


unit = Unit(ident("unite"), ident("distance"))
clock = Clock(ident("horloge"), ident("epoque"))
origine = Point(ident("repere"), (0, 0), unit)
destination = Point(origine.frame, (8, 0), unit)
execution = RouteExecution(clock, origine)
execution.start([MoveTo(destination)], DurationRule(clock.duration(8)))
execution.pause(at=clock.instant(3))
avant_export = execution.state
wire = export_execution(execution)
reprise = restore_execution(codec.loads(codec.dumps(wire)))
assert execution.state is avant_export
assert reprise.state.mode == "paused"
assert reprise.state.position.coordinates == (Fraction(3), Fraction(0))
assert reprise.state.elapsed == clock.duration(3)
assert reprise.state.revision == execution.state.revision
reprise.resume(at=clock.instant(10))
reprise.advance(clock.instant(20))
assert reprise.state.position == destination
assert reprise.state.arrived_at == clock.instant(15)

# Autre politique : conserver la position et abandonner l'ancienne intention.
sans_consigne = RouteExecution(clock, avant_export.position, now=avant_export.now)
assert sans_consigne.state.position == avant_export.position
assert sans_consigne.state.mode == "idle"
assert sans_consigne.state.route is None
assert execution.state is avant_export  # Ces deux choix ne modifient pas l'original.
```

## 5. Raccorder cette brique à un jeu

Il faut choisir l’autorité de position avant d’activer l’exécution. Si `RouteExecution` tient cette position, la scène et le rendu en lisent une projection. Une image ne déclenche pas automatiquement un `advance` : l’hôte choisit les dates de simulation, indépendamment de la cadence de dessin.

Si le jeu possède déjà la position autoritaire, il peut continuer d’utiliser seulement les calculs purs C04c.1–2. Pour intégrer le contrôleur, il faut établir un adaptateur qui publie les faits couplés dans une même frontière d’engagement. Copier successivement une position dans le contrôleur puis dans un propriétaire de scène indépendant n’est pas une transaction commune. Les plans préparés permettent d’inspecter une proposition et de détecter sa péremption locale ; ils n’étendent pas l’atomicité à un autre propriétaire. Voir [l’intégration progressive](INTEGRATION_PROGRESSIVE.md).

L’avance utilise le parcours et ses bornes déjà préparés, sans rejouer les tics ou reconstruire les étapes à chaque reprise. Lire un état ne calcule aucun nouvel échantillon. Un hôte qui conserve d’anciens états ou plans peut maintenir leurs parcours en mémoire : la libération à l’arrivée ou à l’arrêt concerne les références de l’état courant. Le fonctionnement courant n’exporte pas globalement le contrôleur ; la validation locale des petits segments C04c.1 reste celle du lot précédent. Aucun résultat de performance sur Chromebook, ARM64 ou dans un autre langage n’est déduit de ces choix.

**C04c.4 fournit un adaptateur facultatif** pour contrôler les portions réellement parcourues avec le profil bloquant C02d, en conservant l’unique position et une publication cohérente en cas de refus. C04c.3 ne vérifie pas qu’un passage est libre, n’évite pas une foule, ne consomme pas d’énergie et ne branche pas encore ce contrôleur dans l’atelier graphique existant.

Pour le raccord spatial facultatif, voir [C04c.4](C04C4_ADMISSION_SPATIALE.md). Le contrôleur pur conserve son contrat sans contrôle d'obstacle.
