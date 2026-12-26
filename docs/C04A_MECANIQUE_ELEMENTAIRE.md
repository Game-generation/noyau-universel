# C04a — Masse, forces et pas mécanique élémentaire

**Profil pratique sur CPU, API Python expérimentale.** Cette brique calcule une prochaine vitesse et un déplacement proposé à partir d'une masse, d'une vitesse initiale, d'une durée et de contributions explicitement fournies. Elle permet d'employer le même calcul pour tous les objets auxquels l'application choisit d'appliquer ce modèle.

Le module [`noyau.mechanics`](../noyau/mechanics.py) dépend seulement de la bibliothèque standard. Il fonctionne sans carte, interface graphique, navigateur, ordonnanceur ou moteur d'interactions. Il réalise une première partie de [F04 — Dynamique](families/F04-dynamique.md). Le raccord aux translations contrôlées et à un appui plan est fourni séparément par [C04b](C04B_APPUI_ET_DEPLACEMENT.md) ; les réponses générales aux collisions restent à développer.

## 1. Une propriété mécanique, sans seconde position

`BodyState` contient l'identité, la masse, la vitesse et le repère du corps. **Il ne contient aucune position.** Le propriétaire spatial conserve la pose de référence ; C04a lui rend un déplacement à examiner avant publication.

Une grande pièce reste un seul corps si l'application le souhaite. Le pas de placement de 0,5 m ne découpe ni sa masse ni son calcul mécanique. La masse est déclarée en kilogrammes ; elle n'est pas déduite des dimensions graphiques. Un bilan matériel C02b peut la fournir, après contrôle de sa complétude et conversion explicite vers le profil numérique de C04a.

| Valeur | Champs | Sens et unité |
| --- | --- | --- |
| `BodyState` | `id`, `mass`, `velocity=(0, 0, 0)`, `frame="world"` | Masse positive en kg, vitesse en m/s |
| `Force` | `source`, `vector`, `frame="world"` | Contribution vectorielle en N |
| `Impulse` | `source`, `vector`, `frame="world"` | Impulsion vectorielle en N·s, appliquée au début du pas |
| `UniformAcceleration` | `source`, `vector`, `frame="world"` | Accélération uniforme déclarée en m/s² |
| `StepResult` | État précédent, état suivant, durée, déplacement et contributions | Résultat calculé, sans publication spatiale |

Les vecteurs ont trois composantes dans le même repère. Il n'existe pas de direction verticale imposée : les exemples choisissent simplement l'axe Z. Un repère différent est refusé ; la conversion appartient au fournisseur qui connaît la transformation.

Les contributions portent des sources nommées pour que leur origine reste lisible. Ce nom n'atteste pas l'existence d'un réservoir, d'une réserve d'énergie ou d'un actionneur. Si une force dépend d'une consommation, le propriétaire de cette ressource doit autoriser et publier le bilan correspondant avec l'effet mécanique. C04a ne crée ni ne consomme ces ressources.

## 2. Un modèle simple et identifié

L'appel public est :

`integrate(body, seconds, *, forces=(), accelerations=(), impulses=(), max_step=1/60)`

Le modèle porte l'identité `semi-implicit-euler/v1`. Pour une masse `m`, une durée `h`, une somme de forces `F`, une somme d'impulsions `J` et des accélérations déclarées `gᵢ`, il applique :

$$
\mathbf a = \mathbf F/m + \sum_i \mathbf g_i,
\qquad
\mathbf v_{n+1} = \mathbf v_n + \mathbf J/m + \mathbf a h,
\qquad
\Delta\mathbf x = \mathbf v_{n+1}h.
$$

Les forces et les accélérations fournies valent pour tout ce pas. L'impulsion agit au début du pas. Le déplacement proposé est **linéaire pendant le pas**, à la vitesse finale ainsi calculée. L'ensemble constitue une convention d'intégration discrète ; ce déplacement n'est pas la trajectoire parabolique exacte d'un corps sous accélération constante.

Une force qui change, une impulsion reçue plus tard ou un champ variant avec la position demandent à l'hôte de choisir les instants de mise à jour et de découper les intervalles utiles. Le module ne recherche pas de discontinuités et ne choisit pas de sous-pas à l'insu de l'appelant.

Cette distinction permet un raccord honnête à C02d : son contrôle de translation peut vérifier le segment réellement proposé. Vérifier ce segment ne suffit pas à vérifier une autre courbe physique entre ses extrémités. La rotation, le couple, l'inertie angulaire et la déformation restent hors de ce profil.

### Ce que contient le résultat

| Attribut | Contenu |
| --- | --- |
| `before`, `after` | État initial et prochaine vitesse ; identité, masse et repère conservés |
| `seconds`, `delta` | Durée simulée fournie et déplacement proposé en mètres |
| `net_force`, `net_impulse` | Sommes des seules contributions `Force` et `Impulse` fournies |
| `acceleration` | Accélération résultant des forces divisées par la masse et des `UniformAcceleration` |
| `forces`, `accelerations`, `impulses` | Contributions conservées, triées par source dans chaque famille |
| `model` | `semi-implicit-euler/v1` |

`net_force` n'ajoute pas une force équivalente aux accélérations imposées. Une gravité déclarée par `UniformAcceleration` apparaît dans `accelerations` et dans l'accélération résultante. Les deux écritures d'une même contribution ne doivent pas être fournies simultanément sans intention de les additionner.

Quand la vitesse ne change pas, `after` réutilise la valeur `before`. Cela ne signifie pas que le déplacement est nul : un corps déjà en mouvement continue à avancer. Les résultats sont immuables et la fonction ne modifie aucun registre.

## 3. Exemple : une même force sur deux masses

Chaque bloc Python de ce document peut être exécuté indépendamment depuis la racine du dépôt, avec Python 3.12 ou ultérieur.

```python
from math import isclose
from noyau.mechanics import BodyState, Force, integrate

force = Force("actionneur-a", (10, 0, 0))
light = BodyState("objet-leger", mass=2)
heavy = BodyState("objet-lourd", mass=10)

a = integrate(light, 0.1, forces=(force,), max_step=0.1)
b = integrate(heavy, 0.1, forces=(force,), max_step=0.1)

assert a.acceleration == (5, 0, 0)
assert b.acceleration == (1, 0, 0)
assert isclose(a.after.velocity[0], 0.5)
assert isclose(b.after.velocity[0], 0.1)
assert isclose(a.delta[0], 0.05)
assert isclose(b.delta[0], 0.01)
assert light.velocity == heavy.velocity == (0, 0, 0)
assert a.forces == (force,)
```

Le modèle de l'actionneur décide comment obtenir ces 10 N. Une poussée, une traction ou une autre cause mécanique peuvent produire la même valeur `Force`. Le calcul commun ne dépend pas du nom de l'objet.

## 4. Exemple : inertie et impulsion distincte

```python
from noyau.mechanics import BodyState, Impulse, integrate

initial = BodyState("mobile", mass=2, velocity=(3, 0, 0))
free = integrate(initial, 0.25, max_step=0.25)
assert free.after is initial
assert free.delta == (0.75, 0, 0)

kick = Impulse("intervention-b", (0, 8, 0))
changed = integrate(initial, 0.25, impulses=(kick,), max_step=0.25)
assert changed.after.velocity == (3, 4, 0)
assert changed.delta == (0.75, 1, 0)

# L'impulsion n'est pas réappliquée au pas suivant.
continuation = integrate(changed.after, 0.25, max_step=0.25)
assert continuation.after is changed.after
assert continuation.delta == (0.75, 1, 0)
```

Fournir à nouveau l'impulsion signifierait demander une nouvelle intervention. C04a ne tient pas de journal d'événements consommés ; l'ordonnanceur de l'application reste responsable de cette livraison unique.

## 5. Exemple : gravité choisie, jamais ajoutée implicitement

```python
from math import isclose
from noyau.mechanics import BodyState, UniformAcceleration, integrate

gravity = UniformAcceleration("champ-local", (0, 0, -9.81))
small = BodyState("petit", mass=2)
large = BodyState("grand", mass=200)
dt = 1 / 60

a = integrate(small, dt, accelerations=(gravity,))
b = integrate(large, dt, accelerations=(gravity,))
assert a.acceleration == b.acceleration == (0, 0, -9.81)
assert a.after.velocity == b.after.velocity
assert isclose(a.delta[2], -9.81 * dt * dt)
assert a.net_force == (0, 0, 0)

without_field = integrate(small, dt)
assert without_field.after is small
assert without_field.delta == (0, 0, 0)
```

L'accélération de cet exemple est un paramètre fourni. Le module ne déduit aucun champ du nom du monde, de la présence d'un sol ou d'une autre famille. Un appui devra fournir une contrainte ou une réponse de contact ; désactiver la gravité sur un objet au repos serait une autre convention.

## 6. Pas mécanique et temps d'affichage

`seconds` est une durée simulée, fournie par l'hôte. Le nombre d'images affichées et le temps de calcul sur le processeur n'entrent pas dans la formule. Une application peut afficher plusieurs fois le même état, ou calculer plusieurs pas avant d'afficher, à condition de conserver la même succession d'entrées mécaniques et d'engagements.

La borne par défaut `max_step=1/60` s est un garde-fou de cette API, pas le plus petit tic de l'univers. Les durées plus petites sont admises dans les limites numériques du profil. L'hôte peut choisir une autre borne positive, au plus égale à 1 s. Augmenter cette borne autorise l'appel ; cela ne valide ni sa précision ni sa stabilité dans une situation donnée.

Le code suivant compare deux découpages d'une seconde avec une accélération constante choisie de −10 m/s². La position reste dans l'hôte.

```python
from math import isclose
from noyau.mechanics import BodyState, UniformAcceleration, integrate

def fall(steps):
    body = BodyState("corps", mass=2)
    field = UniformAcceleration("champ-test", (0, 0, -10))
    height = 10.0
    dt = 1 / steps
    for _ in range(steps):
        proposal = integrate(body, dt, accelerations=(field,), max_step=dt)
        height += proposal.delta[2]
        body = proposal.after
    return height, body.velocity[2]

coarse_height, coarse_speed = fall(30)
fine_height, fine_speed = fall(60)
reference_height = 10 - 10 * 1**2 / 2
coarse_error = abs(coarse_height - reference_height)
fine_error = abs(fine_height - reference_height)
assert isclose(coarse_speed, -10, abs_tol=1e-12)
assert isclose(fine_speed, -10, abs_tol=1e-12)
assert isclose(coarse_error, 2 * fine_error, rel_tol=1e-10)
assert fine_error < coarse_error
```

Pour ce seul cas, sans impulsion ni obstacle, `N` pas égaux de durée `h` donnent, en arithmétique exacte, `vₙ = v₀ + aNh` et une position `x₀ + v₀T + a(T² + Th)/2`, avec `T = Nh`. L'écart à la solution constante `x₀ + v₀T + aT²/2` vaut donc `aTh/2` : diviser le pas par deux divise cet écart par deux. Les opérations flottantes ajoutent leurs arrondis. Ce calcul explique l'assertion de l'exemple ; il ne constitue pas une garantie globale pour des forces variables ou des contacts.

## 7. Bornes et refus explicites

| Élément | Règle du profil |
| --- | --- |
| Masse | Nombre fini strictement positif |
| Composante de vecteur | `int` ou `float` convertible en flottant fini ; booléen refusé |
| Vecteur | Liste ou tuple de trois composantes, normalisé en tuple |
| Durée | `0 < seconds <= max_step <= 1` s |
| Contributions | Listes ou tuples, au plus 128 entrées par famille |
| Source d'une contribution | Unique dans sa famille pour le pas ; même source possible dans des familles distinctes |
| Identifiant, source, repère | Texte imprimable de 1 à 128 caractères, sans espaces aux extrémités |
| Repère | Identique pour le corps et toutes les contributions |
| Calculs | Sommes, accélérations, vitesses et déplacements finis |

Les contributions sont ordonnées par source ; les sommes utilisent `math.fsum`. Des entrées inadmissibles ou des résultats non finis lèvent une erreur avant de rendre un résultat. Le module ne remplace pas une donnée inconnue par zéro, ne tronque pas une liste trop longue et ne réduit pas automatiquement une force pour éviter un dépassement.

Le profil conserve les limites ordinaires des flottants : précision finie, arrondis et très petites variations pouvant devenir indiscernables. Une valeur finie ne garantit pas à elle seule une précision adaptée au jeu. L'hôte doit choisir ses échelles et vérifier la représentabilité spatiale du déplacement au moment de l'appliquer.

Le coût dépend du nombre de contributions : validation, tri puis réduction des trois composantes. La fonction ne parcourt ni les autres corps ni une grille. Elle ne contient pas de système de sommeil ; éviter de rappeler le calcul pour un objet immobile et inchangé relève d'une composition qui connaît aussi ses forces, ses appuis et leurs invalidations.

## 8. Composition et autorité

Un hôte utilisant l'occupation ou les interactions conserve cet ordre :

1. Lire l'état mécanique, la pose et les contributions qui font autorité pour l'intervalle.
2. Calculer `StepResult` sans modifier ces sources.
3. Vérifier le déplacement proposé et les effets nécessaires avec les fournisseurs choisis.
4. Publier ensemble la prochaine vitesse et la pose admise, ou conserver l'ensemble de l'état précédent si l'opération est refusée.

Appliquer `after` malgré le refus du déplacement serait une politique supplémentaire, pas un effet implicite de C04a. Une vitesse arrêtée, un rebond ou un glissement exigent une réponse de contact déclarée. Un contrôle d'occupation seule ne fournit pas cette réponse.

Le score `effort` de C02d reste dans son échelle de jeu nommée. La valeur d'une force ou d'une impulsion ne lui est jamais copiée automatiquement. Une application peut définir un fournisseur qui convertit ou compare ces données selon sa loi, avec ses paramètres et son domaine.

Le rattachement à F01 suit le même principe : l'ordonnanceur choisit les rendez-vous et fournit les durées ; il ne devient pas une dépendance obligatoire du calcul. La sauvegarde et la reprise conservent les entrées et les états utiles chez leur propriétaire. Ce lot ne livre pas un format persistant pour `StepResult`, un moteur multijoueur ou une transaction entre plusieurs services.

## 9. Vérification et portage

Les [tests C04a](../tests/test_mechanics.py) exercent le modèle, ses bornes et son indépendance. Les [vecteurs JSON de conformité](../tests/fixtures/c04a-vectors.json) donnent des entrées et des résultats attendus pour préparer une autre implémentation. Leur format de test ne constitue pas un schéma de sauvegarde général.

Un portage conserve les unités, la convention de repère, le moment des impulsions, l'ordre de mise à jour vitesse/déplacement, les refus et la provenance des contributions. Les comparaisons numériques suivent des tolérances annoncées ; le profil ne promet pas l'égalité bit à bit entre tous les langages et toutes les architectures. Aucune implémentation Nim ou ABI native n'est incluse dans cette tranche.

Le raccord à des translations vérifiées et à un appui simple est disponible dans [C04b](C04B_APPUI_ET_DEPLACEMENT.md) : chute admise, contact conservé, réveil sur changement de support et refus sans publication partielle. Des forces, masses et mouvements explicitement reliés suffisent à construire cette preuve. Rotation, frottement général, contraintes articulées, conservation des ressources et constituants propres à un jeu attendent leurs contrats et validations respectifs.
