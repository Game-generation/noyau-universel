# C02d — Interactions par objet et mouvement contrôlé

**Profil pratique sur CPU, API Python expérimentale.** Un objet peut se déplacer, provoquer le déplacement d'une cible, la remplacer par des objets explicitement fournis ou la pénétrer. Ces possibilités se configurent par objet. Une formule commune décide par défaut ; une application peut fournir ses règles spécialisées.

Ce lot poursuit la demande de Quentin après [C02c](C02C_OCCUPATION_SPATIALE.md). Il donne des opérations utilisables et des points de composition pour des lois différentes. Il ne cherche pas une loi physique ou biologique universelle.

## 1. Les responsabilités et leurs liens

| Responsabilité | Composant | Autorité et portée |
| --- | --- | --- |
| Formes présentes dans l'espace | `OccupancyIndex`, C02c / F02 | Objets entiers, domaine connu, volumes et index partagé |
| Rencontre sur un trajet proposé | `noyau.motion`, tranche cinématique de F04 | Translation linéaire de boîtes ; aucune force calculée |
| Capacités et règles par objet | `InteractionProfile`, convergence F03/F06 | L'hôte configure les actions provoquées et les réponses acceptées |
| Résolution de l'interaction | `InteractionWorld`, convergence F02/F04/F06 | Prépare ensemble les effets géométriques et profils de remplacement |
| Apparence et outils | Adaptateur F16 | Transforme les demandes graphiques ; préserve une seule source de pose |
| Masse, énergie, dommage, contenance, droits | Fournisseurs métier choisis | Aucune de ces conséquences n'est déduite d'un recouvrement |

La grille de placement de 0,5 m ne change pas la granularité de l'objet ou de son interaction. Un grand objet peut garder une seule identité et une seule boîte. Une union de quelques boîtes conserve les ouvertures. Aucun de ces volumes n'a besoin d'un tic ou d'un processus autonome.

## 2. Ce qu'un objet peut provoquer et subir

`InteractionProfile` sépare deux rôles. `can_move` autorise le déplacement prescrit de l'acteur. `can_displace`, `can_replace` et `can_penetrate` autorisent les effets qu'il peut provoquer. Les champs `displace`, `replace` et `penetrate` sont des `Capability` qui configurent les effets acceptés quand cet objet est la cible.

| Demande | Effet fourni | Condition chez la cible |
| --- | --- | --- |
| `block` | Déplacer l'acteur seulement si son trajet est libre | Toute rencontre intérieure bloque |
| `displace` | Déplacer l'acteur et les cibles rencontrées | `displace.enabled`, puis règle de résistance |
| `replace` | Substituer les représentations fournies, puis déplacer l'acteur | `replace.enabled`, puis règle de résistance |
| `penetrate` | Déplacer l'acteur à travers ou dans les cibles | `penetrate.enabled`, puis règle de résistance |

Par défaut, `can_move=True`. Toutes les autres capacités d'émission et de réception sont désactivées. Pouvoir déplacer une cible ne signifie pas accepter d'être déplacé. Une cible peut être déplaçable par un autre objet alors que son propre déplacement volontaire est désactivé.

Une capacité désactivée bloque avant la formule. Une formule permissive ne peut pas contourner un domaine inconnu, une limite de calcul, une identité conflictuelle ou une géométrie invalide.

## 3. Formule commune et règles spécialisées

La règle `threshold/v1` est la même pour tous les noms et catégories d'objets :

**L'interaction est admise si `effort >= resistance`.**

L'effort et la résistance sont des nombres finis non négatifs dans une échelle de jeu nommée, `game-effort/v1` par défaut. Ils ne sont pas implicitement des newtons, des joules, des points de vie ou une probabilité. L'hôte doit convertir explicitement les données de son modèle vers cette échelle, ou choisir une autre règle.

L'effort est ici un **score**, comparé à chaque cible. Il n'est pas consommé par la première rencontre. Un budget d'énergie, un carburant ou une endurance exigent un stock et une règle de consommation chez leur propriétaire.

Chaque capacité cible peut nommer une autre règle. L'application fournit alors un dictionnaire de fonctions dans `rules`. Une fonction reçoit un `RuleContext` immuable : acteur, cible, leurs profils, mode, effort, résistance, translation et échelle. Elle rend `RuleDecision(allowed, reason)`. Les profils peuvent fournir des paramètres numériques nommés, dont le sens et les unités appartiennent à cette règle.

Les règles spécialisées portent leur propre identité, par exemple `contact-souple/v1`. Le nom `threshold/v1` ne peut pas être remplacé silencieusement. Les évaluations conservées dans le plan indiquent la règle, les participants, les valeurs et le motif. Une règle demandée mais absente entraîne un refus.

Ce sont des fonctions Python de confiance, synchrones et pures par contrat. Le noyau n'évalue pas de formule fournie sous forme de texte et ne prétend pas isoler un programme arbitraire. Le budget des tests géométriques n'est pas une limite de temps d'exécution de ces fonctions.

## 4. Le trajet fait partie de la vérification

Une translation décrit le trajet `position(t) = position_initiale + t × delta`, avec `t` entre 0 et 1. Ce paramètre donne la progression de la proposition ; ce n'est pas une durée physique en secondes. Les objets gardent leur forme et leur orientation pendant cette opération.

La recherche commence par les enveloppes des positions de départ et d'arrivée. Un contrôle continu des boîtes distingue ensuite les vraies rencontres des candidats. Une paroi mince traversée est détectée même lorsque l'arrivée est libre. L'enveloppe d'un déplacement diagonal ne suffit pas à déclarer un obstacle touché. Aucun découpage en petits pas de temps ou en cellules n'est nécessaire.

Le contact des faces, arêtes et sommets reste permis. Une rencontre exige une profondeur intérieure supérieure à la tolérance sur chaque axe. Un objet simplement en contact peut s'éloigner. Un recouvrement déjà présent exige le mode `penetrate` et ses autorisations ; cette version ne crée pas une permission implicite de sortie après perte d'une capacité.

Les entrées sont les flottants finis du profil métrique C02c. Les calculs de rapports internes peuvent utiliser leurs valeurs rationnelles exactes pour préserver les tangences et éviter les débordements ; cela ne change pas le format des positions. Une sortie numériquement non représentable est refusée explicitement.

Les formes finales effectivement stockées sont également contrôlées : leur arrondi ne doit pas introduire un recouvrement que le trajet analytique n'avait pas autorisé. Ce contrôle utilise le même budget. Une paire apparue uniquement à cette étape ne reçoit aucune permission de pénétration implicite.

Pour une cible décrite par plusieurs boîtes, `Contact.entry` et `Contact.exit` donnent la première entrée et la dernière sortie trouvées. Des intervalles disjoints peuvent exister entre ces bornes : elles ne constituent pas une durée continue de pénétration et ne servent pas à calculer un dommage ou un coût temporel.

## 5. Sens exact des trois effets

### Déplacer une cible

Par défaut, chaque cible rencontrée reçoit la même translation que l'acteur. Des translations particulières peuvent être fournies dans `displacements`. Tous les participants évoluent sur le même intervalle normalisé ; leurs déplacements relatifs sont contrôlés, ainsi que leurs trajets face aux autres objets.

C'est une convention de **déplacement coordonné**. Elle ne calcule pas l'instant d'une poussée, une impulsion, la masse ou le frottement. Si une cible déplacée rencontre un nouvel obstacle, toute l'opération est refusée. Aucune chaîne de poussées n'est improvisée et aucun premier déplacement n'est publié seul.

### Remplacer une cible

La demande fournit, pour chaque cible rencontrée, une liste non vide d'`Occupant` de substitution. Elle peut conserver l'identité de cette cible pour une transformation d'état, ou fournir des identités nouvelles sans collision. Un plan enregistre la provenance de chaque changement.

Une identité conservée garde son profil, sauf remplacement explicite. Une identité nouvelle reçoit le profil restrictif par défaut, sauf indication dans `replacement_profiles`. Aucune forme, quantité de matière, masse ou réserve n'est inventée par la formule.

Les substitutions sont préparées avant la translation, puis leur géométrie et tous les trajets résultants sont contrôlés. Elles ne constituent pas une animation de déformation. Un substitut qui bouche encore le trajet peut donc faire refuser l'opération. Remplacer un objet dans ce registre ne migre pas automatiquement les liens ou stocks détenus par d'autres familles.

### Pénétrer une cible

La pénétration autorise les seules paires acteur–cible évaluées pour cette opération. Elle ne change pas une permission globale ou une catégorie. Les deux objets restent présents et conservent leurs identités. Une opération ultérieure est évaluée à nouveau ; la permission n'est pas une relation persistante cachée.

Pénétrer ne signifie ni blesser, ni détruire, ni absorber, ni prendre possession. Ces effets peuvent être composés par une application avec leurs propres données et propriétaires.

### Préparer d'autres interactions

La liste des phénomènes n'est pas fermée. Les modes exécutables de ce lot sont cependant explicitement bornés : un mode inconnu est refusé. Ajouter un phénomène demande de choisir ses données, sa règle, ses effets et son propriétaire ; un simple nom de capacité ne crée pas un solveur.

| Phénomène envisagé | Composition possible | Capacité supplémentaire à fournir |
| --- | --- | --- |
| Rocher écrasant un objet | Mouvement, rencontre, remplacement de l'état ou des formes | Loi de dommage/déformation et bilan matériel |
| Bélier ouvrant ou rompant une porte | Rencontre, déplacement ou remplacement déclaré | Articulation, rupture, éventuelles ressources |
| Lame pénétrant une matière | Pénétration autorisée selon une règle | Déformation, dommage, retrait et coût selon le jeu |
| Cellule englobant une autre | Pénétration, puis relation de contenance | Processus biologique et transfert de matière choisis |
| Fragmentation | Remplacement par plusieurs objets fournis | Répartition des propriétés, conservation et liens |
| Déformation continue | Série de formes acceptées ou fournisseur spécialisé | Trajet de déformation et fréquence utiles |

Les noms des exemples ne sont pas des conditions dans le noyau. F03 porte les états matériels, F04 les mouvements et lois mécaniques, F06 les processus, F07 les fonctions biologiques choisies. Les règles spécialisées se branchent au niveau utile ; elles ne sont pas requises pour utiliser la convention initiale.

## 6. API autonome et publication

Le cœur se trouve dans [`noyau.interactions`](../noyau/interactions.py), le trajet dans [`noyau.motion`](../noyau/motion.py). Ils dépendent de C02c et de la bibliothèque standard, sans fenêtre, horloge ou service distant.

| API | Utilité |
| --- | --- |
| `Capability(enabled=False, resistance=0.0, rule="threshold/v1")` | Configurer une réponse de cible |
| `InteractionProfile(...)` | Configurer actions émises, réponses acceptées et paramètres facultatifs |
| `InteractionWorld(index, profiles=None, effort_scale="game-effort/v1")` | Associer un instantané d'occupation et ses profils |
| `world.profile(id)` / `with_profile(id, profile)` | Lire ou remplacer explicitement un profil |
| `world.with_occupant(occupant, profile=None)` / `without(id)` | Déclarer un état de référence ; ne vaut pas contrôle d'interaction |
| `world.prepare_translation(id, delta, ...)` | Préparer une opération sans la publier |
| `world.commit(plan)` | Obtenir le prochain instantané si le plan accepté provient exactement de cet état |

Un plan expose son acceptation, son motif, la recherche de rencontres, les évaluations de règles, les changements et le nombre total de tests de paires. Pour un refus intervenu avant la recherche, `motion` vaut `None`. Un refus ne contient aucun prochain état à publier. Une erreur de contrat, une exception ou un mauvais résultat de règle ne modifie aucun instantané.

Une modification effective de pose ou de profil produit un autre état. Un plan préparé avant ce changement est périmé ; réappliquer une valeur identique conserve en revanche le même instantané. Les plans sont des valeurs locales en mémoire, pas un format réseau ou une sauvegarde persistante. L'hôte publie le résultat par affectation de son unique référence courante.

```python
from noyau.occupancy import Bounds, Occupant, OccupancyIndex
from noyau.interactions import Capability, InteractionProfile, InteractionWorld

index = OccupancyIndex(Bounds((-10, -10, -10), (20, 20, 20)))
index = index.with_occupant(Occupant("acteur", (Bounds.from_size((1, 1, 1)),)))
index = index.with_occupant(Occupant("cible", (
    Bounds.from_size((1, 1, 1), at=(2, 0, 0)),
)))
world = InteractionWorld(index, {
    "acteur": InteractionProfile(can_displace=True, can_replace=True, can_penetrate=True),
    "cible": InteractionProfile(
        displace=Capability(True, 2),
        replace=Capability(True, 2),
        penetrate=Capability(True, 2),
    ),
})

blocked = world.prepare_translation("acteur", (3, 0, 0))
assert not blocked.accepted  # La cible est traversée, même si l'arrivée est libre.

weak = world.prepare_translation("acteur", (2, 0, 0), mode="penetrate", effort=1)
assert not weak.accepted
plan = world.prepare_translation("acteur", (2, 0, 0), mode="penetrate", effort=2)
assert plan.accepted
next_world = world.commit(plan)
assert len(next_world.index) == 2  # La cible n'a pas disparu.
assert world.index.get("acteur").parts[0].lower == (0, 0, 0)
assert next_world.index.get("acteur").parts[0].lower == (2, 0, 0)
```

À partir du même état initial, on peut préparer les autres effets indépendamment :

```python
displaced = world.prepare_translation("acteur", (3, 0, 0), mode="displace", effort=2)
assert displaced.accepted
assert displaced.result.index.get("cible").parts[0].lower == (5, 0, 0)

# Le substitut est déclaré à côté du trajet. Sa provenance reste la cible.
substitute = Occupant("substitut", (
    Bounds.from_size((.5, .5, .5), at=(2, 2, 0)),
))
replaced = world.prepare_translation(
    "acteur", (3, 0, 0), mode="replace", effort=2,
    replacements={"cible": (substitute,)},
)
assert replaced.accepted
assert {item.id for item in replaced.result.index.items()} == {"acteur", "substitut"}
assert any(change.source_id == "cible" and change.after == substitute
           for change in replaced.changes)
```

Une règle spécialisée conserve le même protocole :

```python
from noyau.interactions import RuleDecision

def configured_rule(context):
    factor = dict(context.actor_profile.parameters).get("coefficient", 1)
    return RuleDecision(context.effort * factor >= context.resistance, "coefficient_declared")

custom = world.with_profile("acteur", InteractionProfile(
    can_penetrate=True, parameters=(("coefficient", 2),),
)).with_profile("cible", InteractionProfile(
    penetrate=Capability(True, 2, "contact-souple/v1"),
))
assert custom.prepare_translation(
    "acteur", (2, 0, 0), mode="penetrate", effort=1,
    rules={"contact-souple/v1": configured_rule},
).accepted
```

## 7. Budgets, calcul et limites

Le budget `max_pair_tests` est partagé par la recherche initiale, les contrôles des substituts, les trajets secondaires, les mouvements relatifs et la vérification des formes finales stockées. Il n'est pas remis à zéro pour chaque cible. Un recouvrement introduit par l'arrondi final peut produire le motif `final_overlap`. Le maximum vient de l'index C02c ; une demande peut l'abaisser jusqu'à zéro. `max_targets` vaut 64 par défaut et ne peut pas dépasser 256 ; le nombre total de substituts est limité à 256.

L'index et les profils sont immuables. Les états et couvertures des objets inchangés sont réutilisés ; des dictionnaires de références restent copiés. Préparer une interaction peut construire plusieurs instantanés provisoires, particulièrement avec plusieurs cibles. Cette version ne promet pas un coût constant, une conservation d'énergie ou une fréquence de simulation sur Chromebook.

L'index accepte désormais un `tolerance` facultatif pour une requête locale. Le trajet utilise une tolérance nulle pour recueillir des candidats conservatifs, puis applique la tolérance choisie par l'index dans son contrôle continu. Cela ne modifie ni l'index ni le comportement habituel de `check` en C02c.

Les réservations, la concurrence entre producteurs, le rejeu durable, la rotation continue, les forces, la gravité, les appuis, les cascades et la navigation restent des capacités distinctes. Les limites de cette tranche ne changent pas les contrats déjà disponibles.

## 8. Adaptateur et outils graphiques

`GraphicInteractions` enveloppe un `GraphicPlacement` existant. La scène conserve son rôle de source des poses dans ce profil ; l'index est sa projection. Les profils appartiennent à la composition d'interaction. Les opérations ordinaires de placement restent disponibles ; après une modification extérieure, `synchronize()` adopte explicitement le nouvel état avant une autre interaction.

| API graphique | Rôle |
| --- | --- |
| `GraphicInteractions(placement, profiles=None, effort_scale="game-effort/v1")` | Relier la scène et le cœur d'interaction |
| `profile(id)` / `set_profile(id, profile)` | Lire ou configurer un objet sans recalculer sa géométrie |
| `prepare_translation(id, delta, ...)` | Préparer plan métier local, instances et index |
| `commit(plan)` | Publier un plan accepté et encore courant |
| `translate(id, delta, ...)` | Préparer puis publier si accepté |
| `synchronize()` | Adopter les modifications extérieures et conserver les profils des identités survivantes |

Un remplacement graphique fournit des `GraphicInstance` explicites. Une instance de cible déjà graphique peut conserver son identité ; de nouvelles identités peuvent être créées. Une occupation indépendante de la scène peut être déplacée sans devenir visible ; adopter son identité comme nouvelle instance graphique reste refusé par le contrôle de projection.

```python
from noyau.graphics import GraphicInstance, Scene
from noyau.graphics_placement import GraphicPlacement
from noyau.graphics_interactions import GraphicInteractions
from noyau.interactions import Capability, InteractionProfile
from noyau.occupancy import Bounds, OccupancyIndex

scene = Scene()
scene.place("block", id="acteur")
scene.place("block", at=(1, 0, 0), id="cible")
placement = GraphicPlacement(scene, OccupancyIndex(
    Bounds((-10, -10, -10), (10, 10, 10)), tolerance=1e-9,
))
controller = GraphicInteractions(placement, {
    "acteur": InteractionProfile(can_replace=True),
    "cible": InteractionProfile(replace=Capability(True, 1)),
})
before = scene.instances()
graphic_plan = controller.prepare_translation(
    "acteur", (2, 0, 0), mode="replace", effort=1,
    replacements={"cible": (GraphicInstance("substitut", "block", (1, 2, 0)),)},
)
assert graphic_plan.accepted and scene.instances() == before
controller.commit(graphic_plan)
assert {item.id for item in scene.instances()} == {"acteur", "substitut"}
assert controller.world.index is placement.index
```

La publication prépare un patch complet de scène et un lot cohérent d'occupation avant toute affectation. Un changement effectif de scène, catalogue, index ou profil invalide le plan. Plusieurs objets peuvent changer avec une seule révision de scène. Les caches des objets inchangés sont réutilisés ; il n'y a pas une succession de placements individuels susceptibles de laisser un premier effet partiel.

La géométrie graphique recalculée doit correspondre exactement à celle contrôlée. Si les arrondis d'une translation rendent ces deux représentations différentes, l'adaptateur refuse avec `graphic_translation_unrepresentable`. Il ne change pas silencieusement de tolérance ou de pose. Une application qui possède déjà une autre source de position utilise le cœur seul et fournit une projection adaptée.

Dans la fenêtre, l'onglet **Interactions** propose les modes **Bloquer**, **Déplacer la cible** et **Pénétrer**, puis un effort de jeu. Pour l'objet sélectionné, les colonnes **Émet**, **Accepte** et **Résistance** configurent les trois familles d'effet ; **Appliquer à cet objet** publie le profil. Le remplacement complet est fourni par Python pour garder ses substitutions explicites.

Le glissement et les flèches utilisent le trajet contrôlé. La création et la rotation restent des contrôles de pose finale C02c. L'option **Recouvrements à la pose** ne donne aucune autorisation de pénétration. Caméra, zoom, coupe, visibilité et couleur ne modifient pas les capacités.

```bash
python3 -m noyau.graphics_tk
```

La scène et son export SVG restent utilisables sans le composant d'interaction. La fenêtre demande Tk ; le cœur ne le charge pas.

## 9. Preuves et intégration

**Vérification locale : 468 tests réussis, dont 93 nouveaux** — 24 pour le trajet, 38 pour les interactions, 28 pour l'adaptateur graphique et 3 pour la tolérance locale de requête. Douze vecteurs de conformité sont reproduits par les tests. Les exemples Python du guide sont exécutés, et le paquet est vérifié depuis un répertoire vide avec imports isolés.

Les tests du trajet, des interactions et de l'adaptateur sont conservés dans le dépôt. Le [reçu C02d](../receipts/c02d-2026-12-26.json) distingue les vérifications locales, le paquet isolé, les mesures et la recette native attachée au commit en CI. Les [vecteurs de conformité](../tests/fixtures/c02d-vectors.json) donnent des exemples pour un futur portage ; ils ne constituent pas un nouveau format de sauvegarde du monde.

Le [banc de préparation](../benchmarks/c02d_interactions.py) et son [relevé](../receipts/c02d-costs-2026-12-26.json) vérifient deux couvertures recalculées et 998 occupants réutilisés pour déplacer deux objets dans un registre de 1 000 objets espacés. Les durées murales observées et allocations Python sont séparées des comptes de travail ; aucun débit ou budget mémoire sur Chromebook n'est qualifié.

Le [plan d'avancement](PLAN_AVANCEMENT.md) donne les suites de cette tranche et les travaux indépendants. La [méthode d'intégration progressive](INTEGRATION_PROGRESSIVE.md) conserve une autorité par fait et le remplacement d'un fournisseur à la fois.
