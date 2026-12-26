# C03a — Liens dirigés et contextualisés

**Statut : première capacité autonome de F10, API expérimentale.** Le module [`noyau.relations`](../noyau/relations.py) représente un ensemble de liens explicites et permet de les consulter. Il fonctionne en Python natif avec la bibliothèque standard, sans navigateur ni GPU.

C03a utilise seulement les contrats F00 d'identité, de nombres rationnels exacts et de JSON borné. Aucun import de l'horloge, de la file de commandes, du protocole de livraison, de l'espace, des agents ou de la physique n'est nécessaire. Un lien peut ainsi relier des identifiants externes d'organisations, de participants ou d'autres objets déclarés par le profil appelant.

## 1. Capacité et responsabilité

La primitive est un **lien identifié, dirigé de sa source vers sa cible, typé et contextualisé**. Ses dimensions sont facultatives. C03a ne déduit jamais le lien réciproque, le contexte, la valeur d'une dimension ou les connaissances des participants.

Cette tranche est statique : elle ne date pas l'existence des liens et ne les fait pas évoluer. Elle ne contient ni promesse, ni interaction exécutée, ni droit d'accès, ni croyance, ni règle sociale universelle. Une vue retournée par l'index décrit les valeurs que l'appelant lui a confiées ; elle n'atteste pas leur vérité ou leur visibilité pour un participant.

L'index ne possède pas un univers d'agents. Une source ou une cible est un `StableId` externe et peut apparaître sans fiche d'agent, carte ou corps physique. L'application choisit et documente les sens des identifiants de types, de contextes et de dimensions.

## 2. API publique minimale

| Valeur | Construction ou lecture | Contrat |
| --- | --- | --- |
| `ScalarScale` | `(id, version, minimum, maximum)` | Définition d'une dimension scalaire abstraite, bornes inclusives exactes |
| `RelationValue` | `(scale, value=None)` | Dimension déclarée ; `None` signifie explicitement inconnue |
| `RelationLink` | `(id, source, target, kind, context, dimensions=())` | Lien dirigé ; les cinq identifiants sont obligatoires |
| `RelationIndex` | `(id, links=(), *, max_links=1024)` | Ensemble immuable et borné de liens, avec index de lecture |
| `RelationIndex.get` | `(link_id)` | Lien identifié ou `None` |
| `RelationIndex.query` | `(*, source=None, target=None, kind=None, context=None)` | Tuple de tous les liens présents correspondant aux filtres |
| `RelationLink.dimension` | `(dimension_id)` | Dimension déclarée ou `None` si elle n'est pas déclarée |
| `RelationIndex.read_dimension` | `(link_id, dimension_id)` | Vue immuable `DimensionReading` avec état explicite |

Les arguments `links` et `dimensions` acceptent un `tuple` ou une `list` Python de type exact. Les listes sont copiées vers des tuples ; conserver ou modifier la liste d'entrée ne change pas la valeur construite. Les générateurs et autres itérables sont refusés afin de connaître leur cardinalité avant le parcours.

`ScalarScale`, `RelationValue`, `RelationLink` et `RelationIndex` proposent `to_wire()` et `from_wire()`. `DimensionReading` est une vue de résultat ; son `to_wire()` fournit un objet JSON de présentation, sans en faire un cinquième schéma de sauvegarde. Aucun rappel applicatif ni module tiers n'est exécuté lors d'une lecture.

## 3. Identité, parallélisme et contexte

**L'identifiant du lien fait autorité.** Deux liens distincts peuvent partager leur source, leur cible, leur type et leur contexte. Ils restent deux faits distincts et apparaissent tous les deux dans une requête. Une lecture de dimension prend donc un identifiant de lien, et non le quadruplet des filtres. Un lien d'un participant vers lui-même est également admis.

Dans une même collection, répéter un identifiant de lien est refusé avec `duplicate_relation`, même lorsque les deux enveloppes sont identiques. La collection n'interprète pas cette répétition comme un rejeu ou une fusion de faits. Un futur protocole d'interaction pourra définir ses propres identités et sa politique de rejeu.

Le contexte est toujours un identifiant fourni par l'application. `context=None` dans une requête signifie « ne pas filtrer le contexte », pas « contexte par défaut ». Créer un lien exige toujours un contexte explicite. Source et cible ont des rôles distincts ; rien n'ajoute automatiquement le lien inverse.

Les liens d'une collection sont triés par `(id.namespace, id.value)`. Les dimensions d'un lien sont triées par les mêmes composantes de leur identifiant de dimension. Ce tri est **un ordre canonique de représentation d'ensembles identifiés**. Il n'exprime aucune priorité, chronologie, causalité ou ordre d'interaction. Les imports acceptent un autre ordre des tableaux puis le normalisent ; ils ne changent aucune identité ni valeur. Une application qui doit préserver un ordre métier devra le représenter explicitement dans un contrat adapté.

## 4. Quatre états distincts

| `DimensionReading.status` | Situation | `scale` | `value` |
| --- | --- | --- | --- |
| `missing_link` | Aucun lien avec cet identifiant | `None` | `None` |
| `undeclared` | Le lien existe, mais ne déclare pas cette dimension | `None` | `None` |
| `unknown` | La dimension est déclarée, sa valeur est inconnue | Échelle déclarée | `None` |
| `known` | La dimension a une valeur connue, y compris zéro | Échelle déclarée | `Fraction` exacte |

Une échelle employée ailleurs dans l'index ne remplit pas une dimension absente. Aucun zéro, minimum, milieu de plage ou état inconnu n'est ajouté par défaut. `RelationValue(scale)` représente volontairement une dimension déclarée inconnue ; omettre cet objet représente une dimension non déclarée.

Le raccourci `link.dimension(id)` retourne un `RelationValue` lorsque la dimension est déclarée. Son résultat `None` et un résultat dont `.value` vaut `None` ont donc des sens différents. `read_dimension` est préférable lorsqu'une interface doit exposer les quatre états sans les confondre.

## 5. Échelles et profil numérique

Cette tranche prend en charge **un profil scalaire rationnel exact**. Une échelle est une définition portant un identifiant sémantique, une version de définition positive et deux bornes inclusives. Il s'agit d'une échelle abstraite, pas d'une unité SI, d'une probabilité ou d'une prescription psychologique. L'application peut par exemple déclarer une dimension sur `[-1, 1]`, mais aucune interprétation de ses valeurs n'est intégrée au module.

Les valeurs acceptées sont des `int` ou `fractions.Fraction` de type exact. Les entiers sont normalisés en fractions ; les flottants, booléens, chaînes numériques et sous-classes Python sont refusés. Le numérateur réduit appartient à `[-2**63, 2**63-1]`, et le dénominateur réduit à `[1, 2**63-1]`. La version de définition appartient à `[1, 2**63-1]`. Les calculs de comparaison restent exacts. Deux bornes égales sont valides et définissent une échelle à valeur unique.

Dans un index, un même couple `(scale.id, scale.version)` doit posséder les mêmes bornes. Des définitions contradictoires sont refusées avec `scale_conflict`. Des versions distinctes d'un même identifiant peuvent coexister dans des liens distincts, sans conversion, comparaison sémantique ou moyenne implicite.

Un lien ne peut toutefois déclarer deux fois le même identifiant de dimension, même sous deux versions différentes : `read_dimension(link_id, dimension_id)` doit rester univoque. Le refus porte alors le code `duplicate_dimension`.

Les catégories sans score, états discrets, ensembles de valeurs, incertitudes et règles d'interprétation sont des possibilités annoncées par [F10](families/F10-relations.md). Elles ne sont pas simulées par des conventions cachées sur les nombres de C03a. Leur ajout demandera un contrat et des vecteurs propres, ainsi qu'une évolution explicite du format si nécessaire.

## 6. Exemple autonome et reprise

Exécuter ce bloc depuis la racine du dépôt ne requiert que Python et le paquet local :

```python
from fractions import Fraction

from noyau import codec
from noyau.contracts import StableId
from noyau.relations import ScalarScale, RelationValue, RelationLink, RelationIndex


def ident(value):
    return StableId("exemple", value)


appreciation = ScalarScale(ident("appreciation"), 1, -1, 1)
a, b = ident("participant-a"), ident("participant-b")
type_lien, contexte = ident("association"), ident("atelier")

inconnu = RelationLink(
    ident("lien-inconnu"), a, b, type_lien, contexte,
    (RelationValue(appreciation),),
)
zero = RelationLink(
    ident("lien-zero"), a, b, type_lien, contexte,
    (RelationValue(appreciation, 0),),
)
sans_dimension = RelationLink(
    ident("lien-sans-dimension"), b, a, type_lien, ident("autre-contexte"),
)
index = RelationIndex(
    ident("relations"), (zero, sans_dimension, inconnu), max_links=8,
)

assert index.read_dimension(ident("absent"), appreciation.id).status == "missing_link"
assert index.read_dimension(sans_dimension.id, appreciation.id).status == "undeclared"
assert index.read_dimension(inconnu.id, appreciation.id).status == "unknown"
lecture = index.read_dimension(zero.id, appreciation.id)
assert (lecture.status, lecture.value) == ("known", Fraction(0))

# Les liens parallèles subsistent ; aucun lien inverse n'est déduit dans ce contexte.
assert tuple(lien.id for lien in index.query(source=a, target=b, context=contexte)) == (
    inconnu.id, zero.id,
)
assert index.query(source=b, target=a, context=contexte) == ()

texte = codec.dumps(index.to_wire())
repris = RelationIndex.from_wire(codec.loads(texte))
assert repris == index
assert codec.dumps(repris.to_wire()) == texte
assert repris.read_dimension(inconnu.id, appreciation.id).status == "unknown"
```

La reprise recrée uniquement les valeurs et index déclarés. Elle n'exécute ni notification, ni interaction, ni remise à niveau temporelle. Pour décrire une configuration différente, l'application construit un nouvel index ; la publication de ce remplacement et la justification des changements appartiennent à son propre port d'intégration. C03a ne fournit pas une nouvelle couche de mutateurs ou de transactions.

## 7. Format d'échange et portage

Les quatre schémas de sauvegarde sont fermés, avec `version: 1` :

| Schéma | Champs supplémentaires obligatoires |
| --- | --- |
| `noyau.relation_scale` | `id`, `definition_version`, `minimum`, `maximum` |
| `noyau.relation_value` | `scale`, `value` |
| `noyau.relation_link` | `id`, `source`, `target`, `kind`, `context`, `dimensions` |
| `noyau.relation_index` | `id`, `max_links`, `links` |

Les champs inconnus ou absents, versions non prises en charge et types approximatifs sont refusés. La version entière du **format** et la chaîne `definition_version` de l'**échelle** ont des rôles distincts. Chaque identifiant suit le contrat F00 `{namespace, value}`. Les bornes et valeurs connues sont encodées comme `{"numerator": "…", "denominator": "…"}`, déjà réduites ; une valeur inconnue est `null`. Les grands entiers restent des chaînes décimales canoniques, y compris `max_links`, afin de préserver les valeurs au-delà de la précision entière des nombres JavaScript.

Chaque dimension embarque la définition complète de son échelle. Ainsi, un lien exporté seul conserve l'information requise pour lire ses valeurs ; aucun registre global caché n'est nécessaire. L'index vérifie la cohérence des définitions lorsqu'elles se rencontrent.

L'encodage canonique est celui de [`noyau.codec`](../noyau/codec.py) : objets aux clés triées, JSON compact et texte UTF-8. Les tableaux de liens et de dimensions suivent le tri décrit plus haut. `to_wire()` crée des dictionnaires et listes nouveaux : leur modification ne modifie jamais la valeur source. L'import vérifie les limites, le format et les invariants avant de retourner une nouvelle valeur. Un échec ne transforme pas un index déjà détenu par l'appelant.

Un portage Nim ou vers un autre langage devra conserver les identités, quatre états, bornes numériques, règles de conflit et vecteurs de résultats. L'organisation en classes Python, dictionnaires et tuples est une implémentation de référence ; elle n'impose ni héritage ni le même stockage dans un autre langage.

## 8. Limites et coût

| Limite | Valeur ou règle |
| --- | --- |
| Liens configurés par index | `max_links`, de 1 à 16 384 ; valeur par défaut 1 024 |
| Dimensions par lien | 0 à 64 |
| Identifiants | Contrat F00 : espace de noms de 1 à 64 caractères et valeur de 1 à 128, alphabet restreint explicite |
| Document JSON complet | Plafonds du codec : 1 048 576 octets UTF-8, 65 536 nœuds, profondeur 32 |
| Conteneur JSON | Au plus 16 384 éléments ; chaînes limitées à 65 536 octets |

Les plafonds de cardinalité et de JSON sont cumulatifs. Le budget du document peut être atteint avant `max_links`, particulièrement si les liens déclarent plusieurs dimensions. `max_links` est une limite d'admission, pas une promesse que ce nombre de liens de toute taille tient dans un document.

La cardinalité des listes ou tuples est contrôlée avant leur copie et le parcours de leurs éléments. La construction borne aussi les octets cumulés des liens avant d'assembler le document entier, puis valide le document complet avec le codec. L'import commence par une validation JSON bornée avant d'interpréter les champs métier. Les limites s'appliquent aux valeurs en mémoire et à leur échange ; il n'existe pas de chemin silencieux acceptant un index impossible à sauvegarder sous ces mêmes plafonds.

Pour `L` liens présents et `D` dimensions déclarées au total, les valeurs et index occupent un espace proportionnel à `L + D`. Quatre index de filtres retiennent des références aux liens ; aucune matrice de toutes les paires de participants n'est créée. La capacité configurée ne préalloue pas autant de cases.

`get` utilise un dictionnaire d'identité. `query` choisit le plus petit groupe correspondant aux filtres fournis, puis vérifie les autres critères sur ce groupe ; ses résultats restent triés par identifiant. Sans filtre, elle retourne le tuple immuable des liens présents. `read_dimension` parcourt au plus les 64 dimensions du lien trouvé. Ces lectures ne sérialisent pas l'index et ne reconstruisent pas sa configuration.

Construction et import font une validation complète et le tri des collections ; export et encodage parcourent toutes les valeurs présentes. Ce chemin est adapté à une tranche statique et ne prétend pas résoudre les coûts d'un historique de mises à jour fréquentes. Ces propriétés structurelles n'établissent aucune latence garantie : la validation sur Chromebook reste à réaliser sur la cible.

## 9. Vérification et suite

Les [tests C03a](../tests/test_relations.py) exercent les quatre états, asymétries, contextes, liens parallèles, conflits de définition, versions, reprises, erreurs de types exacts, immutabilité et frontières de budgets. Ils comparent aussi les requêtes à un parcours exhaustif indépendant et exécutent un exemple dans un interpréteur sans import d'autres familles.

Les [vecteurs JSON portables](../tests/fixtures/c03a-vectors.json) fournissent les liens d'entrée, filtres et résultats attendus explicitement, pour qu'un autre langage puisse les vérifier. Ils couvrent notamment une direction inverse distincte, deux contextes, deux liens parallèles et les quatre états de dimension. Les attentes ne sont pas produites par l'index testé.

```sh
python3 -B -S -m unittest tests.test_relations -v
```

L'évolution C03b pourra composer un avis différé avec des dates distinctes de fait, d'émission et de réception. Cette composition devra laisser la consultation statique utilisable sans horloge et ne pas assimiler réception d'un avis, croyance et droit d'action. Les interactions, règles d'évolution et institutions suivront leurs contrats propres. Aucun constituant du Vaisseau ou d'un village n'est requis pour utiliser ou valider C03a.
