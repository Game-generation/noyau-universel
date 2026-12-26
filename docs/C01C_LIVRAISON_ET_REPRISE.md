# C01c — Livraison, traitement et reprise commune

**API expérimentale introduite en `0.1.0a3` — 26 décembre 2026.** Cette tranche relie une file d’échéances et un propriétaire d’état. Elle conserve explicitement le résultat d’une commande traitée dont la livraison n’est pas encore acquittée. Elle couvre la convergence minimale du socle C01 et contribue aux familles F01, F15 et F17 ; leurs capacités plus larges et la stabilisation de l’API restent à développer. [C01d](C01D_CORRECTIONS_ET_INSPECTION.md) renforce les valeurs admises, les révisions d’import et l’inspection dans la version `0.1.0a4`.

## 1. Responsabilité et autonomie

Le module [`noyau.delivery`](../noyau/delivery.py) fournit une composition facultative de la file [C01a](C01A_FONDATIONS.md) et du propriétaire [C01b](C01B_COMMANDES.md). Il utilise leurs contrats, le codec et la bibliothèque standard. Aucun navigateur, GPU, service distant ou stockage externe n’est nécessaire.

Les deux composants restent utilisables séparément. `CommandOwner` ne reçoit aucune dépendance temporelle obligatoire ; un hôte peut conserver son ordonnanceur. Cette composition est une référence bornée pour lier leurs responsabilités, sans modèle de jeu, entité universelle ou catalogue d’opérations métier.

La construction `ScheduledCommands(id, queue, owner)` copie les états reçus. La file doit être initialement vierge et le propriétaire à révision zéro. La composition devient l’autorité de ses copies ; modifier ensuite les objets d’origine ne la modifie pas. Pour reprendre une composition existante, employer `ScheduledCommands.from_state(snapshot, model)` plutôt qu’assembler deux historiques indépendants.

## 2. Deux opérations et une phase explicite

**Traiter une commande et acquitter sa livraison sont deux changements distincts.** Le premier publie son effet accepté ou son refus. Le second confirme à la file que cette échéance a été traitée.

```mermaid
stateDiagram-v2
    state "Planifiée" as scheduled
    state "Traitée, à acquitter" as pending
    state "Livrée" as delivered
    state "Annulée" as cancelled
    [*] --> scheduled
    scheduled --> pending: Accept ou Reject
    scheduled --> cancelled: cancel
    pending --> pending: reprise ou répétition
    pending --> delivered: acknowledge
    delivered --> delivered: acknowledge répété
```

Une erreur de contrat ou une exception de transition laisse la livraison planifiée et l’ensemble publié inchangé. Elle n’est pas transformée en refus métier. Une seule livraison traitée peut attendre son acquittement ; les autres écritures sont suspendues jusqu’à sa confirmation.

Cette phase permet de sauvegarder après acceptation, puis de reprendre avant acquittement. Le propriétaire possède déjà son reçu. La composition retrouve ce résultat et ne demande pas une seconde exécution de la transition.

## 3. API de la composition

| Opération | Responsabilité |
| --- | --- |
| `schedule(command, at, phase=0)` | Conserver une commande complète et son échéance |
| `process_next(target)` | Traiter au plus une échéance admissible ; rendre son `DeliveryOutcome`, ou `None` s’il n’y en a pas avant la cible |
| `acknowledge(command_id)` | Acquitter la livraison traitée ; retrouver le résultat d’un acquittement déjà effectué |
| `cancel(command_id)` | Annuler avant traitement, selon le statut de la file |
| `advance_to(target)` | Avancer explicitement un intervalle sans échéance à traiter |
| `query_state()` | Lire l’état, sa révision et les deux informations temporelles pertinentes |
| `query_progress(target=None)` | Lire la prochaine entrée et un blocage observable, sans copier l’état ni exporter l’historique ; ajouté en C01d |
| `query_delivery(command_id)` | Lire le résultat conservé, ou `None` si aucun résultat n’existe |
| `pending_outcome()` | Lire la livraison traitée en attente d’acquittement, ou `None` |
| `export_state()` / `from_state(snapshot, model)` | Exporter et restaurer l’ensemble cohérent |

`DeliveryOutcome` est immuable. Il expose `command_id`, `at`, `result`, `owner_revision` et `acknowledged`. Le résultat est un `AcceptedReceipt` ou un `Reject`. La révision décrit le propriétaire après ce traitement ; elle avance lors d’une acceptation et reste identique lors d’un refus. Un résultat historique n’est pas recalculé en fonction de la révision actuelle.

Les appels sont sérialisés par l’hôte. Une garde interdit les mutations réentrantes. Pendant la préparation d’un changement, les lectures voient le précédent ensemble publié ; après publication, elles voient ensemble l’état propriétaire et le résultat correspondant.

## 4. Une intention figée à la planification

L’entrée temporelle conserve l’enveloppe complète de `Command`. L’identité de l’entrée est celle de la commande ; leur cible et leur origine concordent. Le marqueur `StableId("noyau", "scheduled-command-v1")` identifie le protocole de commande planifiée. La cible et la disponibilité de la capacité/version sont contrôlées dès l’admission. Les données utiles à une transition restent des arguments explicites de sa capacité.

**La révision attendue n’est jamais réécrite à la livraison.** Si une commande prévue pour la révision zéro arrive alors que le propriétaire a atteint la révision un, cette précondition échoue. La composition ne transforme pas silencieusement l’intention pour la rendre acceptable. L’hôte doit alors résoudre le conflit, éventuellement annuler cette échéance et formuler une nouvelle commande.

Une répétition identique de la planification respecte la déduplication de la file. Réutiliser une identité avec une autre date, un autre contenu ou une autre origine est un conflit. Les historiques retenus ne sont pas effacés pour libérer implicitement des identités.

## 5. Refus, erreurs et acquittement

Un `Reject` est un résultat normal de la règle métier. C01b ne le conserve pas ; C01c le conserve parce qu’une reprise doit retrouver la décision de cette livraison sans la réévaluer. Son acquittement termine la tentative, sans changement de révision propriétaire. Une nouvelle tentative planifiée après ce refus emploie un **nouvel identifiant** et les préconditions appropriées.

Une exception de transition ou un `ContractError` laisse toute la composition inchangée. Aucun résultat terminal ni acquittement n’est ajouté. L’échéance reste disponible pour un traitement ultérieur ou pour une annulation explicite. Les catégories `Reject`, `ContractError` et `TransitionError` conservent le sens documenté par C01b.

Tant qu’un résultat attend son acquittement, la planification, l’annulation et l’avance sans événement sont bloquées. Un nouvel appel de traitement compatible avec la date de cette livraison retrouve son résultat. Une cible antérieure à cette date produit une erreur ; elle ne fait pas disparaître le traitement déjà publié.

L’acquittement ne relance aucune transition. Répéter l’acquittement d’une livraison déjà confirmée retrouve son résultat sans avancer une seconde fois la file ou le propriétaire. Une annulation ne peut pas effacer un effet déjà accepté ou un refus déjà enregistré.

| Erreur de contrat | Situation |
| --- | --- |
| `pending_acknowledgement` | Planification, annulation ou avance demandée pendant un résultat en cours |
| `pending_after_target` | Cible de traitement antérieure à la livraison déjà traitée |
| `instant_limit` | Quota logique de livraisons à ce tic épuisé |
| `pending_delivery` | Avance demandée au-delà d’une échéance restant à traiter |
| `no_pending_outcome` | Acquittement demandé pour une entrée sans résultat à confirmer |

Les erreurs de valeurs, d’identité, de capacité, de révision et de codec restent celles de C01a/C01b. Une limite atteinte ne constitue pas un refus métier implicite.

## 6. Lire le temps sans annoncer un progrès fictif

`query_state()` rend une vue Python avec quatre champs : `state`, `owner_revision`, `acknowledged_until` et `pending_outcome`. L’état est une copie JSON ; la frontière acquittée est un `Instant`. Cette vue n’est pas le format de sauvegarde.

Cette frontière ne ferme pas la production au tic concerné. Une nouvelle entrée au même tic et dans une phase non dépassée peut encore être planifiée. Pour connaître le prochain travail et son blocage de protocole, consulter `query_progress` ; ses statuts et limites sont précisés dans [C01d](C01D_CORRECTIONS_ET_INSPECTION.md). Une file momentanément vide n’atteste pas l’accord de tous les producteurs.

Après traitement d’une commande au tic 5, il est possible d’observer : état incluant l’effet, révision un, frontière acquittée au tic zéro et résultat en attente au tic 5. C’est un point de reprise valide du protocole. **Ce n’est pas un état global à étiqueter « tic zéro ».** L’hôte doit tenir compte de la phase en cours, puis acquitter avant de considérer cette frontière comme réglée.

`process_next(target)` ne fait pas avancer la file. `acknowledge` confirme seulement jusqu’à la date de l’échéance traitée. Une commande à 5 traitée avec une cible de 100 conduit donc à une frontière acquittée de 5. Cette précaution est nécessaire : un aperçu de la file seule peut atteindre 100 après avoir sélectionné sa dernière échéance.

L’avance jusqu’à 100 relève ensuite de `advance_to`. Elle est permise seulement si aucun résultat n’attend son acquittement et si aucune échéance encore pendante ne précède ou n’égale la cible. Une limite de livraisons par tic atteinte ne signifie pas « file vide » : elle reste une erreur explicite et ne permet pas de sauter l’échéance bloquée.

## 7. Exemple abstrait exécutable

L’exemple inverse un booléen, sauvegarde entre traitement et acquittement, puis reprend. Il ne définit aucune brique métier publique. Depuis la racine du dépôt, avec Python 3.12 ou ultérieur :

```python
from noyau import codec
from noyau.commands import Accept, Capability, Command, CommandOwner, OwnerModel, Reject
from noyau.contracts import ContractError, Origin, StableId
from noyau.delivery import ScheduledCommands
from noyau.temporal import Clock, EventQueue

def ident(value):
    return StableId("example", value)

def validate(state):
    if type(state) is not bool:
        raise ContractError("invalid_mark", "Expected a boolean")

def invert(state, command):
    if command.payload is not None:
        return Reject("unexpected_payload")
    return Accept(not state, not state)

clock = Clock(ident("clock"), ident("epoch"))
capability = Capability(ident("invert"), 1, invert)
model = OwnerModel(ident("model"), 1, (capability,), validate)
owner = CommandOwner(
    ident("owner"), model, False,
    Origin("initial", ident("source"), ident("definition")),
)
queue = EventQueue(ident("queue"), clock)
session = ScheduledCommands(ident("session"), queue, owner)
command = Command(
    ident("command-1"), owner.id, capability.id, 1, 0, None,
    Origin("input", ident("source"), ident("command-1")),
)
session.schedule(command, clock.instant(5))
progress = session.query_progress(clock.instant(100))
assert progress["status"] == "ready"
assert progress["next"]["command_id"] == command.id
first = session.process_next(clock.instant(100))
assert first is not None and not first.acknowledged
assert session.query_progress()["status"] == "awaiting_acknowledgement"
assert session.query_state()["state"] is True
assert session.query_state()["acknowledged_until"].ticks == 0

checkpoint = codec.loads(codec.dumps(session.export_state()))
restored = ScheduledCommands.from_state(checkpoint, model)
assert restored.process_next(clock.instant(100)) == first
assert restored.query_state()["owner_revision"] == 1
assert restored.query_state()["state"] is True
assert restored.acknowledge(command.id).acknowledged
assert restored.query_state()["acknowledged_until"].ticks == 5

settled = restored.export_state()
assert restored.acknowledge(command.id).acknowledged
assert restored.export_state() == settled
assert restored.process_next(clock.instant(100)) is None
assert restored.query_state()["acknowledged_until"].ticks == 5
restored.advance_to(clock.instant(100))
assert restored.query_state()["acknowledged_until"].ticks == 100
assert owner.query() is False and queue.now.ticks == 0
```

## 8. Reprise et validation croisée

L’instantané commun utilise le schéma `noyau.scheduled_commands`, version entière `1`. Ses champs sont exactement `schema`, `version`, `id`, `queue`, `owner`, `refusals` et `pending_command_id`. Chaque refus conservé contient `command_id`, `owner_revision` et `result`, ce dernier suivant l’enveloppe de `Reject`. Les acceptations restent dans les reçus du propriétaire ; elles ne sont pas recopiées dans un second journal de résultats. Les compteurs de grande plage suivent les chaînes décimales canoniques de C01a ; les versions de schéma restent des entiers JSON stricts.

Valider séparément la file et le propriétaire serait insuffisant : une entrée annulée et un reçu accepté pourraient chacun appartenir à un instantané valide. La reprise vérifie aussi leurs liens : chaque entrée livrée possède exactement un résultat ; une entrée annulée n’en possède aucun ; une seule entrée pendante peut avoir un résultat, et elle doit être la première à traiter. Les commandes complètes doivent correspondre à leurs reçus, sans résultat orphelin ni acceptation et refus pour la même identité.

L’ordre des résultats suit `(tic, phase, rang)`. Les acceptations doivent retrouver les révisions successives du propriétaire ; les refus portent la révision observée à leur place dans cet ordre. Le manifeste fourni doit correspondre au modèle sauvegardé, et son validateur contrôle l’état courant. Aucune transition historique n’est réexécutée lors de l’import.

Ces contrôles établissent une cohérence structurelle. Une origine reste une déclaration ; un manifeste ne prouve pas l’identité du code. L’instantané ne démontre ni l’authenticité des données ni toute l’histoire des états intermédiaires.

C01d vérifie également les bornes nécessaires de révision compatibles avec l’historique complet et les acquittements individuels. Une livraison traitée mais non acquittée ne compte pas encore comme un acquittement. Le schéma reste en version 1 ; les instantanés incohérents sont refusés, sans fusion ni réparation intuitive.

## 9. Capacité, coût et limites

Chaque mutation prépare des copies, vérifie le document composé, puis publie une seule valeur cohérente. Avant de publier un résultat en cours, elle vérifie également la version qui résulterait de son acquittement. Cela réserve le budget nécessaire à cette confirmation et évite un effet visible devenu impossible à acquitter à cause de la taille de son instantané.

La composition vérifie aussi une enveloppe servant uniquement au calcul du budget, non à l’import : elle majore la longueur des statuts et des compteurs futurs de la file, tout en conservant la taille du propriétaire et des refus. Avec des plafonds inchangés, une annulation, une avance sans livraison ou un acquittement admissible ne se retrouve donc pas bloqué par le seul allongement de ces champs sérialisés. Cette réserve ne supprime ni les préconditions du protocole ni les bornes des entiers. Elle ne promet pas qu’un futur état métier ou résultat de taille arbitraire tiendra dans le document ; son traitement peut encore échouer avant publication.

Les plafonds du codec s’appliquent à l’ensemble, même lorsque chaque sous-document passe séparément : taille, profondeur, éléments et nœuds. Les limites en nombre de la file et du propriétaire ne promettent donc pas un nombre effectif de commandes. La conservation reste bornée sans éviction silencieuse ni compactage.

Un appel traite au plus une échéance ; l’hôte peut rendre la main entre les appels. Le coût inclut néanmoins des copies et des validations de l’historique conservé. Cette référence n’annonce aucune performance Chromebook mesurée.

Les fonctions de l’hôte doivent rester sans effets externes. Le protocole ne rend pas les écritures disque résistantes à un arrêt brutal, ne coordonne pas plusieurs propriétaires métier et ne fournit pas de concurrence entre threads. Sa garantie porte sur les états publiés et restaurables de cette composition. Les tests de conformité et la suite du travail sont suivis dans le [plan d’avancement](PLAN_AVANCEMENT.md).

## 10. Cas de conformité portables

Les [vecteurs JSON de C01c](../tests/fixtures/c01c-vectors.json) décrivent une séquence et ses résultats attendus indépendamment du langage : acceptation, refus, reprise avant acquittement, annulation et avances aux tics 5, 7 et 8. Ils comprennent aussi un intervalle sans échéance jusqu’au tic `1000000000000` ; cette avance ne parcourt pas les tics intermédiaires et n’appelle aucune transition.

Ces cas pourront être repris par une autre implémentation du contrat. Ils ne constituent pas une validation multilangage déjà acquise. Les résultats effectivement exécutés sont consignés dans le [reçu de livraison](../receipts/c01c-2026-12-26.json).
