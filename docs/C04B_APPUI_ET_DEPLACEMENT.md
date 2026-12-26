# C04b — Appui plan et déplacement mécanique contrôlé

**Profil pratique sur CPU, API Python expérimentale.** Cette composition relie le calcul de [C04a](C04A_MECANIQUE_ELEMENTAIRE.md) aux volumes et aux translations contrôlées de [C02d](C02D_INTERACTIONS_ET_MOUVEMENT.md). Elle prépare ensemble la prochaine vitesse et les déplacements admis d'un corps. Un appui plan facultatif permet une chute jusqu'au contact, puis un mouvement tangentiel.

Le module [`noyau.mechanics_motion`](../noyau/mechanics_motion.py) fonctionne sans affichage. Il propose un modèle borné et directement utilisable : un corps avancé par opération, les autres occupants figés pour cette opération, un plan horizontal immobile éventuel, sans frottement ni rebond. Il ne prétend pas résoudre une scène complète de corps en interaction.

## 1. Une composition et une seule autorité spatiale

`MechanicalWorld` associe un `InteractionWorld`, des `BodyState` C04a et un `SupportPlane` facultatif. L'occupation portée par l'instantané d'interaction reste l'unique géométrie de référence. Les états mécaniques ne dupliquent pas les positions.

| Élément | Rôle |
| --- | --- |
| `interactions` | Identités, formes, profils de mouvement et occupation de référence |
| `bodies` | Masse et vitesse des objets dotés de ce modèle mécanique |
| `support` | Condition d'appui facultative, identifiée et explicitement fournie |
| `MechanicalPlan` | Proposition complète, contrôles et réponse d'appui, avant publication |

Un occupant sans `BodyState` peut servir d'obstacle. Ajouter un `BodyState` ne transforme pas les autres objets en corps dynamiques et ne les fait pas calculer à chaque pas. Même parmi les corps déclarés, seule l'identité demandée avance. L'hôte choisit l'ordre et les échéances ; appeler successivement deux corps ne constitue pas un calcul simultané de leurs trajectoires.

Une grande pièce peut conserver une identité et une union de quelques boîtes. Le pas graphique de 0,5 m ne détermine ni sa durée d'intégration ni le nombre de calculs mécaniques.

## 2. Le plan est une condition de bord explicite

`SupportPlane(source, height, frame="world", tolerance=1e-9)` déclare un plan horizontal à la hauteur `height`, en mètres. Sa normale est dirigée selon Z positif. L'espace admissible du corps se trouve au-dessus du plan. Ce plan est **infini dans les deux directions tangentielles**.

Il ne représente pas une plateforme finie trouvée dans l'index. Le module ne lit pas une boîte pour en déduire une surface porteuse. Un plan au niveau d'une table rendrait la même hauteur porteuse partout dans ce repère ; cela ne conviendrait pas pour simuler le bord de cette table. Une plateforme finie ou mobile exige un autre fournisseur de contact.

Le plan possède une source déclarée. Sa réaction ne vient donc pas d'un obstacle inventé au moment de la chute. En revanche, ce modèle n'a ni masse, ni mouvement, ni réserve énergétique propres au support : il représente la condition de bord choisie par l'hôte.

La tolérance d'appui est indépendante de la tolérance de recouvrement C02c. Elle borne l'écart admissible au-dessus du plan pour une arrivée représentable. Le corps n'est pas autorisé à commencer sous le plan ; le motif est `initial_below_support`. Le calcul ne le téléporte pas vers une position légale.

Un changement de support est explicite avec `with_support`. Retirer le support n'efface pas un éventuel obstacle géométrique : si une boîte reste présente sous l'objet, elle demeure contrôlée par C02d. Inversement, aucun sol géométrique n'est créé lorsqu'on fournit seulement le plan.

## 3. Jusqu'à deux segments vérifiés

Le pas commence par `integrate` de C04a. Les forces, impulsions et accélérations sont fournies pour cette opération ; la gravité n'est jamais ajoutée par défaut. La proposition libre est un segment à la vitesse finale du modèle discret.

Si ce segment descendant rencontre le plan, la composition le découpe :

1. Une translation jusqu'au contact, avec ses composantes tangentielles et normale.
2. Une translation tangente pour la durée restante, avec vitesse normale annulée.

Chaque segment non nul suit le contrôle de trajet et de géométrie finale de C02d. Les états intermédiaires sont préparés en mémoire. Ils ne sont pas publiés séparément. Si un mur bloque le second segment, le premier segment n'est pas conservé non plus : le pas entier est refusé.

Ce découpage préserve le chemin déclaré. Réduire uniquement la composante verticale du déplacement final tout en gardant toute sa composante horizontale décrirait une autre diagonale, susceptible de rencontrer d'autres obstacles. La composition contrôle les segments qu'elle emploie effectivement.

Les calculs d'arrivée tiennent compte de la représentabilité des coordonnées flottantes. L'arrondi doit maintenir le corps au-dessus du plan, dans sa tolérance. Si aucune arrivée admissible n'est représentable par le profil, une erreur est levée sans publication. Aucun déplacement correctif caché sous le sol n'est accepté.

La réponse d'appui est une `Impulse` normale nommée. Elle annule la vitesse descendante retenue par le pas discret ; les composantes tangentielles sont conservées. Il n'y a pas de rebond, de frottement, de rotation ou de redistribution d'impulsion à un second corps. Cette réponse ne fournit pas un bilan complet d'énergie ou de matière.

## 4. API de préparation et publication

| API | Utilité |
| --- | --- |
| `MechanicalWorld(interactions, bodies=(), support=None)` | Construire un instantané de la composition |
| `body(id)` | Lire l'état mécanique déclaré |
| `with_body(body)` / `without_body(id)` | Remplacer ou retirer explicitement cette déclaration |
| `with_interactions(world)` | Adopter un nouvel instantané spatial et ses profils |
| `with_support(plane)` / `with_support(None)` | Choisir ou retirer la condition de bord |
| `prepare_step(id, seconds, ...)` | Préparer un pas mécanique et ses contrôles |
| `commit(plan)` | Obtenir le résultat accepté préparé depuis cet exact instantané |

`bodies` accepte un dictionnaire indexé par identité ou une liste/tuple d'états C04a. `prepare_step` reprend les entrées `forces`, `accelerations`, `impulses` et `max_step` de C04a ; il ajoute `max_pair_tests` pour le travail géométrique. Les transformations effectuées par les méthodes `with_*` sont des déclarations d'état, pas une preuve de mouvement ou de conservation matérielle. Un corps doit être détaché avant d'adopter une occupation où son identité a disparu.

Un plan expose `accepted`, `reason`, `source`, `result`, `step`, `segments`, `reaction`, `resting` et `pair_tests`. `step` conserve la proposition libre C04a. L'état mécanique final se lit dans `result.body(id)` quand le plan est accepté ; il peut avoir une vitesse normale différente après la réponse d'appui.

Chaque `MechanicalSegment` indique son rôle `kind` (`free`, `arrival` ou `slide`), sa translation `delta`, sa fraction de durée et le plan d'interaction associé. Ces fractions décrivent le découpage du pas fourni ; elles ne constituent pas une horloge globale ou un temps durable d'événement. Un segment nul peut être omis lorsqu'une preuve de dégagement est déjà disponible pour le même instantané d'interaction.

Le plan est local et lié à son instantané source. Modifier effectivement les corps, l'appui ou les interactions produit une autre source : un ancien plan ne peut pas être engagé sur cet autre instantané. Le résultat ne devient courant que lorsque l'hôte adopte la valeur rendue par `commit`.

## 5. Exemple : chute puis maintien d'appui

Les quatre blocs Python du document s'exécutent indépendamment depuis la racine du dépôt.

```python
from noyau.interactions import InteractionWorld
from noyau.mechanics import BodyState, UniformAcceleration
from noyau.mechanics_motion import MechanicalWorld, SupportPlane
from noyau.occupancy import Bounds, Occupant, OccupancyIndex

index = OccupancyIndex(Bounds((-10, -10, -10), (10, 10, 10)))
index = index.with_occupant(Occupant("corps", (
    Bounds.from_size((1, 1, 1), at=(0, 0, 0.125)),
)))
world = MechanicalWorld(
    InteractionWorld(index), (BodyState("corps", mass=2),),
    support=SupportPlane("sol-de-reference", 0),
)
gravity = UniformAcceleration("champ-test", (0, 0, -4))

landing = world.prepare_step("corps", 0.25, accelerations=(gravity,), max_step=0.25)
assert landing.accepted
assert landing.step.after.velocity == (0, 0, -1)  # Proposition libre.
assert landing.reaction.vector == (0, 0, 2)
rest = world.commit(landing)
assert rest.body("corps").velocity == (0, 0, 0)
assert rest.interactions.index.get("corps").parts[0].lower[2] == 0
assert world.interactions.index.get("corps").parts[0].lower[2] == 0.125

held = rest.prepare_step("corps", 0.25, accelerations=(gravity,), max_step=0.25)
assert held.accepted
assert held.result.body("corps").velocity == (0, 0, 0)
assert held.result.interactions.index is rest.interactions.index
```

Au repos, la gravité reste dans les entrées. L'appui compense la vitesse descendante que le pas aurait produite. Le modèle ne désactive pas le champ parce que l'objet est immobile. Le plan d'appui n'est pas ajouté à la liste des occupants.

## 6. Exemple : décollage ou retrait du support

```python
from noyau.interactions import InteractionWorld
from noyau.mechanics import BodyState, Impulse, UniformAcceleration
from noyau.mechanics_motion import MechanicalWorld, SupportPlane
from noyau.occupancy import Bounds, Occupant, OccupancyIndex

index = OccupancyIndex(Bounds((-10, -10, -10), (10, 10, 10)))
index = index.with_occupant(Occupant("corps", (Bounds.from_size((1, 1, 1)),)))
world = MechanicalWorld(
    InteractionWorld(index), (BodyState("corps", mass=2),),
    support=SupportPlane("appui", 0),
)
gravity = UniformAcceleration("champ-test", (0, 0, -4))

lift = world.prepare_step(
    "corps", 0.25, accelerations=(gravity,),
    impulses=(Impulse("intervention", (0, 0, 4)),), max_step=0.25,
)
assert lift.accepted and lift.reaction is None
assert lift.result.body("corps").velocity == (0, 0, 1)
assert lift.result.interactions.index.get("corps").parts[0].lower[2] == 0.25

# Autre scénario depuis le même état initial, sans obstacle sous le corps.
unsupported = world.with_support(None)
fall = unsupported.prepare_step(
    "corps", 0.25, accelerations=(gravity,), max_step=0.25,
)
assert fall.accepted and fall.reaction is None
assert fall.result.body("corps").velocity == (0, 0, -1)
assert fall.result.interactions.index.get("corps").parts[0].lower[2] == -0.25
```

Changer une entrée peut rendre un objet actif. Le rendu ne décide ni de sa chute ni de son réveil. Un support déplacé au-dessus du corps ne le remonte pas automatiquement ; le nouvel état doit rester admissible ou le pas est refusé.

## 7. Exemple : un obstacle sur le second segment refuse l'ensemble

```python
from noyau.interactions import InteractionWorld
from noyau.mechanics import BodyState
from noyau.mechanics_motion import MechanicalWorld, SupportPlane
from noyau.occupancy import Bounds, Occupant, OccupancyIndex

index = OccupancyIndex(Bounds((-10, -10, -10), (10, 10, 10)))
index = index.with_occupant(Occupant("mobile", (
    Bounds.from_size((0.25, 0.25, 0.25), at=(0, 0, 0.5)),
)))
index = index.with_occupant(Occupant("mur", (
    Bounds((0.9, -1, -0.1), (1, 1, 0.1)),
)))
world = MechanicalWorld(
    InteractionWorld(index), (BodyState("mobile", 2, (4, 0, -4)),),
    support=SupportPlane("appui", 0),
)

blocked = world.prepare_step("mobile", 0.25, max_step=0.25)
assert not blocked.accepted
assert blocked.result is None
assert world.body("mobile").velocity == (4, 0, -4)
assert world.interactions.index.get("mobile").parts[0].lower == (0, 0, 0.5)

# Le même mouvement sans ce mur atteint le plan, puis continue tangentiellement.
clear = world.with_interactions(world.interactions.without("mur"))
allowed = clear.prepare_step("mobile", 0.25, max_step=0.25)
assert allowed.accepted and len(allowed.segments) == 2
assert allowed.result.body("mobile").velocity == (4, 0, 0)
assert allowed.result.interactions.index.get("mobile").parts[0].lower == (1, 0, 0)
```

Une paroi rencontrée ne provoque ici ni rebond ni glissement contre ce mur : le plan horizontal est la seule réponse de contact ajoutée. Les déplacements coordonnés, remplacements et pénétrations de C02d restent disponibles dans leur propre API ; ce profil mécanique utilise le mode de blocage. Une force SI n'est pas convertie implicitement en score d'effort pour débloquer un autre mode.

## 8. Travail borné, repos et invalidations

Le budget géométrique est partagé par les contrôles du pas, y compris les segments successifs. Une recherche interrompue ne déclare pas le trajet libre. Un domaine inconnu, une capacité de mouvement désactivée ou un obstacle peuvent refuser le pas. Dans chacun de ces cas, aucun prochain état mécanique ou spatial partiel n'est publié.

`resting=True` désigne une vitesse totale nulle, un écart au plan dans sa tolérance, une accélération tangentielle nulle et une accélération normale nulle ou dirigée vers le plan. Un corps qui glisse reste donc `resting=False`, même s'il est en contact. Cette information vaut dans l'état et sous les entrées considérés.

Le cache de dégagement ne dispense pas de la première validation géométrique ; il n'est réutilisé que pour le même instantané d'interaction admissible. Les couvertures d'occupation et les corps inchangés peuvent être conservés. Une modification effective de géométrie, de profil ou de support invalide ce qui en dépend.

Cette réduction du travail au repos ne supprime pas le calcul des entrées mécaniques et ne constitue pas un ordonnanceur global de sommeil. L'hôte peut organiser ses rendez-vous à partir des besoins de sa simulation. Une force variable, une impulsion reçue ou la modification d'un appui doivent encore être livrées au bon moment.

## 9. Adaptateur graphique facultatif

[`GraphicMechanics`](../noyau/graphics_mechanics.py) relie cette composition à un `GraphicPlacement`. Dans ce profil, la scène reste la source choisie des poses et l'index leur projection. L'adaptateur prépare ensemble le patch de scène, l'occupation contrôlée et la prochaine vitesse. Les instances graphiques demeurent des représentations ; elles n'acquièrent pas une masse ou un champ par leur seule présence.

| API graphique | Utilité |
| --- | --- |
| `GraphicMechanics(placement, bodies=(), profiles=None, support=None)` | Associer explicitement graphique, profils et corps mécaniques |
| `body(id)` / `set_body(body)` / `remove_body(id)` | Lire ou configurer une déclaration mécanique |
| `set_support(plane)` / `set_profile(id, profile)` | Configurer les règles de la composition |
| `prepare_step(id, seconds, ...)` / `commit(plan)` | Préparer puis publier les effets acceptés ensemble |
| `step(id, seconds, ...)` | Préparer et publier si accepté |
| `synchronize(drop_missing_bodies=False)` | Adopter explicitement les changements extérieurs admissibles |

Les formes calculées pour la scène doivent correspondre exactement à celles contrôlées dans l'index. Les translations des segments sont appliquées dans leur ordre réel. Une représentation incohérente est refusée par l'erreur `graphic_translation_unrepresentable` ; l'adaptateur ne corrige pas silencieusement une pose ni une tolérance. Un changement effectif de scène, catalogue, index, profil ou corps peut périmer un plan préparé.

```python
from noyau.graphics import Scene
from noyau.graphics_mechanics import GraphicMechanics
from noyau.graphics_placement import GraphicPlacement
from noyau.mechanics import BodyState
from noyau.mechanics_motion import SupportPlane
from noyau.occupancy import Bounds, OccupancyIndex

scene = Scene()
scene.place("block", id="mobile", at=(0, 0, 1))
placement = GraphicPlacement(scene, OccupancyIndex(
    Bounds((-10, -10, -10), (10, 10, 10)),
))
controller = GraphicMechanics(
    placement, (BodyState("mobile", 2, (2, 0, -4)),),
    support=SupportPlane("appui", 0),
)
before = scene.instances()
plan = controller.prepare_step("mobile", 0.5, max_step=0.5)
assert plan.accepted and len(plan.segments) == 2
assert scene.instances() == before
assert controller.body("mobile").velocity == (2, 0, -4)

controller.commit(plan)
assert scene.get("mobile").at == (1, 0, 0)
assert controller.body("mobile").velocity == (2, 0, 0)
assert controller.world.interactions.index is placement.index
```

Avant de supprimer une géométrie, `remove_body(id)` permet de détacher explicitement son état mécanique. Si la suppression a déjà eu lieu à l'extérieur, `synchronize()` refuse par défaut de perdre cet état. L'option `drop_missing_bodies=True` autorise sa suppression ; elle ne représente pas un transfert de masse ou de quantité de mouvement. La synchronisation ne revient pas sur les changements extérieurs déjà effectués.

La caméra et la fréquence de dessin restent indépendantes de l'avancement. Cet adaptateur est utilisable par l'API Python ; ce lot n'ajoute pas de commandes de gravité ou de simulation mécanique à la fenêtre d'édition Tk existante.

## 10. Limites et suites

Le domaine de ce profil est explicite : translations de boîtes, même repère, plan immobile orienté Z+, un seul corps avancé à la fois, autres occupants figés. Le pas accepté atteint la durée demandée dans ce modèle discret. Le lot n'ajoute aucune horloge globale, aucun format de sauvegarde des plans et aucune transaction entre services externes.

L'appui ne restitue pas d'énergie au corps, mais la composition ne calcule pas un bilan de dissipation complet. La conservation entre deux corps, un stock de carburant, une rupture matérielle ou une quantité de matière transférée demandent leur modèle propre. Les noms des sources rendent les contributions inspectables sans fournir ces mécanismes à leur place.

Les preuves portent sur les trajets déclarés, les refus et les états effectivement publiés. Elles ne qualifient pas un solveur de corps rigides général, la précision d'une trajectoire courbe, ni une cadence sur Chromebook. Des plateformes finies ou mobiles, des contacts multiples, le frottement et le rebond peuvent suivre comme capacités distinctes, avec leurs budgets et leurs conditions d'activation.
