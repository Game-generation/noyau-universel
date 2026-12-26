# C03b — Avis différés et effets de réception

**API expérimentale introduite en `0.1.0a15` — 26 décembre 2026.** C03b représente une assertion attribuée, son envoi à un destinataire et sa réception à une date logique explicite. Une règle facultative peut modifier les données de ce destinataire lors de la réception. La sauvegarde conserve les avis en transit et les résultats déjà produits.

Cette livraison couvre une tranche de F08.1–2 et un premier raccord à F10.2. Elle fonctionne sur CPU, en Python natif avec la bibliothèque standard. Perception, croyances, réputation collective, droits de divulgation et mémoire avec oubli restent des capacités distinctes.

## 1. Trois composants et une autorité de publication

| Module | Responsabilité | Dépendances utiles |
| --- | --- | --- |
| [`noyau.information`](../noyau/information.py) | Assertions, avis immuables et modèle de réception | Identités/provenance F00, dates F01, protocole de propriétaire C01b |
| [`noyau.information_delivery`](../noyau/information_delivery.py) | Planification, livraison et reprise commune d’une file et d’une boîte de réception | `EventQueue`, `CommandOwner` et le modèle de réception |
| [`noyau.information_relations`](../noyau/information_relations.py) | Interprétation relationnelle facultative d’un avis reçu | C03b et les valeurs statiques C03a |

Un index relationnel C03a reste utilisable sans information ni horloge. Une boîte de réception peut fonctionner sans relation, agent, corps, carte ou rendu. Le contenu d’un avis n’écrit pas directement dans l’objet dont il parle : la règle déclarée n’a autorité que sur les données du propriétaire qui l’exécute.

`NoticeDelivery` possède des copies privées de ses composants. Il publie ensemble la réception, les données éventuellement modifiées, le reçu et l’acquittement de la file. Il ne coordonne pas plusieurs propriétaires, un fichier externe, un envoi réseau ou des effets produits par un rappel applicatif. L’hôte sérialise ses appels et assure le stockage durable de ses exports.

## 2. Les dates ne désignent pas la même chose

| Champ | Sens |
| --- | --- |
| `Assertion.at` | Date du fait ou de l’observation rapportée |
| `Notice.emitted_at` | Date d’émission déclarée de cet avis |
| `Notice.receive_at` | Date logique choisie pour sa réception |

Le profil exige une même horloge et `at <= emitted_at <= receive_at`. Il accepte un délai nul. Il ne lit pas l’heure murale et n’impose aucune conversion en secondes. L’hôte choisit le délai ; aucune vitesse de messager, distance, bande passante ou portée de capteur n’est déduite.

La date du fait rapporté ne certifie pas sa vérité. L’assertion peut être exacte, erronée ou contestée ; son origine reste disponible sans que C03b tranche. Les identifiants `subject`, `kind` et `context` sont des références déclarées par l’application. Un relais peut être l’émetteur d’un avis sans être la source initiale de l’assertion.

La cible de `deliver_next(target)` est un horizon de travail. Un avis prévu à 5 et traité avec une cible de 100 est reçu au tic logique 5. Après cette livraison, la frontière acquittée est 5 ; atteindre 100 exige de traiter les autres avis dus, puis d’appeler `advance_to(100)`. Le temps machine nécessaire à l’appel n’est pas une quatrième date de simulation.

## 3. Valeurs et modèle de réception

| API | Usage |
| --- | --- |
| `Assertion(id, subject, kind, context, content, at, origin)` | Déclarer une assertion attribuée, avec contenu JSON borné |
| `Notice(id, assertion, sender, recipient, emitted_at, receive_at, origin)` | Déclarer un envoi identifié vers un seul destinataire |
| `ReceptionRule(id, version, receive, validate_data, parameters=None)` | Déclarer une règle facultative sur les données de réception |
| `make_inbox_model(rule=None)` | Construire le modèle destiné à `CommandOwner` |
| `inbox_state(recipient, clock_id, *, data=None, max_notices=128, rule=None)` | Préparer un état initial vide avec son destinataire, son horloge et ses plafonds |

`Assertion` et `Notice` sont immuables et proposent `to_wire()` / `from_wire()`. Lire `Assertion.content` rend une copie JSON ; modifier cette copie ou le dictionnaire d’origine ne modifie pas l’assertion.

La règle reçoit `receive(data, notice)`. Elle retourne `Accept(new_data, result)` ou `Reject(code, details)`. Son validateur vérifie les données et retourne `None`, sans les modifier. Le code de la règle et ses dépendances capturées sont du code de confiance : le manifeste nomme l’identité, la version et les paramètres, mais ne prouve ni la pureté du programme ni son authenticité. Tout paramètre qui influence le calcul doit correspondre au manifeste déclaré.

Le modèle `make_inbox_model` ne possède pas une horloge courante. Utilisé avec un ordonnanceur hôte, il revient à celui-ci de ne déclencher la capacité de réception qu’à la date admise. `NoticeDelivery` fournit cette vérification dans la composition livrée.

### Exemple autonome : valeurs et aller-retour

```python
from noyau import codec
from noyau.contracts import Origin, StableId
from noyau.information import Assertion, Notice
from noyau.temporal import Clock


def ident(value):
    return StableId("exemple", value)


clock = Clock(ident("horloge"), ident("origine-temps"))
source, destinataire = ident("source"), ident("destinataire")
contenu = {"etat": "ouvert"}
assertion = Assertion(
    ident("assertion-1"), ident("objet-observe"), ident("observation"),
    ident("contexte"), contenu, clock.instant(1),
    Origin("input", source, ident("observation-1")),
)
avis = Notice(
    ident("avis-1"), assertion, source, destinataire,
    clock.instant(2), clock.instant(5),
    Origin("event", source, assertion.id),
)
contenu["etat"] = "ferme"
copie = assertion.content
copie["etat"] = "inconnu"
assert assertion.content == {"etat": "ouvert"}
assert (avis.assertion.at.ticks, avis.emitted_at.ticks, avis.receive_at.ticks) == (1, 2, 5)
texte = codec.dumps(avis.to_wire())
assert Notice.from_wire(codec.loads(texte)) == avis
```

## 4. Livraison bornée et lecture du destinataire

`NoticeDelivery(id, queue, owner)` assemble une file fraîche et un propriétaire fraîchement construit avec le modèle de boîte de réception. Un seul destinataire est associé à cette composition. La reprise d’un historique utilise `NoticeDelivery.from_state(snapshot, model)` ; on ne reconstruit pas deux historiques séparés en supposant qu’ils concordent.

| Opération | Résultat et frontière |
| --- | --- |
| `schedule(notice, phase=0)` | Planifier l’avis à `notice.receive_at`, sans le révéler dans les lectures reçues |
| `deliver_next(target)` | Recevoir au plus un avis dû ; retourner son `AcceptedReceipt`, ou `None` |
| `cancel(notice_id)` | Annuler un avis encore en transit selon les règles de la file |
| `advance_to(target)` | Avancer un intervalle sans avis restant à traiter avant ou à la cible |
| `received()` | Lire le tuple immuable des avis reçus, dans l’ordre de réception |
| `received_notice(notice_id)` | Lire un avis reçu par identité, ou `None` |
| `receipt(notice_id)` | Lire son résultat conservé, ou `None` |
| `query_state()` | Lire destinataire, avis reçus, copie des données, révision et frontière acquittée |
| `query_progress(target=None)` | Inspecter la prochaine échéance et les blocages connus, sans recevoir d’avis |
| `export_state()` / `from_state(snapshot, model)` | Exporter ou restaurer la composition cohérente |

`query_state()` rend `recipient`, `received`, `data`, `owner_revision` et `acknowledged_until`. Ce résultat est une vue Python, pas le schéma de sauvegarde. Les opérations de lecture n’exécutent pas la règle de réception et ne font pas avancer le temps. Le statut `ready` de `query_progress` constate seulement les conditions de file déjà connues ; il ne garantit pas que la règle ou le résultat composé tiendra dans les budgets lors de l’appel suivant.

La vue `received()` exclut les avis en transit. La file, le diagnostic de progression et l’export complet appartiennent à l’hôte ; ils peuvent révéler le travail prévu. Cette séparation de vues n’est pas une frontière de sécurité entre programmes Python. Un jeu à connaissances limitées transmet aux agents la vue appropriée, pas le snapshot complet du monde.

### Exemple autonome : transit, reprise et réception unique

```python
from noyau import codec
from noyau.commands import CommandOwner
from noyau.contracts import Origin, StableId
from noyau.information import Assertion, Notice, inbox_state, make_inbox_model
from noyau.information_delivery import NoticeDelivery
from noyau.temporal import Clock, EventQueue


def ident(value):
    return StableId("exemple", value)


clock = Clock(ident("horloge"), ident("origine-temps"))
source, destinataire = ident("source"), ident("destinataire")
model = make_inbox_model()
owner = CommandOwner(
    ident("boite"), model, inbox_state(destinataire, clock.id, max_notices=8),
    Origin("initial", ident("hote"), ident("configuration")), max_receipts=8,
)
delivery = NoticeDelivery(
    ident("livraison"), EventQueue(ident("file"), clock, max_entries=8), owner,
)
assertion = Assertion(
    ident("assertion-1"), ident("objet"), ident("observation"), ident("contexte"),
    {"etat": "ouvert"}, clock.instant(1),
    Origin("input", source, ident("observation-1")),
)
avis = Notice(
    ident("avis-1"), assertion, source, destinataire,
    clock.instant(2), clock.instant(5), Origin("event", source, assertion.id),
)
rang = delivery.schedule(avis)
assert delivery.schedule(avis) == rang
assert delivery.deliver_next(clock.instant(4)) is None
assert delivery.received() == ()
assert delivery.received_notice(avis.id) is None

# Le fichier ou la base de sauvegarde relève de l'hôte.
texte = codec.dumps(delivery.export_state())
repris = NoticeDelivery.from_state(codec.loads(texte), model)
recu = repris.deliver_next(clock.instant(100))
assert recu is not None
assert repris.received() == (avis,)
assert repris.received_notice(avis.id) == avis
assert repris.receipt(avis.id) == recu
assert recu.result["effect"]["status"] == "none"
assert repris.query_state()["acknowledged_until"] == clock.instant(5)
assert repris.deliver_next(clock.instant(100)) is None
assert repris.query_state()["owner_revision"] == 1
repris.advance_to(clock.instant(100))
assert repris.query_state()["acknowledged_until"] == clock.instant(100)
```

## 5. Une commande construite à l’arrivée

Un avis en transit conserve son identité, son contenu et ses trois dates. Il ne prédit pas la révision que la boîte aura lors de son arrivée. Quand il devient la prochaine réception admissible, `NoticeDelivery` construit une commande pour la révision courante du propriétaire. La commande porte une origine `Origin("event", delivery.id, notice.id)` ; les origines de l’assertion et de l’avis restent dans l’enveloppe reçue.

Cette règle permet de planifier plusieurs avis dont l’ordre de réception diffère de l’ordre d’émission. Elle ne modifie pas [C01c](C01C_LIVRAISON_ET_REPRISE.md) : `ScheduledCommands` conserve toujours la révision attendue de chaque commande figée à sa planification. C03b planifie une information à recevoir, pas une commande métier déjà adressée à une ancienne révision.

L’ordre est celui de la file C01 : date de réception, phase, puis rang d’admission. L’hôte choisit les phases ; le module ne déduit aucune priorité d’un nom d’émetteur. Une seule réception est traitée par appel, et le quota de la file à un même tic reste applicable.

### Exemple autonome : l’avis envoyé plus tard arrive en premier

```python
from noyau.commands import CommandOwner
from noyau.contracts import Origin, StableId
from noyau.information import Assertion, Notice, inbox_state, make_inbox_model
from noyau.information_delivery import NoticeDelivery
from noyau.temporal import Clock, EventQueue


def ident(value):
    return StableId("exemple", value)


clock = Clock(ident("horloge"), ident("origine-temps"))
source, destinataire = ident("source"), ident("destinataire")
model = make_inbox_model()
owner = CommandOwner(
    ident("boite"), model, inbox_state(destinataire, clock.id, max_notices=8),
    Origin("initial", ident("hote"), ident("configuration")), max_receipts=8,
)
delivery = NoticeDelivery(
    ident("livraison"), EventQueue(ident("file"), clock, max_entries=8), owner,
)


def avis(numero, emission, reception):
    assertion = Assertion(
        ident("assertion-" + numero), ident("objet"), ident("observation"),
        ident("contexte"), {"message": numero}, clock.instant(1),
        Origin("input", source, ident("observation-" + numero)),
    )
    return Notice(
        ident("avis-" + numero), assertion, source, destinataire,
        clock.instant(emission), clock.instant(reception),
        Origin("event", source, assertion.id),
    )


lent, rapide = avis("lent", 2, 9), avis("rapide", 3, 6)
delivery.schedule(lent)
delivery.schedule(rapide)
premier = delivery.deliver_next(clock.instant(20))
second = delivery.deliver_next(clock.instant(20))
assert (premier.command.id, second.command.id) == (rapide.id, lent.id)
assert (premier.before_revision, second.before_revision) == (0, 1)
assert delivery.received() == (rapide, lent)
assert delivery.query_state()["acknowledged_until"] == clock.instant(9)
```

## 6. Réception, effet refusé et erreur sont distincts

| Situation | Avis reçu | Données métier | Résultat |
| --- | --- | --- | --- |
| Aucune règle | Oui | Inchangées | `effect.status == "none"` |
| La règle retourne `Accept` | Oui | Données proposées et validées | `effect.status == "accepted"` |
| La règle retourne `Reject` | Oui | Données précédentes conservées | `effect.status == "refused"` |
| Contrat invalide, exception ou budget bloquant la publication | Non | Inchangées | Erreur ; avis encore en transit |

Un refus d’effet n’efface donc pas l’information reçue. Le reçu extérieur est un `AcceptedReceipt` parce que la réception a eu lieu ; son champ `result.effect` indique séparément ce que la règle en a fait. Sa structure est `{notice_id, received_at, effect}`, avec `effect = {status, rule, result}`. Le résultat interne contient celui de `Accept`, celui de `Reject.to_wire()`, ou `None` en l’absence de règle.

La réception et son acquittement sont préparés puis publiés ensemble. C03b n’expose pas de phase intermédiaire « effet publié, acquittement à faire ». C01c conserve ce protocole distinct pour les usages qui en ont besoin. Une exception ne crée pas de réception terminale et peut nécessiter une correction de configuration ou une annulation explicite par l’hôte.

La déduplication porte sur **l’identité de l’avis**. Planifier à nouveau exactement la même enveloppe retrouve l’entrée conservée ; réutiliser cette identité pour une autre enveloppe est un conflit. Un avis annulé conserve son identité et ne redémarre pas par répétition de `schedule` ; une nouvelle tentative exige un nouvel identifiant. Deux avis portant deux identités différentes peuvent relayer la même assertion : C03b ne les confond pas et la règle choisie doit traiter cette situation si son effet dépend du fait d’origine plutôt que de chaque réception.

Une identité d’assertion conserve aussi sa définition dans l’historique local : un second avis peut transporter la même assertion exacte, mais ne peut pas réattribuer son identifiant à un contenu, une date ou une provenance différente. Le contrôle inclut les avis en transit et annulés de la composition. Deux sources peuvent toujours fournir des assertions contradictoires avec des identités distinctes ; aucun registre global n’est créé.

## 7. Effet relationnel facultatif

`relation_delta_rule(id, version, *, assertion_kind, context, link_id, scale, delta)` construit une règle versionnée qui ajoute un delta rationnel exact à **une dimension déjà connue d’un lien explicitement désigné**. Les données de la boîte sont alors un `RelationIndex.to_wire()`.

Le type et le contexte de l’assertion sélectionnent les avis admissibles. L’émetteur, le destinataire et le sujet n’inventent ni le lien ciblé, ni ses participants, ni sa direction. Le contenu textuel ou JSON de l’assertion ne devient pas une instruction d’écriture.

La règle refuse un avis non sélectionné, un lien absent, une dimension non déclarée ou inconnue, une autre définition d’échelle ou un résultat hors bornes. Elle ne crée aucun zéro, ne sature pas silencieusement le score et n’ajoute pas le lien réciproque. Un delta nul admissible reste un effet accepté sans changement de la valeur. La signification ludique de la dimension et du delta appartient au profil appelant.

### Exemple autonome : un effet accepté, puis un effet refusé

```python
from fractions import Fraction

from noyau.commands import CommandOwner
from noyau.contracts import Origin, StableId
from noyau.information import Assertion, Notice, inbox_state, make_inbox_model
from noyau.information_delivery import NoticeDelivery
from noyau.information_relations import relation_delta_rule
from noyau.relations import RelationIndex, RelationLink, RelationValue, ScalarScale
from noyau.temporal import Clock, EventQueue


def ident(value):
    return StableId("exemple", value)


clock = Clock(ident("horloge"), ident("origine-temps"))
source, destinataire = ident("source"), ident("destinataire")
contexte, type_avis = ident("contexte"), ident("interaction-rapportee")
echelle = ScalarScale(ident("appreciation"), 1, -1, 1)
lien = RelationLink(
    ident("lien"), destinataire, source, ident("association"), contexte,
    (RelationValue(echelle, Fraction(3, 4)),),
)
index = RelationIndex(ident("relations"), (lien,), max_links=8)
regle = relation_delta_rule(
    ident("reaction"), 1, assertion_kind=type_avis, context=contexte,
    link_id=lien.id, scale=echelle, delta=Fraction(1, 4),
)
model = make_inbox_model(regle)
owner = CommandOwner(
    ident("boite"), model,
    inbox_state(destinataire, clock.id, data=index.to_wire(), max_notices=8, rule=regle),
    Origin("initial", ident("hote"), ident("configuration")), max_receipts=8,
)
delivery = NoticeDelivery(
    ident("livraison"), EventQueue(ident("file"), clock, max_entries=8), owner,
)
for numero, reception in (("1", 5), ("2", 6)):
    assertion = Assertion(
        ident("assertion-" + numero), source, type_avis, contexte,
        {"rapport": numero}, clock.instant(1),
        Origin("input", source, ident("observation-" + numero)),
    )
    delivery.schedule(Notice(
        ident("avis-" + numero), assertion, source, destinataire,
        clock.instant(2), clock.instant(reception),
        Origin("event", source, assertion.id),
    ))

assert delivery.deliver_next(clock.instant(4)) is None
avant = RelationIndex.from_wire(delivery.query_state()["data"])
assert avant.read_dimension(lien.id, echelle.id).value == Fraction(3, 4)
premier = delivery.deliver_next(clock.instant(6))
assert premier.result["effect"]["status"] == "accepted"
second = delivery.deliver_next(clock.instant(6))
assert second.result["effect"]["status"] == "refused"
assert second.result["effect"]["result"]["code"] == "value_out_of_range"
apres = RelationIndex.from_wire(delivery.query_state()["data"])
assert apres.read_dimension(lien.id, echelle.id).value == Fraction(1)
assert len(delivery.received()) == 2
```

Les liens sont les données du même propriétaire que la réception : il n’existe pas ici un second propriétaire relationnel engagé après coup. Le raccord à un registre relationnel déjà autoritaire dans un jeu exige une composition adaptée. Appeler deux propriétaires successivement ne fournirait pas la même garantie.

## 8. Reprise, capacités et portage

Les valeurs utilisent le JSON strict et versionné du dépôt. Les identités restent opaques ; les dates et compteurs contractuels sont représentés par des chaînes décimales canoniques. Les grandeurs rationnelles de l’adaptateur relationnel conservent le profil exact de C03a. Le contenu d’une assertion reste une valeur JSON bornée ; un flottant Python ou un objet arbitraire n’est pas accepté par le codec.

La reprise contrôle la concordance entre la file, les avis reçus, les commandes produites et leurs reçus. Elle n’exécute pas de nouveau les règles pour reconstruire les effets historiques. L’hôte fournit le même modèle disponible ; une autre version ou d’autres paramètres demandent une migration explicite. Le manifeste ne remplace pas la conservation du code de la règle.

Les plafonds de file, de reçus et d’avis conservés sont explicites, et les limites globales du codec s’appliquent aussi au document composé. Dans `NoticeDelivery`, chaque nouvelle identité, y compris une identité ensuite annulée, compte dans la plus petite capacité de boîte et de reçus ; le plafond propre de la file s’ajoute à cette limite. Le profil de boîte autorise `max_notices` entre 1 et 16 384, avec 128 par défaut. Un nombre d’entrées autorisé n’assure pas que leur contenu total tiendra dans le budget JSON.

L’admission réserve la croissance des champs de contrôle de la file, pour que leur simple encodage ne bloque pas ensuite l’annulation ou l’avance. Elle ne prédit pas la taille du résultat futur d’une règle : une réception trop volumineuse peut donc échouer en laissant l’avis en transit, sans publier un effet partiel. Les historiques livrés ou annulés ne sont pas évincés silencieusement : cela changerait les garanties de réutilisation d’identité. Le compactage et la politique d’oubli restent à concevoir séparément.

Le portage pourra reprendre les mêmes schémas, chronologies, refus et scénarios d’arrivée. La copie de données, l’indexation et l’ordonnancement internes peuvent changer sans modifier ces frontières. Aucune conformité dans un second langage n’est revendiquée par cette livraison.

## 9. Coût CPU et limites pratiques

Une lecture des avis reçus utilise des valeurs immuables conservées. Elle ne recalcule pas la relation et ne reçoit pas les prochains avis. Un horizon sans réception due n’impose pas de réévaluer chaque assertion à chaque image.

Les écritures et les exports ont un coût : des collections sont copiées ou parcourues et le modèle de boîte contrôle son historique borné. `query_state()` fournit une copie JSON et parcourt l’état de boîte ; employer `received()` ou `received_notice()` suffit lorsqu’on ne veut lire que les avis. Le passage par un état JSON reconstruit les données relationnelles lorsqu’une règle les utilise. C03b ne revendique donc ni un coût constant par réception, ni un moteur de propagation pour des millions d’acteurs. Mesures CPU, mémoire et qualification ARM64 doivent rester distinctes de la validation fonctionnelle.

Le [relevé C03b](../receipts/c03b-costs-2026-12-26.json), reproduit par le [banc](../benchmarks/c03b_information.py), mesure 0, 8 et 32 avis reçus sur un hôte Linux x86-64 partagé. À 32 avis, les médianes de moyennes par série observées sont d’environ 88 ms par réception sans effet et 142 ms avec le delta relationnel ; la reprise du point en transit coûte environ 653 et 516 ms. La variabilité ne permet pas de déduire une accélération du second profil. Ces coûts comprennent la validation historique du propriétaire et ne conviennent pas à une promesse de calcul par image. La lecture instrumentée de `received()` effectue zéro conversion JSON et zéro effet ; c’est le chemin à réutiliser pour consulter un état inchangé. Le reçu distingue temps mural, temps CPU, comptes d’appels et mémoire Python ; aucune performance ARM64 n’est déduite.

Le premier profil ne fournit pas de diffusion automatique, d’expiration, de suppression dynamique du destinataire, de nouvelle tentative automatique, d’oubli, de politique d’accès entre clients ou de cohérence entre plusieurs boîtes. Les applications peuvent fournir plusieurs compositions indépendantes. Les couplages futurs doivent préciser les propriétaires, les délais et leurs propres garanties avant d’ajouter ces capacités.

Les règles de déplacement coordonnées/temps demandées par Quentin appartiennent au **lot C04c réalisé par tranches après C03b** : le [segment daté C04c.1](C04C1_DEPLACEMENTS_DATES.md), les [parcours et attentes C04c.2](C04C2_PARCOURS_ET_ATTENTES.md) et leur [exécution interruptible C04c.3](C04C3_EXECUTION_ET_INTERRUPTION.md) sont disponibles. Le raccord spatial reste C04c.4 dans le [plan d’avancement](PLAN_AVANCEMENT.md). Un trajet pourra ensuite influencer un délai d’information par un raccord déclaré ; la première réception différée n’a pas besoin d’un personnage, d’une route ou d’un moteur physique. C04c.3 ne publie pas automatiquement d’avis d’arrivée C03b : ce raccord devra identifier explicitement la consigne concernée.
