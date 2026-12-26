# C01a — Premières fondations exécutables

**API expérimentale de C01a, introduite en `0.1.0a1` — 26 décembre 2026.** Cette tranche construit des valeurs et un service d’échéances utilisables indépendamment d’un univers. Elle correspond à des parties de F00.1, F01.1–2, F15.1 et F17.1. [C01b](C01B_COMMANDES.md) ajoute ensuite le protocole et les reçus chez un propriétaire ; [C01c](C01C_LIVRAISON_ET_REPRISE.md) fournit leur composition facultative avec reprise commune. La coordination de plusieurs propriétaires métier reste ultérieure.

## 1. Ce qui est disponible

| Module | Responsabilité | Frontière conservée |
| --- | --- | --- |
| `noyau.contracts` | Identités, origine déclarée, bornes entières et erreurs | Aucun registre universel d’entités |
| `noyau.values` | Quantités scalaires exactes et conversions linéaires | Aucun catalogue d’unités, matériau ou modèle physique |
| `noyau.temporal` | Dates, durées, horloges et file d’échéances | Aucune exécution d’effets chez un consommateur |
| `noyau.codec` | Échange JSON strict, borné et reproductible | Aucun stockage ou objet Python arbitraire |

Chaque module utilise la bibliothèque standard. L’import de `noyau` ne charge pas automatiquement les autres modules. Il n’existe aucun import de jeu client, interface graphique, navigateur, service distant ou accélérateur.

Les objets de domaine, propriétés spécialisées et compositions inter-familles arriveront selon le [plan](PLAN_AVANCEMENT.md). Les futurs clients n’imposent aucun champ aux contrats actuels.

## 2. Exécuter et utiliser

Depuis la racine du dépôt, avec Python 3.12 ou ultérieur :

```bash
python3 -m unittest discover -s tests -v
```

Ce parcours ne demande aucune installation ni dépendance de test. L’exécution avec `python3 -S` permet aussi de vérifier le fonctionnement sans chargement des paquets du site Python.

Une installation locale du paquet est facultative. Si `pip` et `setuptools>=70.1` sont déjà disponibles dans l’environnement choisi :

```bash
python3 -m pip install --no-build-isolation --no-deps .
```

`setuptools` sert à construire le paquet, pas à l’utiliser. Cette commande ne publie rien sur un registre. Le choix de licence reste à trancher avant distribution. La matrice CI configurée couvre Python 3.12 et 3.13 sous Linux ; un résultat x86-64 ne certifie pas le Chromebook ARM64. Les résultats effectivement obtenus sont consignés dans le [reçu du lot](../receipts/c01a-2026-12-26.json).

## 3. Identités et origine déclarée

`StableId(namespace, value)` est une valeur immuable. L’espace de noms comporte 1 à 64 caractères ASCII, commence par une lettre minuscule et accepte ensuite lettres minuscules, chiffres, point, tiret et souligné. La valeur comporte 1 à 128 caractères ASCII, commence par une lettre ou un chiffre et accepte ensuite lettres, chiffres, point, tiret, souligné et deux-points.

Sa représentation est `{"namespace":"sample","value":"A-12"}`. Entre valeurs canoniques de type exact `StableId`, l’égalité porte sur ces deux champs. Depuis [C01d](C01D_CORRECTIONS_ET_INSPECTION.md), les consommateurs refusent les sous-classes Python : la classe locale ne doit pas introduire une distinction perdue par ce format. Les valeurs imbriquées suivent la même politique. Un nom affiché, une position ou un index ne remplace pas l’identité. Le type ne génère pas d’IDs et ne garantit pas leur unicité globale : leur allocation et leur non-réattribution appartiennent au fournisseur.

`Origin(kind, source, cause)` identifie une origine sans embarquer un historique récursif. `source` et `cause` sont des `StableId`. Les valeurs de `kind` sont :

| Valeur | Sens déclaré |
| --- | --- |
| `initial` | Entrée issue d’une définition initiale |
| `input` | Entrée adressée par un producteur |
| `event` | Entrée attribuée à un événement identifié |
| `boundary` | Entrée fournie par une frontière explicite du modèle |

La file conserve cette déclaration. Elle ne résout pas la référence externe et ne prouve pas qu’une loi de conservation ou une causalité métier est respectée. Ces obligations appartiennent aux futures capacités concernées ; voir [causalité et provenance](CAUSALITE_ET_PROVENANCE.md).

## 4. Quantités exactes et unités

`Unit(id, dimension, scale=Fraction(1))` définit une unité multiplicative. Sa dimension est une identité opaque ; son échelle est un rationnel strictement positif par rapport à la référence choisie par le fournisseur. Deux dimensions différentes sont incompatibles. Deux définitions différentes rencontrées sous le même ID d’unité sont rejetées.

`Quantity(value, unit)` accepte un entier exact ou un `fractions.Fraction`. Les valeurs signées sont autorisées : les contraintes supplémentaires, par exemple une quantité toujours positive, appartiennent à la capacité consommatrice. Les booléens et les flottants sont refusés, y compris `1.0`.

Les numérateurs réduits sont bornés de `−2^63` à `2^63−1` ; les dénominateurs réduits sont compris entre `1` et `2^63−1`. Les calculs intermédiaires sont exacts. La borne porte sur le résultat publié après réduction : une annulation peut donc rendre représentable un résultat dont un intermédiaire ne tiendrait pas dans 64 bits. Un port natif devra préserver ce comportement sans débordement silencieux.

```python
from fractions import Fraction
from noyau.contracts import StableId
from noyau.values import Quantity, Unit

dimension = StableId("dimension", "sample")
base = Unit(StableId("unit", "base"), dimension)
quadruple = Unit(StableId("unit", "quadruple"), dimension, Fraction(4))

value = Quantity(Fraction(3, 2), quadruple)
converted = value.convert_to(base)
assert converted.value == 6
assert (converted - Quantity(8, base)).value == -2
```

L’addition et la soustraction gardent l’unité de gauche et convertissent explicitement dans leur calcul. L’égalité des objets reste **structurelle** : convertir avant de comparer des quantités exprimées dans des unités distinctes. Les décalages d’origine, l’algèbre dimensionnelle, les vecteurs, les tolérances et les flottants appartiennent à de futures capacités.

À proximité des bornes, changer l’unité de sortie peut changer la représentabilité du résultat. Un futur bilan devra choisir son unité de restitution et son accumulateur avant d’appliquer la borne contractuelle. Une permutation de sommes publiées avec des unités de gauche différentes n’est pas une garantie de cette API.

Les schémas `noyau.unit` et `noyau.quantity`, version entière `1`, encodent les rationnels sous la forme `{"numerator":"3","denominator":"2"}`. Les écritures doivent déjà être réduites. `"01"`, `"+1"`, `"-0"` et les dénominateurs nuls sont refusés.

## 5. Temps logique, sans cadence imposée

`Clock(id, epoch, quantum_seconds=None)` définit une horloge. Son époque est une identité, sans interprétation calendaire implicite. L’hôte doit associer un ID d’horloge à une définition unique ; il n’existe pas encore de registre global détectant toutes les redéfinitions.

Sans `quantum_seconds`, l’horloge possède seulement des tics logiques. Avec un rationnel strictement positif, elle peut convertir une durée en secondes exactement. Il n’existe **aucune valeur par défaut de 1/120 s**. Ce quantum reste un choix possible de profil, comme n’importe quelle autre résolution compatible avec les échanges.

| Opération | Résultat |
| --- | --- |
| `clock.instant(ticks)` | `Instant` lié à cette horloge |
| `clock.duration(ticks)` | `Duration` liée à cette horloge |
| `instant.compare(other)` | `−1`, `0` ou `1` ; autre horloge refusée |
| `clock.add(instant, duration)` | Instant futur, avec vérification de borne |
| `clock.between(start, end)` | Durée non négative ; retour en arrière refusé |
| `clock.duration_from_seconds(exact_value)` | Durée si le nombre de tics est entier, sinon erreur |
| `clock.seconds(duration)` | Rationnel exact si une échelle en secondes existe |

Dans cette première API, tics et durées sont compris entre `0` et `2^63−1`. Les décalages signés, dates antérieures à l’époque, calendriers et conversions entre horloges restent futurs. Une conversion non représentable ne reçoit pas d’arrondi silencieux.

Les enregistrements imbriqués d’horloge, d’instant et de durée appartiennent à la version de leur enveloppe. Les tics sont des chaînes décimales. Ni le nombre d’images affichées ni le temps CPU ne font avancer ces valeurs.

## 6. File d’échéances : préparer, puis confirmer une livraison

`ScheduledItem(id, at, phase, target, kind, payload, origin)` décrit une entrée à livrer. Cible et type sont des identités abstraites ; la bibliothèque ne choisit pas leur comportement. Le payload est une donnée JSON du profil exact, conservée sous forme canonique privée et rendue par copie lors d’une lecture.

`EventQueue(id, clock, max_entries=1024, instant_limit=1024)` possède sa file. Elle attribue un rang croissant à chaque nouvelle identité. L’ordre est **(tic, phase, rang)**. Les phases sont des entiers non négatifs choisis par le profil ; leur signification métier n’est pas fixée ici.

| Opération | Garantie |
| --- | --- |
| `schedule(item)` | Retourne le rang ; même ID et même contenu : rang initial, sans mutation ; autre contenu : `id_conflict` |
| `cancel(id)` | `cancelled`, `delivered` ou `unknown` ; annuler ne défait pas une livraison |
| `query(id)` | Enregistrement immuable, ou `None` |
| `next_boundary()` | Première date encore en attente, ou `None` |
| `preview_until(target, limit)` | Lot proposé sans mutation de file, date ou révision |
| `commit(batch)` | Vérifie la révision et recalcule le lot avant confirmation dans cette seule file |
| `export_state()` | Document neuf, sans effet sur la file |
| `EventQueue.from_state(document)` | Nouvelle instance après validation isolée ; échec sans modification d’une instance existante |

Un lot fournit les enregistrements proposés, la date réellement atteinte, le curseur, la révision et une raison : `target_reached`, `work_limit` ou `instant_limit`. `limit` borne le nombre de livraisons du lot. Il ne borne pas la durée CPU du tri ou de la validation de tout l’historique.

Lorsqu’il reste des entrées admissibles après épuisement du lot, la date atteinte reste celle de la dernière livraison proposée. La file ne prétend pas avoir atteint la cible. La limite par tic persiste entre lots et après reprise : découper une demande ne permet pas de la contourner. Un blocage à ce seuil est un diagnostic ; il appartient à l’hôte de traiter la situation explicitement.

Une nouvelle entrée ne peut viser un tic antérieur au curseur ni une phase passée du tic courant. Une entrée à la phase courante reçoit un rang ultérieur. `target_reached` signifie que les échéances actuellement connues jusqu’à cette cible ont été distribuées ; ce n’est pas la fermeture définitive du tic à toute nouvelle entrée admissible.

```python
from noyau import codec
from noyau.contracts import Origin, StableId
from noyau.temporal import Clock, EventQueue, ScheduledItem

def identifier(value):
    return StableId("example", value)

clock = Clock(identifier("clock"), identifier("epoch"))
queue = EventQueue(identifier("queue"), clock)
item = ScheduledItem(
    identifier("input-1"), clock.instant(5), 0,
    identifier("receiver"), identifier("notification"), {"value": 3},
    Origin("initial", identifier("source"), identifier("definition")),
)
queue.schedule(item)
batch = queue.preview_until(clock.instant(9), limit=1)
assert queue.now.ticks == 0
assert batch.reached.ticks == 9
queue.commit(batch)

saved = codec.dumps(queue.export_state())
restored = EventQueue.from_state(codec.loads(saved))
assert codec.dumps(restored.export_state()) == saved
assert restored.query(item.id).status == "delivered"
```

**Une livraison n’est pas un effet métier accepté.** Aucun callback n’est appelé par la file. Une exception ou une écriture dans un autre objet ne peut pas être annulée par cette file. Le protocole de propriétaire [C01b](C01B_COMMANDES.md) fournit une frontière distincte ; [C01c](C01C_LIVRAISON_ET_REPRISE.md) les relie et conserve un état de protocole explicite entre traitement et acquittement. Le curseur de la file ne prouve pas à lui seul l’avancement de toute une simulation.

## 7. Reprise, limites et diagnostics

La sauvegarde `noyau.event_queue`, version entière `1`, contient l’identité, la définition d’horloge, les plafonds, la révision, le prochain rang, le curseur, le compte courant par tic et tous les enregistrements avec leur statut. Ceux qui sont annulés ou livrés restent présents pour empêcher la réattribution de leurs IDs.

L’import vérifie notamment les rangs continus, l’unicité des IDs, la cohérence du curseur, les entrées en attente dans le passé, les livraisons dans le futur et les plafonds par tic, y compris historiques. Il n’authentifie pas l’auteur d’une sauvegarde et ne reconstitue pas un journal absent.

La file conserve son historique sous plafond. Il n’existe pas de compactage dans C01a. `max_entries` est une borne supérieure, pas une capacité garantie indépendamment de la taille des données. Le codec peut atteindre un de ses plafonds plus tôt. L’admission réserve de la place pour l’allongement des compteurs et des statuts, afin qu’une file acceptée puisse encore être annulée, livrée et exportée jusqu’aux bornes des compteurs. Une saturation refuse la mutation ; elle n’efface aucune ancienne identité.

Le codec accepte seulement `dict` à clés chaînes, `list`, `str`, `int`, `bool` et `None`. Il refuse les flottants, nombres non finis, clés dupliquées, Unicode malformé, cycles et objets arbitraires. L’ordre canonique des clés suit les points de code Unicode ; les textes ne sont pas normalisés.

| Limite du profil JSON | Valeur |
| --- | --- |
| Document UTF-8 | 1 048 576 octets |
| Profondeur des conteneurs | 32 ; conteneur racine = 1 |
| Éléments par conteneur | 16 384 |
| Taille d’une chaîne UTF-8 | 65 536 octets |
| Nombre de nœuds, clés comprises | 65 536 |
| Entiers JSON ordinaires | `−(2^53−1)` à `2^53−1` |

Les grands entiers des contrats utilisent les chaînes définies par leur schéma. Les limites d’octets et de profondeur sont vérifiées avant le parseur standard ; les autres limites sont aussi vérifiées sur les données décodées, sous cette borne globale. Ce profil est volontairement plus restreint que JSON général. Les limites d’interopérabilité et le comportement du parseur sont documentés par la [RFC 8259](https://www.rfc-editor.org/rfc/rfc8259.html) et la [documentation Python 3.12](https://docs.python.org/3.12/library/json.html#standard-compliance-and-interoperability).

Les erreurs lèvent `ContractError`, dérivée de `ValueError`, avec un champ `.code`. Le client branche sur ce code, pas sur le texte explicatif. Exemples : `invalid_integer`, `integer_range`, `incompatible_dimension`, `unit_conflict`, `clock_mismatch`, `unrepresentable_time`, `id_conflict`, `past_event`, `stale_revision`, `invalid_batch`, `capacity_exceeded`, `unsupported_schema` et les diagnostics `json_*`. Les champs inconnus des enregistrements versionnés sont refusés dans cette première version.

## 8. Vérification et limites de la preuve

Les tests couvrent les conversions et dépassements, le rejet des types ambigus, les lectures sans effet, l’isolation des données, l’ordre des livraisons, l’annulation, les lots altérés ou périmés, les budgets, la capacité et la reprise. Des [vecteurs JSON](../tests/fixtures/c01a-vectors.json) donnent des résultats attendus indépendamment des classes Python pour préparer un futur port.

Les mêmes opérations et frontières de confirmation donnent le même état canonique discret. Une autre partition en lots conserve l’ordre et le contenu des livraisons, mais peut changer le nombre de révisions techniques : ce compteur ne doit pas servir de temps simulé. La preuve actuelle est locale à Python ; aucune conformité multilangage ni validation de modèle physique ou social n’est revendiquée.

Le prototype est séquentiel. Il trie les entrées pertinentes et vérifie un document complet avant mutation. Son coût dépend de l’historique et des payloads conservés, pas du nombre de tics vides entre deux échéances. Il convient à la validation de ces contrats ; les volumes et latences acceptables sur Chromebook restent à mesurer avant optimisation.

La tranche [C01b](C01B_COMMANDES.md) porte sur les intentions, révisions et résultats chez un propriétaire abstrait. La convergence minimale de la file et du propriétaire est décrite dans [C01c](C01C_LIVRAISON_ET_REPRISE.md). Les composants de domaine et les applications suivront leurs propres critères de maturité.
