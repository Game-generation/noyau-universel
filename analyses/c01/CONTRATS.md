# Identité, temps et reprise

[Sommaire de la revue](README.md) · [Sources figées](https://github.com/ThomasValbret/noyau-universel/tree/f66fe49501513ffe1589e6cc1ac9a9c143c61556/noyau)

## 1. Un identifiant accepté peut changer de sens au rechargement

**Défaut reproduit sur les deux interpréteurs.** La [fiche C01a, §3](../../docs/C01A_FONDATIONS.md) définit l’égalité de `StableId` par l’espace de noms et la valeur. Les contrôles d’admission utilisent `isinstance`. L’égalité générée par la dataclasse compare aussi la classe Python exacte. Le format public oublie cette troisième distinction. Un intégrateur qui spécialise un identifiant par héritage, sans modifier la moindre méthode, obtient donc deux notions d’identité.

```python
from noyau.contracts import StableId

class ClientId(StableId):
    pass

local = ClientId("audit", "a")
restored = StableId.from_wire(local.to_wire())
assert local.to_wire() == restored.to_wire()
assert local != restored  # observation sur la révision auditée
```

Il suffit de resoumettre une valeur passée par le format d’échange. Les essais n’utilisent ni modification des attributs internes ni surcharge d’égalité. On peut obtenir une sauvegarde impossible à réimporter avec les seules opérations publiques.

| Expérience de [identites.py](identites.py) | Résultat observé | Conséquence |
| --- | --- | --- |
| File. Soumettre l’entrée locale puis sa copie JSON | Rangs 0 et 1, deux livraisons proposées, import refusé avec `invalid_state` | La file a publié un historique qu’elle ne sait plus relire. |
| Propriétaire. Répéter exactement l’enveloppe acceptée via JSON | `stale_revision` | La recherche du reçu échoue avant le contrôle de précondition. |
| Propriétaire. Même clé portable avec révision attendue changée de 0 à 1 | Le compteur atteint 2 | La seconde enveloppe aurait dû produire `id_conflict`. Il s’agit d’une enveloppe modifiée, distincte du rejeu exact précédent. |
| Composition. Planifier, copier le point de reprise, traiter chaque branche | `invalid_state` en direct, acceptation à la révision 1 après import | Sauvegarder puis reprendre change les suites possibles d’un même état publié. |

Le mécanisme se lit dans [StableId](../../noyau/contracts.py#L59-L86), [la file](../../noyau/temporal.py#L341-L363), [la recherche de reçu](../../noyau/commands.py#L326-L357) et [le traitement composé](../../noyau/delivery.py#L294-L322). Dans ce dernier, la commande est relue depuis sa charge portable alors que la file conserve encore la clé spécialisée. La validation croisée échoue. La restauration reconstruit les deux côtés avec le type de base.

### Quelle correction retenir ?

Je privilégie **un identifiant portable de type exact à la frontière**, avec des types métier autour de cette valeur. Le client qui veut seulement distinguer statiquement des catégories peut aussi employer `typing.NewType`. L’autre solution recevable consiste à normaliser les clés en `StableId(namespace, value)` avant chaque indexation, comparaison ou conservation. Elle exige de préciser le sort des éventuelles données supplémentaires. Accepter une spécialisation dont une partie influente serait perdue à l’export serait une nouvelle ambiguïté.

[experience.py](experience.py) remplace dans une copie temporaire les sept contrôles `not isinstance(x, StableId)` par `type(x) is not StableId` dans cinq modules. Les quatre régressions et les 111 tests fournis passent sur les deux versions de Python. Les quatre cas passent ici parce que l’admission refuse proprement la clé, avant publication. Le prototype ne démontre ni la compatibilité avec tous les clients ni la couverture de tous les types imbriqués. Aucun changement de production n’est livré.

Pour une correction durable, centraliser la vérification, couvrir aussi les identifiants imbriqués dans une origine, une unité ou une capacité et examiner les valeurs imbriquées à égalité nominale comme `Origin` et `Instant`. Distinguer une nouvelle version de schéma de la simple fermeture d’une ambiguïté locale. Pour les historiques déjà ambigus, signaler le conflit de clés. Fusionner deux reçus par intuition risquerait de conserver un solde erroné.

**Critère général.** Pour une entrée acceptée, les clés de comparaison, de déduplication et d’export doivent être cohérentes. Pour tout point de reprise admis et toute suite d’entrées valides, le chemin direct et le chemin restauré doivent produire les mêmes observations, erreurs et engagements selon le profil promis. La seule égalité des octets avant et après lecture ne teste pas cette propriété.

## 2. Contrôle positif et portée de la preuve

[parcours.py](parcours.py) calcule l’oracle sur des entiers et des tuples indépendants du noyau. Quatre événements forment les 24 ordres de soumission possibles. Le plan annule B, annule C ou ne retire rien, soit **72 scénarios et 144 exécutions par version de Python**.

| Identité | Tic | Phase | Variation proposée |
| --- | ---: | ---: | ---: |
| A | 5 | 0 | +2 |
| B | 5 | 0 | −1 |
| C | 5 | 1 | −2 |
| D | 7 | 0 | +1 |

Le compteur part de zéro. Un solde négatif provoque un refus. L’oracle déduit d’avance la révision attendue de chaque commande pour chaque scénario. Les deux ordres A/B peuvent légitimement donner des issues différentes. On compare chaque ordre à son propre oracle. Ce banc ne simule pas un client qui devine l’avenir.

Le chemin avec coupures recharge le plan, puis l’état avant et après chaque acquittement. Il répète le traitement et l’acquittement, multiplie les lectures et vide les copies obtenues. L’essai vérifie identité, effet ou refus, compteur, révision, frontière de la file et export canonique final après avance jusqu’au tic 10¹². **Toutes les paires concordent avec les clés ordinaires.** Cela valide un périmètre déterminé, sans établir la neutralité d’un moteur graphique ou d’un générateur aléatoire futur.

## 3. La révision de la file peut trahir une reprise impossible

**Renforcement suggéré pour l’import.** Les deux observations suivantes proviennent de copies délibérément modifiées. Aucun de ces compteurs incohérents n’a été observé lors d’une exécution normale. [Code et méthode](frontieres.py) · [résultats](frontieres.json)

- Deux planifications et deux acquittements au tic 5 donnent une révision de file de 4. La ramener à 3 est accepté par la file isolée et par la composition. La file isolée aurait pu livrer en un seul lot. C01c acquitte chaque commande séparément.
- Une file vide au tic zéro accepte la révision maximale `2^63 − 1`. La première insertion échoue avec `integer_range`. Aucune opération modifiant cette file n’est compatible avec cet historique vide.

Les [contrôles de C01a](../../noyau/temporal.py#L458-L500) appliquent une borne basse commune. [C01c vérifie les liens](../../noyau/delivery.py#L186-L238) et les révisions du propriétaire. La composition peut exploiter en plus les garanties propres à ses acquittements.

Pour le **schéma v1 complet sans compactage**, noter `R` la révision de file, `N` le nombre d’entrées conservées, `C` les annulations, `D` les livraisons acquittées et `T` le tic courant. Un traitement en attente d’acquittement ne compte pas dans `D`.

| Contexte | Condition nécessaire | Justification |
| --- | --- | --- |
| File seule | `N + C + indicatrice(D > 0 ou T > 0) ≤ R ≤ N + C + D + T` | Une confirmation effective livre au moins une entrée ou progresse d’au moins un tic. Un lot peut grouper plusieurs livraisons. |
| Composition actuelle | `N + C + D ≤ R ≤ N + C + D + T` | Chaque acquittement inédit confirme exactement une entrée. Les avances vides effectives sont bornées par la progression entière. |

Ces bornes éliminent les deux contre-exemples. Elles ne prouvent pas l’atteignabilité de tout état ni la vérité des transitions historiques. Ajouter des vecteurs positifs avec lots, avances vides et traitement en cours. Revoir la formule dès qu’un schéma résume une partie de l’historique.

## 4. Connaître le tic ne suffit pas pour clôturer une phase

[frontieres.py](frontieres.py) acquitte A à `(5, 0)`, puis ajoute B au même tic et à la même phase. Le rang 1 est admis. La vue `query_state()` reste identique, la frontière vaut 5, aucun résultat ne demande d’acquittement. Pourtant `advance_to(5)` signale `pending_delivery` et `process_next(5)` traite B.

Le [protocole C01c](../../docs/C01C_LIVRAISON_ET_REPRISE.md) définit bien une frontière acquittée. Le [profil temporel proposé, §3](../../docs/TEMPS_ET_CAUSALITE.md) exige une phase ultérieure pour un nouvel effet au même instant, sauf groupe en préparation. [La file](../../noyau/temporal.py#L341-L355) autorise un rang plus tardif dans la même phase. **Il manque le choix explicite de la couche qui ferme la phase.** Interdire indistinctement deux commandes simultanées casserait les entrées déjà planifiées.

Je proposerais une lecture légère, sans mutation, rendant le prochain identifiant, le tic, la phase, le rang et une indication du blocage observable. Pour une clôture locale, spécifier quels producteurs ont terminé leurs émissions jusqu’à la frontière. Plusieurs producteurs exigent une convention commune. Une vue sans événement à cet instant ne garantit pas qu’un autre producteur n’en émettra plus.

Cas à conserver pour un futur ordonnanceur réactif. A en phase 0 doit créer C en phase 1 avant B déjà prévu en phase 2. Acquitter tout le tic avant de calculer les conséquences de A condamnerait C à arriver dans le passé. C01c traite déjà une seule entrée à la fois. Cette propriété mérite d’être protégée lors d’une optimisation par lots.

## 5. Conflit résolu ou intention abandonnée ?

Deux commandes visent la révision 0. Après acceptation de la première, la suivante produit `stale_revision` sans mutation. L’annulation fonctionne. Avec deux places, la nouvelle intention correcte rencontre `capacity_exceeded`. Avec trois, elle aboutit. Le comportement est conforme au contrat de rétention. Annuler préserve l’identité et ses conséquences administratives.

Cette politique convient aux intentions qui dépendent réellement de la révision lue. Un réveil demandant de réévaluer une échéance peut au contraire rester utile après un changement sans rapport. Pour celui-ci, définir un événement de réveil et générer, lors de son traitement, une intention dérivée explicite avec ses propres préconditions. Conserver la cause qui a déclenché cette dérivation. Éviter de réécrire en secret la révision de l’intention initiale. À saturation, exposer au client l’option effectivement disponible, y compris un arrêt explicite.

## 6. Deux limites à documenter chez les fournisseurs

**Horloges.** La [spécification temporelle](../../docs/TEMPS_ET_CAUSALITE.md) imagine un instant avec époque. [Clock et Instant](../../noyau/temporal.py#L36-L153) placent l’époque sur la définition d’horloge. En réutilisant abusivement le même identifiant pour deux époques et deux quantums, 120 tics sont lus comme 1 s ou 120 s. [C01a, §5](../../docs/C01A_FONDATIONS.md) confie déjà l’unicité à l’hôte. Vérifier la table locale `ID → (époque, quantum)` au raccord de deux fournisseurs et au chargement. N’imposer aucun registre global aux fonctions pures.

**Grandeurs.** [Quantity](../../noyau/values.py#L115-L148) conserve l’unité de gauche et borne le résultat publié. Avec deux unités de rapport 2, l’addition limite reproduite dans [frontieres.json](frontieres.json) réussit dans un ordre et dépasse la borne dans l’autre. C’est une conséquence des unités de sortie. Pour un bilan exact, choisir d’abord l’unité de restitution et l’accumulateur, puis appliquer les bornes au résultat contractuel. Tester aussi les permutations et la division en lots, en distinguant une opération métier publiée de ses calculs intermédiaires.
