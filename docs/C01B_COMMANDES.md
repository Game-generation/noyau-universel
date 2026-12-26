# C01b — Commandes chez un propriétaire unique

**API expérimentale de C01b, introduite en `0.1.0a2` — 26 décembre 2026.** Cette tranche ajoute un protocole de commande, un résultat accepté conservé et la reprise de leur propriétaire. Elle couvre des parties de F00.2, F15.1 et F17.1. La livraison temporelle reste indépendante dans ce module ; [C01c](C01C_LIVRAISON_ET_REPRISE.md) fournit un adaptateur facultatif avec reprise commune.

## 1. Responsabilité et dépendances

Le module [`noyau.commands`](../noyau/commands.py) propose un propriétaire optionnel d’état : il reçoit une intention, vérifie ses préconditions, exécute une transition isolée et publie le changement accepté. Le sens de l’état appartient au modèle fourni par l’hôte. Aucune entité universelle, nomenclature de propriétés ou opération spécialisée n’est imposée.

Le module dépend seulement de `contracts`, de `codec` et de la bibliothèque standard Python. Il fonctionne sans fenêtre, navigateur, réseau ou GPU. Il n’importe ni `temporal` ni `values`. Une fonction pure peut continuer à fonctionner seule ; employer ce propriétaire n’est pas obligatoire pour toutes les briques.

Une **révision compte les commandes acceptées**. Elle ne représente ni un instant, ni une durée, ni une image affichée. Une éventuelle date doit être fournie et interprétée par un contrat approprié. Les horloges et la file de [C01a](C01A_FONDATIONS.md) restent indépendantes.

## 2. Contrats exposés

| Type | Contenu et rôle |
| --- | --- |
| `Command(id, target, capability, capability_version, expected_revision, payload, origin)` | Intention immuable, cible et précondition de révision explicites |
| `Accept(state, result)` | Proposition du prochain état et du résultat ; sa construction n’engage rien |
| `Reject(code, details=None)` | Refus prévu par la règle, avec diagnostic JSON facultatif |
| `AcceptedReceipt(command, before_revision, after_revision, result)` | Commande acceptée complète, révisions et résultat conservé |
| `Capability(id, version, transition)` | Opération identifiée, versionnée, exécutée par une fonction fournie |
| `OwnerModel(id, version, capabilities, validate_state)` | Manifeste des opérations et validateur de l’état |
| `CommandOwner(id, model, initial_state, initial_origin, *, max_receipts=1024)` | Autorité d’écriture locale, initialisée à la révision zéro |

Les identifiants utilisent `StableId`. Les versions de modèle et de capacité sont des entiers strictement positifs ; les révisions sont des entiers non négatifs, bornés par les contrats de C01a. L’origine initiale et chaque commande portent un `Origin` déclaré.

La transition suit `transition(state_copy, command) -> Accept | Reject`. Elle peut modifier sa copie de travail, puis proposer un état. Le validateur suit `validate_state(state_copy) -> None` : il ne modifie pas sa vue et lève `ContractError` si l’état est invalide. Sa mutation finale observable est refusée par `validator_mutated_state` ; un retour différent de `None` est également interdit.

Le manifeste du modèle comprend son identité, sa version et une liste canonique des couples identité/version de capacités. Plusieurs versions d’une capacité peuvent coexister ; un couple déclaré deux fois est interdit. Les définitions acceptent au plus 1 024 capacités.

## 3. Appliquer, refuser et répéter

`owner.apply(command)` renvoie un `AcceptedReceipt` ou un `Reject`. Une entrée contraire au protocole lève `ContractError`. L’ordre des contrôles fait partie de la garantie :

1. Une commande déjà acceptée est recherchée par son identifiant. Si **toute son enveloppe est identique**, le reçu conservé est rendu immédiatement, sans réexécuter la transition. Cela précède les contrôles de révision courante, de capacité et de rétention.
2. Si cet identifiant accepté accompagne un contenu différent, `id_conflict` est levé. Le contenu comprend notamment la cible, la version, la précondition, l’origine et les arguments.
3. Pour une nouvelle commande, la cible, la capacité/version, la révision attendue et la capacité de rétention sont contrôlées.
4. La transition travaille sur une copie de l’état engagé. Un `Reject` termine l’appel sans publication. Un `Accept` doit passer le validateur et les bornes du futur instantané complet.
5. L’état proposé, la révision suivante et le reçu sont publiés ensemble en mémoire.

Ainsi, la répétition exacte d’une commande ancienne conserve son résultat même après d’autres acceptations ou lorsque le journal est plein. Une commande acceptée dont l’état final égale l’état précédent avance tout de même la révision d’une unité.

Un refus **n’est pas mémorisé et ne consomme pas l’identifiant**. Une nouvelle tentative peut donc employer ce même identifiant tant qu’aucune version de la commande n’a été acceptée. Ce comportement convient à la reprise d’une intention refusée ; il ne constitue pas un historique durable des refus.

| Situation | Signal |
| --- | --- |
| Cible différente | `ContractError("wrong_target", ...)` |
| Opération absente ou version indisponible | `unknown_capability` ou `unsupported_capability_version` |
| Révision attendue périmée | `stale_revision` |
| Journal rempli | `capacity_exceeded` |
| Refus normal de la règle | `Reject(code, details)` |
| Fonction de transition interrompue par une exception | `TransitionError`, code `transition_failed` |

Les exceptions inattendues du validateur deviennent `TransitionError`, code `validator_failed`. Leur exception d’origine reste disponible par `__cause__`. Une transition doit retourner `Reject` pour un refus normal : même un `ContractError` qu’elle lève est traité comme son échec, et non comme une décision de refus.

## 4. Lectures et limite de l’engagement

`query()` rend une copie JSON de l’état. `receipt(command_id)` rend le reçu accepté correspondant ou `None`. `revision`, `id` et `model` exposent leurs valeurs sans faire évoluer le propriétaire. Les données JSON des commandes, propositions, résultats et diagnostics sont également copiées à leurs frontières : modifier une vue rendue ne modifie pas l’état conservé.

Depuis [C01d](C01D_CORRECTIONS_ET_INSPECTION.md), `remaining_receipts` indique en lecture seule et en `O(1)` le nombre de places restantes dans le registre des reçus. Ce quota ne garantit pas qu’un futur résultat tiendra dans les autres plafonds. Les identifiants et valeurs imbriquées admis ont leurs types canoniques exacts ; aucune sous-classe locale n’est normalisée silencieusement.

Une seule valeur interne regroupe état, révision et reçus. La publication remplace cet ensemble après tous les contrôles. Une écriture réentrante sur le même propriétaire est refusée par `reentrant_write` ; pendant la préparation, les lectures observent encore l’état précédent. **L’hôte sérialise les appels** : ce mécanisme n’est pas un gestionnaire de concurrence entre threads.

Les fonctions fournies doivent rester pures vis-à-vis de l’extérieur. Un fichier écrit, un message réseau envoyé ou un autre objet modifié pendant une transition ne seraient pas annulés par son échec. La bibliothèque ne peut pas prouver la pureté d’une fonction Python. Aucun effet externe ne bénéficie de l’engagement interne.

## 5. Origines, règles et configuration

Le modèle donne un sens aux champs de l’état et aux arguments des commandes. Chaque donnée influente appartient à l’état, à une entrée déclarée ou à une définition immuable du modèle. Une configuration mutable qui change les résultats doit donc devenir un état ou une entrée explicite, plutôt qu’une variable globale cachée.

L’identité et la version du modèle désignent aussi ses règles influentes. Les fonctions ne sont pas sérialisées : l’hôte doit fournir les mêmes définitions sous une version donnée. Un manifeste égal ne démontre pas à lui seul que deux fonctions ont le même comportement. Changer les règles exige une version et, lorsque nécessaire, une migration explicite.

L’origine est une déclaration, pas une preuve d’authenticité ou un raisonnement causal complet. Le reçu conserve une commande et son résultat ; il ne conserve pas tous les états intermédiaires. Les engagements de [causalité et provenance](CAUSALITE_ET_PROVENANCE.md) restent à préciser dans chaque capacité.

## 6. Exemple abstrait exécutable

Cet exemple local inverse un booléen. Il vérifie le protocole sans définir une brique métier publique. Depuis la racine du dépôt, le bloc fonctionne avec Python 3.12 ou ultérieur :

```python
from noyau.commands import (
    Accept, AcceptedReceipt, Capability, Command, CommandOwner, OwnerModel, Reject,
)
from noyau.contracts import ContractError, Origin, StableId

def validate(state):
    if (type(state) is not dict or set(state) != {"mark"}
            or type(state["mark"]) is not bool):
        raise ContractError("invalid_mark", "Expected one boolean mark")

def invert(state, command):
    if command.payload is not None:
        return Reject("unexpected_payload")
    state["mark"] = not state["mark"]
    return Accept(state, state["mark"])

capability = Capability(StableId("example", "invert"), 1, invert)
model = OwnerModel(StableId("example", "model"), 1, (capability,), validate)
source = StableId("example", "source")
owner = CommandOwner(
    StableId("example", "owner"), model, {"mark": False},
    Origin("initial", source, StableId("example", "definition")),
    max_receipts=1,
)
command_id = StableId("example", "command-1")
command = Command(
    command_id, owner.id, capability.id, 1, 0, None,
    Origin("input", source, command_id),
)
receipt = owner.apply(command)
assert isinstance(receipt, AcceptedReceipt)
assert owner.query() == {"mark": True} and owner.revision == 1
assert owner.apply(command) == receipt
restored = CommandOwner.from_state(owner.export_state(), model)
assert restored.apply(command) == receipt
assert restored.query() == {"mark": True} and restored.revision == 1
```

Le journal est déjà à sa limite après la première acceptation. Les deux répétitions restent permises, dont celle après reprise ; aucune seconde inversion n’a lieu.

## 7. Format d’échange et reprise bornée

Les enveloppes `noyau.command`, `noyau.rejection`, `noyau.accepted_receipt` et `noyau.command_owner` utilisent la version de schéma entière `1`. Les trois premières disposent de `to_wire()`/`from_wire()` ; le propriétaire expose `export_state()`/`CommandOwner.from_state(value, model)`. `Accept`, les fonctions et leurs objets de travail n’ont pas d’enveloppe persistante.

L’instantané du propriétaire contient exactement `schema`, `version`, `id`, `model`, `initial_origin`, `max_receipts`, `revision`, `state` et `receipts`. Versions de modèle/capacité, révisions et borne de rétention sont des chaînes décimales canoniques dans les échanges ; la version de schéma reste un entier JSON.

La reprise exige le manifeste exact du modèle fourni. Elle vérifie les identifiants uniques des commandes, leurs cibles, les capacités/version, la continuité des révisions et le nombre de reçus. Aucun reçu n’étant supprimé, la révision courante égale ce nombre. Le validateur contrôle l’état courant. L’import se construit en isolation ; il ne modifie aucun propriétaire existant et ne réexécute pas les transitions historiques.

Ces contrôles établissent une cohérence structurelle. Ils ne certifient ni l’authenticité du fichier ni la vérité d’une histoire dont les états précédents ne sont pas conservés.

`max_receipts` vaut 1 024 par défaut et peut aller de 1 à 1 000 000. **Cette borne ne promet pas ce nombre effectif de commandes** : les plafonds du codec s’appliquent aussi à l’instantané complet, notamment 1 Mio, profondeur 32 et 16 384 éléments par conteneur. Ils peuvent être atteints bien avant. Les données acceptent le JSON exact de C01a, sans flottants ni objets Python arbitraires.

Le futur instantané est vérifié avant publication. Une limite atteinte ne laisse pas un état sans reçu correspondant. Les reçus ne sont jamais évincés silencieusement ; aucun compactage du journal n’est fourni dans cette tranche.

## 8. Vérification et prochaine convergence

Les vérifications s’exécutent depuis la racine avec `python3 -m unittest discover -s tests -v`. Les critères portent sur les préconditions, l’isolation des copies, les refus et échecs sans publication, la répétition, les conflits d’identité, la saturation et la reprise contrôlée. Les résultats effectivement obtenus appartiennent au [reçu de livraison](../receipts/c01b-2026-12-26.json), sans déduire une garantie des seuls cas prévus.

Les [vecteurs JSON de conformité](../tests/fixtures/c01b-vectors.json) donnent aussi des résultats attendus indépendants du langage : enveloppe canonique avec une révision supérieure à la plage entière exacte habituelle du JSON, refus, nouvelle tentative, répétition ancienne après reprise et saturation. Ils servent de cas communs pour un futur portage ; ils ne constituent pas une seconde implémentation validée.

Cette implémentation privilégie des invariants lisibles : copies JSON, recherche dans les reçus et vérification d’un instantané complet. Ses performances sur Chromebook ne sont pas mesurées. Elle n’apporte ni stockage résistant à un arrêt brutal, ni acquittement joint avec la file C01a, ni coordination entre propriétaires.

La composition [C01c](C01C_LIVRAISON_ET_REPRISE.md) relie une file et ce propriétaire : identité figée, résultat conservé avant acquittement, refus mémorisé par la composition et reprise commune vérifiée. Le module `commands` garde son autonomie et n’importe pas cet adaptateur. Le [plan d’avancement](PLAN_AVANCEMENT.md) distingue ce socle expérimental des moteurs de domaine et des adaptations à des jeux, qui viendront lorsque leurs propres contrats seront prêts.
