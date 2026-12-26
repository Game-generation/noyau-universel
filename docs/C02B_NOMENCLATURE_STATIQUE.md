# C02b — Nomenclature statique et bilan de propriétés additives

**Statut : tranche exécutable autonome, schémas v1.** Cette micro-brique décrit des instances déjà déclarées, leur composition et les références qui les désignent. Son bilan additionne exactement les contributions connues d’un ensemble d’instances, une seule fois par identité. Il indique celles dont la contribution manque.

Elle réalise la première preuve de [F03 — Matière, objets, stocks et assemblages](families/F03-matiere.md) : deux vues désignent une même pièce, un assemblage la possède avec une autre pièce, puis leur sélection commune conserve un compte unique. Elle importe uniquement les contrats F00, les quantités exactes et le codec JSON. Elle n’exige ni espace, ni horloge, ni file, ni propriétaire de commandes.

## 1. Ce qui est déclaré

Une instance est identifiée, porte une origine déclarée et peut annoncer des contributions propres. Une instance qui référence des enfants devient un assemblage dans cette nomenclature. Il n’existe pas de classe obligatoire pour un type de bâtiment, d’équipement ou de matériau.

La construction de `Nomenclature` valide une description. Elle ne crée aucune matière, n’utilise aucun stock, n’achète aucune pièce et n’établit aucun coût ou délai de fabrication. Elle ne prouve pas qu’un assemblage a été réalisé. Une référence vers une pièce absente est refusée ; aucune instance ne se matérialise pour compléter la description.

`Origin` indique d’où provient la déclaration. L’exemple initial emploie `Origin("initial", source, cause)` avec une source et une configuration identifiées. Les autres origines F00 restent admissibles pour une description fournie par une application. Aucune histoire causale, consommation de ressources ou autorisation n’est déduite de ce champ.

## 2. Contrats publics

Le module est `noyau.assemblies`. Tous les objets de valeur sont immuables. Les collections d’entrée acceptent une liste ou un tuple, puis sont copiées et normalisées en tuples ; les itérateurs et ensembles sont refusés. Les constructions et exports C02b exigent les types canoniques exacts : une sous-classe ne peut pas ajouter des champs locaux qui disparaîtraient à la reprise. La spécialisation passe par composition avec les valeurs exposées.

| Objet | Champs nécessaires | Champs facultatifs et sens |
| --- | --- | --- |
| `AdditiveProperty` | `id`, `dimension` | `definition_version=1`, `allow_negative=False` ; déclare explicitement qu’une propriété peut être additionnée dans ce profil |
| `Contribution` | `property_id`, `quantity` | Une seule contribution par propriété et par instance ; `quantity` est une `Quantity` F00 |
| `Component` | `id`, `origin` | `own_contributions=()`, `children=()` ; les enfants sont des identifiants d’instances déclarées |
| `ViewReference` | `id`, `component_id` | Une référence sans possession ni contribution propre |
| `Nomenclature` | `id`, `properties`, `components` | `views=()` ; registre immuable de propriétés, instances et vues |
| `Balance` | Identités du catalogue et de la propriété, sélection, instances visitées, somme connue et contributions manquantes | `complete` et `total` sont calculés à partir des champs déclarés du rapport |

Une propriété n’est jamais agrégée simplement parce qu’elle existe. Elle doit avoir une définition `AdditiveProperty`. Cette définition exprime un contrat choisi par l’application, avec sa dimension et sa politique de signe ; elle ne constitue pas une démonstration d’additivité. Une température, une résistance ou une forme ne deviennent donc pas des sommes par convention implicite. Cette tranche ne contient pas de loi de mélange, de centre de masse ou de matrice d’inertie.

Par défaut, toute contribution négative est refusée. `allow_negative=True` convient à une grandeur additive signée explicitement définie. Employer ce réglage pour un solde abstrait ne rend pas une masse négative physiquement justifiée.

Les identifiants des propriétés, des instances et des vues appartiennent à trois registres typés. Chacun impose l’unicité dans son registre ; cette tranche ne fournit pas de registre global d’identités de l’application. L’hôte reste responsable de leur non-réaffectation et doit conserver l’identité de la description à laquelle un résultat se réfère.

## 3. Propriété propre, descendants et absence

`Component.own_contributions` décrit uniquement la part propre de l’instance. Les descendants s’ajoutent lors du bilan. Une contribution de 7 unités sur un parent et de 3 sur son enfant donne donc 10 unités lorsque le parent est sélectionné. La contribution du parent n’est jamais interprétée comme un total préalablement calculé incluant cet enfant.

Cette convention rend explicite la part encore non détaillée d’un assemblage. Si l’application détaille ultérieurement cette part en plusieurs instances, elle doit proposer une nouvelle description cohérente : retirer la quantité de la part propre, puis la répartir entre les nouvelles instances. C02b ne réalise pas cette transformation et n’affirme pas que deux descriptions successives conservent leurs quantités.

| Situation | Interprétation et résultat |
| --- | --- |
| Contribution présente et égale à zéro | Quantité connue, égale à zéro ; ne rend pas le bilan incomplet |
| Propriété omise dans `own_contributions` | Contribution propre inconnue ; l’identifiant figure dans `missing_ids` |
| Groupement avec enfants et sans contribution propre | Sa part propre reste inconnue, même si les enfants sont tous renseignés |
| Groupement purement structurel, sans part propre | L’hôte déclare explicitement une contribution nulle pour la propriété concernée |
| Identifiant de composant absent du catalogue | Une sélection, une composition ou une vue le référençant est refusée |
| Sélection vide d’une propriété déclarée | Somme nulle, aucun manque, bilan complet |

Le résultat expose toujours `known_total`, somme des contributions disponibles dans l’unité demandée. `complete` vaut `False` dès qu’une contribution propre manque ; `total` vaut alors `None`. Il faut donc consulter `total` ou `complete` avant d’utiliser le résultat comme quantité totale. La somme connue n’est pas une estimation des contributions manquantes.

## 4. Possession exclusive et vues multiples

La composition forme une forêt : chaque enfant a au plus un parent, tous les enfants sont déclarés et aucun cycle n’est admis. Une même identité enfant répétée dans un parent est également refusée. Cette possession structurelle ne représente ni un droit social, ni une relation économique, ni une contrainte spatiale.

Plusieurs `ViewReference` peuvent viser la même instance. Elles ne deviennent pas des parents et n’ajoutent aucune quantité. Il peut s’agir de deux points de vue abstraits, de deux entrées d’inspection ou, dans une intégration ultérieure, de deux faces d’une interface. Cette preuve ne dépend pas de la représentation spatiale de ces faces.

`balance(root_ids, property_id, output_unit)` parcourt l’union des sous-arbres sélectionnés. Une identité répétée dans la sélection ne se multiplie pas. Sélectionner à la fois un ancêtre et un descendant ne duplique pas le descendant. Sélectionner seulement un enfant n’ajoute pas la contribution propre de son parent.

`Balance.roots` contient les identifiants sélectionnés, triés et dédupliqués. Un descendant explicitement demandé y reste présent même si un ancêtre a aussi été sélectionné. `Balance.component_ids` indique l’union réellement visitée. À l’inverse, `Nomenclature.roots()` renvoie les racines structurelles de toute la forêt.

## 5. Calcul exact et unités

L’appelant choisit toujours l’unité du résultat. Chaque contribution doit avoir la dimension de la propriété demandée ; les unités n’effectuent que des conversions multiplicatives. Une conversion masse/volume ou une conversion affine de température exigerait un autre contrat.

Pour chaque instance renseignée, le calcul ajoute la quantité multipliée par l’échelle de son unité, puis divisée par celle de l’unité de sortie. L’accumulation emploie des rationnels exacts. Aucune quantité intermédiaire n’est publiée : un terme converti peut dépasser la borne portable et être compensé par un autre terme autorisé avant le résultat final.

Comme F00, le résultat réduit doit avoir un numérateur dans l’intervalle des entiers signés sur 64 bits et un dénominateur positif au plus égal à `2**63 - 1`. Un dépassement final est refusé avec `integer_range`. L’appel ne renvoie alors aucun bilan et ne modifie pas le catalogue. Le choix d’une autre unité peut rendre un résultat représentable ; il relève de l’appelant et n’est pas effectué silencieusement.

L’identité d’une unité doit avoir une définition cohérente partout où elle est rencontrée. Le catalogue refuse deux dimensions ou deux échelles différentes sous le même identifiant, même dans des propriétés distinctes. Une unité de sortie contradictoire est également refusée, y compris pour une sélection vide. Les appels ne créent pas de registre mutable d’unités : la cohérence entre plusieurs catalogues ou entre des appels sans définition commune reste une responsabilité de l’hôte.

## 6. Exemple exécutable : deux vues, une seule pièce

Ce code s’exécute depuis la racine du dépôt, avec Python 3.12 ou ultérieur et sa bibliothèque standard :

```python
from fractions import Fraction

from noyau.assemblies import (
    AdditiveProperty, Component, Contribution, Nomenclature, ViewReference,
)
from noyau.contracts import Origin, StableId
from noyau.values import Quantity, Unit


def sid(value):
    return StableId("demo-c02b", value)


mass = AdditiveProperty(sid("mass"), sid("mass-dimension"))
kg = Unit(sid("kg"), mass.dimension)
g = Unit(sid("g"), mass.dimension, Fraction(1, 1000))
origin = Origin("initial", sid("author"), sid("configuration-1"))

panel = Component(
    sid("panel"), origin,
    (Contribution(mass.id, Quantity(2, kg)),),
)
support = Component(
    sid("support"), origin,
    (Contribution(mass.id, Quantity(500, g)),),
)
frame = Component(
    sid("frame"), origin,
    (Contribution(mass.id, Quantity(1, kg)),),
    (panel.id, support.id),
)
front = ViewReference(sid("front"), panel.id)
back = ViewReference(sid("back"), panel.id)

catalogue = Nomenclature(
    sid("description-1"), (mass,), (frame, panel, support), (front, back),
)
selection = (
    catalogue.resolve_view(front.id).id,
    catalogue.resolve_view(back.id).id,
    frame.id,
    frame.id,
)
report = catalogue.balance(selection, mass.id, kg)
assert report.total == Quantity(Fraction(7, 2), kg)
assert len(report.component_ids) == 3
assert report.missing_ids == ()
assert catalogue.parent_of(panel.id) == frame.id
assert Nomenclature.from_state(catalogue.export_state()) == catalogue

unknown = Component(sid("unknown"), origin)
partial = Nomenclature(sid("description-2"), (mass,), (panel, unknown))
incomplete = partial.balance(partial.roots(), mass.id, kg)
assert incomplete.known_total == Quantity(2, kg)
assert incomplete.total is None
assert incomplete.missing_ids == (unknown.id,)
```

La première somme est `1 + 2 + 500/1000 = 7/2 kg`. Les deux vues et les répétitions de sélection n’ajoutent aucune instance. Le second catalogue montre qu’une masse omise ne devient pas automatiquement nulle.

## 7. Inspection, formats et traçabilité

`component(id)`, `definition(id)` et `view(id)` renvoient la valeur immuable trouvée ou `None`. `resolve_view(id)` exige une vue connue et renvoie le composant visé. `parent_of(id)` renvoie le parent ou `None` pour une racine ; un composant inconnu est une erreur distincte. Ces inspections utilisent les index en mémoire sans sérialisation ni exécution de règles de domaine.

Les exports produisent des dictionnaires et des listes neufs, sans alias mutable vers le catalogue ou le rapport. L’import contrôle toutes les références et règles sémantiques ; un document importé n’est jamais considéré valide au seul motif qu’il porte un nom de schéma connu.

| Schéma v1 | Champs métier, en plus de `schema` et `version` |
| --- | --- |
| `noyau.additive_property` | `id`, `dimension`, `definition_version`, `allow_negative` |
| `noyau.component_contribution` | `property_id`, `quantity` |
| `noyau.component` | `id`, `origin`, `own_contributions`, `children` |
| `noyau.component_view` | `id`, `component_id` |
| `noyau.nomenclature` | `id`, `properties`, `components`, `views` |
| `noyau.assembly_balance` | `catalogue_id`, `property_id`, `roots`, `component_ids`, `known_total`, `missing_ids` |

Tous les champs indiqués sont présents dans le format, y compris les listes vides. Les formats sont fermés : champ manquant, champ supplémentaire, mauvais schéma et version inconnue sont refusés. `version` est l’entier JSON `1` ; `definition_version` est une chaîne décimale canonique. Les rationnels et les unités utilisent les formats F00. Les flottants et sous-types Python ne sont pas convertis implicitement.

Le catalogue emploie `export_state()` et `from_state()`. Les autres valeurs emploient `to_wire()` et `from_wire()`. Les collections sont triées par `(namespace, value)` lors de la construction ; deux descriptions admissibles ne différant que par leur ordre d’entrée ont le même export canonique. L’import accepte des listes non triées puis les normalise.

Un bilan permet de retrouver ses déclarations dans le catalogue immuable identifié, avec sa propriété, son unité de sortie, sa sélection et ses éventuels manques. Importer un rapport vérifie sa forme, ses bornes et l’inclusion de ses racines et manques dans ses composants. Il vérifie également que sélection et ensemble visité sont simultanément vides ou non, et que la somme connue vaut zéro lorsqu’aucune contribution n’est connue, sélection vide comprise. Cela ne recalcule pas une somme comportant des contributions connues et n’authentifie pas ses sources : pour contrôler un résultat reçu, importer le catalogue correspondant et refaire `balance`.

## 8. Bornes, coût CPU et dépendances

| Limite du profil C02b | Maximum |
| --- | ---: |
| Propriétés déclarées | 64 |
| Composants déclarés | 4 096 |
| Contributions propres par composant | 64 |
| Contributions propres dans tout le catalogue | 4 096 |
| Enfants déclarés par composant | 4 096 |
| Vues déclarées | 8 192 |
| Entrées de sélection avant déduplication | 8 192 |

Les longueurs sont contrôlées avant le parcours de leurs contenus. Les descriptions et les bilans publiés doivent aussi respecter toutes les limites du codec partagé : 1 048 576 octets JSON, profondeur de conteneurs 32, 16 384 entrées par conteneur, 65 536 nœuds avec les clés et 65 536 octets par chaîne. Ces contraintes se cumulent : les maxima du tableau ne garantissent pas qu’une combinaison donnée tienne dans le budget JSON.

Avant de construire l’arbre JSON global d’un catalogue ou d’un bilan, les entrées déjà bornées sont encodées séparément et leur taille cumulée sert de borne inférieure. Le dépassement interrompt la matérialisation. Un contrôle complet du document valide ensuite les enveloppes, séparateurs, profondeurs et nombres de nœuds. Ce contrôle n’utilise pas le cache d’exécution C01e.

La composition est parcourue itérativement. Une chaîne profonde de 1 200 instances est exercée par les tests sans récursion de graphe ; le format reste une liste plate d’instances avec des identifiants d’enfants. Les index d’identité servent les inspections et la recherche du parent. Le bilan visite chaque instance sélectionnée une seule fois, cherche sa contribution dans au plus 64 propriétés, puis trie son rapport. Le coût arithmétique dépend aussi de la taille des rationnels intermédiaires.

Cette tranche privilégie une frontière de description claire : la construction et le calcul d’un rapport échangeable valident leurs données JSON. Elle ne revendique pas un coût constant par bilan, ne conserve aucun cache de sous-arbres et ne se présente pas comme une boucle physique à haute fréquence. Des mesures et une politique de cache spécifique pourraient suivre un besoin concret de l’hôte.

Aucune dépendance externe, aucun GPU, aucune fenêtre et aucun réseau ne sont nécessaires. L’import n’entraîne pas celui de `temporal`, `commands`, `delivery`, `spatial` ou `relations`. Des identifiants, tableaux, rationnels et schémas fermés permettent un autre langage ; ce lot ne fournit pas encore d’implémentation Nim ni d’ABI.

## 9. Vérification et suites possibles

Le test ciblé s’exécute par `python3 -B -S -m unittest tests.test_assemblies -v`. Il couvre notamment la preuve à deux vues, la sélection d’un parent avec son descendant, les propriétés manquantes, les unités contradictoires, les débordements finaux avec compensation intermédiaire, les cycles, la double possession, les alias mutables, l’admission des documents et l’indépendance d’import.

[Les vecteurs JSON](../tests/fixtures/c02b-vectors.json) comprennent cinq bilans aux résultats calculés séparément de l’implémentation et trois catalogues refusés : double possession, cycle et définition contradictoire d’unité. Ils fournissent les données complètes et les valeurs attendues pour une future traduction. Les résultats attendus ne sont pas produits par `Nomenclature.balance`.

La suite de F03 peut ajouter des définitions réutilisables, des stocks, des attaches, une proposition de montage ou une modification de composition. Chaque ajout devra conserver une autorité unique sur les quantités et établir les garanties de son propre point d’engagement. Une nomenclature valide ne vaut pas réservation ni construction réussie. Le placement spatial, l’évolution dans le temps, les droits sociaux et la mécanique s’ajoutent par des contrats explicites lorsque l’usage les demande.
