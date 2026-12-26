# F05.1 — Réseaux à capacité bornée

**Proposition en brouillon, API Python expérimentale.** Cette brique répond à une question : avec ces réserves, ces liaisons et ces demandes, combien arrive à chacun ? Elle convient à une canalisation d’eau, un tableau électrique, une ventilation, une route de caravanes ou un canal de moulin.

[`noyau.networks`](../noyau/networks.py) n’importe aucune autre brique. [`noyau.network_stocks`](../noyau/network_stocks.py) est un raccord facultatif avec les [stocks C05a](C05A_STOCKS_ET_TRANSFERTS.md). C’est une première tranche de [F05.1 et F05.2](families/F05-reseaux.md) ; le numéro de lot C reste à attribuer.

## 1. Les valeurs

| Valeur | Champs | Sens |
| --- | --- | --- |
| `Link` | `id`, `a`, `b`, `capacity`, `open`, `one_way` | Limite entre deux ports, en unités entières par répartition |
| `Demand` | `id`, `port`, `quantity` | Quantité voulue à un port |
| `Network` | `resource`, `ports`, `links` | Réseau immuable pour une seule ressource |
| `Allocation` | `delivered`, `drawn`, `through`, `missing` | Ce qui arrive, ce qui est pris, ce qui passe et ce qui manque |

Une répartition n’a pas de durée. L’hôte décide si elle représente une minute ou un jour et y rapporte ses capacités. Deux appels successifs n’ont pas de mémoire commune : pour partager une limite dans un même intervalle, il faut réunir les demandes dans un seul appel.

## 2. La règle

1. Le tronçon le plus étroit limite tout son chemin ; les chemins parallèles s’additionnent.
2. Les demandes sont servies dans l’ordre fourni. Une demande reçoit tout ce qui peut passer sans réduire une demande antérieure. Le trajet d’une demande antérieure peut changer.
3. Ce qui est pris est égal à ce qui arrive. Il n’y a ni perte, ni délai, ni contenu dans les liaisons.
4. L’ordre des ports, des liaisons et des réserves ne change pas le résultat.

L’ordre des demandes est la politique de délestage. Il appartient au jeu : respirer avant d’éclairer, ou l’inverse.

## 3. Exemple : deux usages d’un même câble

```python
from noyau.networks import Demand, Link, Network

power = Network("watt", ("generator", "hub", "air", "lamps"), (
    Link("main", "generator", "hub", 5),
    Link("to-air", "hub", "air", 4),
    Link("to-lamps", "hub", "lamps", 4),
))
result = power.allocate({"generator": 20}, (Demand("breathe", "air", 4), Demand("see", "lamps", 4)))
assert dict(result.delivered) == {"breathe": 4, "see": 1}
assert dict(result.missing) == {"see": 3}
```

## 4. Exemple : un moulin, avec de vrais stocks

`prepare_delivery` tient aussi compte du contenu des réserves et de la place à l’arrivée. Le registre C05a reste le seul propriétaire des quantités ; rien ne change avant `commit`.

```python
from noyau.network_stocks import Delivery, prepare_delivery
from noyau.networks import Link, Network
from noyau.stocks import ResourceKind, StockBin, StockBook

book = StockBook((ResourceKind("water", "L"),), (
    StockBin("spring", "water", 50, 50),
    StockBin("mill", "water", 0, 100),
    StockBin("trough", "water", 8, 10),
))
canal = Network("water", ("spring", "fork", "mill", "trough"), (
    Link("ditch", "spring", "fork", 7),
    Link("race", "fork", "mill", 20),
    Link("gutter", "fork", "trough", 20),
))
prepared = prepare_delivery(canal, book, {"spring": "spring"},
                            (Delivery("trough", "trough", 9), Delivery("mill", "mill", 40)))
book = book.commit(prepared.plan)
assert [book.bin(name).quantity for name in ("spring", "mill", "trough")] == [43, 5, 10]
```

Dans ce raccord, `missing` se compte après réduction à la place libre : l’abreuvoir plein n’est pas un manque. Un même contenant ne peut pas être à la fois source et destination. Au-delà de 128 mouvements entre stocks, la limite de C05a refuse le lot.

## 5. Limites

- Une liaison est un plafond, pas une loi physique. Il n’y a ni pression, ni tension, ni résistance, ni chaleur. Ces lois relèvent de F05.3.
- Les trajets sont valides, sans promesse d’être les plus courts.
- Les quantités sont entières ; l’hôte choisit une unité assez fine.
- Au plus 10 000 ports, 20 000 liaisons et 1 000 demandes. Ces bornes ne sont pas une promesse de vitesse.
- Aucun export n’est fourni : l’hôte garde sa définition du réseau et reconstruit la valeur.

## 6. Preuves

Les [essais](../tests/test_networks.py) comparent 300 petits réseaux tirés au hasard à un calcul indépendant, qui essaie toutes les coupures possibles. Ils vérifient aussi le bilan de chaque port, la priorité de chaque demande et l’indifférence à l’ordre de déclaration.

Durée médiane d’une répartition, Python 3.13 sur un conteneur Linux x86-64 partagé ; rien n’est mesuré sur ARM64 :

| Ports | Liaisons | Demandes | Durée |
| --- | --- | --- | --- |
| 50 | 61 | 12 | 0,1 ms |
| 200 | 249 | 50 | 3,4 ms |
| 1 000 | 1 249 | 250 | 121 ms |

Le coût croît vite. Un hôte recalcule quand une demande, une vanne ou une réserve change, pas à chaque image.
