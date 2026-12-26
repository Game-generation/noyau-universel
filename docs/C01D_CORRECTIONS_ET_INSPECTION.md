# C01d — Identités canoniques, reprise et inspection

**API expérimentale `0.1.0a4` — 26 décembre 2026.** Ce lot répond à la [critique indépendante de C01](https://github.com/ThomasValbret/noyau-universel/blob/52cee380d58269473045c601b6d29dbdc03fc411/analyses/c01/README.md), publiée sur `analyses-et-critique`. Cette critique examine exactement C01c au commit `f66fe49501513ffe1589e6cc1ac9a9c143c61556`. Sa branche reste une source distincte ; le présent lot porte les corrections, leurs régressions et les décisions de suite.

Le défaut d'identité est confirmé. Les limites de coût le sont également. C01d corrige l'admission des valeurs et le contrôle de certaines reprises, puis ajoute une lecture de progression. Il conserve le chemin complet de validation comme référence pour une future optimisation. Les familles physiques et sociales restent à développer selon des tranches autonomes.

## 1. Réponse aux observations

| Observation de la critique | Suite dans C01d | Portée et réserve |
| --- | --- | --- |
| Une sous-classe d'identifiant local change d'égalité après passage JSON | Validation centrale des `StableId` exacts ; contrôles des valeurs imbriquées ; quatre régressions intégrées | Aucun effacement silencieux d'un type client ; aucun historique ambigu fusionné |
| Révisions de file incompatibles avec l'historique importées | Bornes nécessaires dans la file et borne propre aux acquittements individuels dans la composition | Cohérence du protocole, sans preuve de l'authenticité ou de toute l'atteignabilité d'un historique |
| Frontière acquittée insuffisante pour connaître le prochain travail | `query_progress`, avec prochaine entrée et blocage observable | Lecture locale sans transition ; aucun accord implicite de clôture des producteurs |
| Révision attendue périmée ; annuler ne libère pas la rétention | Comportement conservé et rendu explicite | Nouvelle intention = nouvelle identité ; un réveil qui recalcule une intention sera un autre contrat |
| Copies et reconversions répétées de l'historique | Banc CPU reproductible et plan d'optimisation séparé | Aucun gain de débit revendiqué pour C01d ; pas de qualification Chromebook |
| Limite de nœuds atteinte avant `max_entries` | Limites cumulatives conservées et documentées | Le nombre d'entrées configuré n'est pas une promesse de capacité utile |
| Même ID d'horloge avec deux définitions | Responsabilité de la table locale de définitions précisée | Pas de registre global imposé aux fonctions pures |
| Addition bornée dépendant de l'unité de sortie | Sémantique actuelle conservée ; unité de restitution à choisir avant un futur bilan | Pas d'algèbre dimensionnelle ni d'accumulateur métier ajoutés dans ce lot |
| C02/C03 embarquent trop de responsabilités dans une première preuve | Découpage réduit du [plan](PLAN_AVANCEMENT.md) et correction des dépendances de familles | Les étapes avancées restent des propositions jusqu'à leur réalisation et leur validation |

Les détails, expériences et mesures d'origine restent consultables dans [CONTRATS](https://github.com/ThomasValbret/noyau-universel/blob/52cee380d58269473045c601b6d29dbdc03fc411/analyses/c01/CONTRATS.md), [COUT](https://github.com/ThomasValbret/noyau-universel/blob/52cee380d58269473045c601b6d29dbdc03fc411/analyses/c01/COUT.md) et [CONCEPTION](https://github.com/ThomasValbret/noyau-universel/blob/52cee380d58269473045c601b6d29dbdc03fc411/analyses/c01/CONCEPTION.md).

## 2. Une identité portable a un type canonique

Sur C01c, une sous-classe Python de `StableId`, sans méthode ajoutée, était admise par les consommateurs. L'égalité de la dataclasse distinguait pourtant sa classe de `StableId`, alors que le format d'échange n'enregistrait que `namespace` et `value`. La clé conservée et la clé rechargée pouvaient donc différer. Les quatre cas de la critique sont reproduits sur la référence : double livraison, reçu non retrouvé, seconde acceptation de la même clé portable et comportement différent après reprise.

Les frontières de C01d exigent le type exact avec `checked_id(value, name, *, code="invalid_id")`. Le contrôle est partagé par les identifiants directs et imbriqués. Le code d'erreur du contrat englobant est conservé lorsque pertinent : une origine mal formée reste `invalid_origin`, une unité mal formée `invalid_unit`.

Les consommateurs de `Origin`, `Unit`, `Quantity`, `Instant`, `Duration`, `Clock`, `ScheduledItem`, `ScheduledRecord` et `DeliveryBatch` vérifient également leurs types attendus. Les enveloppes de commande, décisions et définitions de capacité appliquent la même politique. Ce choix porte sur les valeurs admises dans les contrats ; il n'interdit pas de déclarer une classe dérivée dans le programme hôte.

Pour une distinction seulement statique, `typing.NewType` conserve la valeur d'exécution canonique :

```python
from typing import NewType
from noyau.contracts import StableId, checked_id

ActorId = NewType("ActorId", StableId)
actor = ActorId(StableId("actor", "a"))
assert type(actor) is StableId
assert checked_id(actor, "actor") is actor
```

Une enveloppe métier peut aussi contenir un `StableId` et transmettre explicitement ce champ. Les règles spécialisées restent dans cette enveloppe ou dans une capacité ; elles ne modifient pas implicitement l'identité filaire.

**Compatibilité.** Les schémas filaires restent en version 1 : leurs champs et le sens des identités canoniques ne changent pas. L'API Python devient `0.1.0a4`, car certains objets locaux auparavant admis sont désormais refusés. Les instantanés canoniques cohérents restent lisibles. Un ancien instantané ambigu ou contradictoire ne reçoit aucune réparation automatique. S'il ne contient pas assez d'information pour établir ce qui a réellement été engagé, le noyau ne peut pas le deviner.

## 3. Révisions compatibles avec un historique complet

Dans la version 1, aucun enregistrement planifié, annulé ou livré n'est supprimé. Notons :

- `N` le nombre total d'entrées conservées ;
- `C` le nombre d'entrées annulées ;
- `D` le nombre d'entrées dont la livraison est acquittée ;
- `T` le tic courant de la file ;
- `R` la révision de la file.

La file autonome peut livrer plusieurs entrées dans un seul lot. Elle exige :

`N + C + indicatrice(D > 0 ou T > 0) <= R <= N + C + D + T`.

La composition actuelle acquitte exactement une entrée par confirmation. Elle exige en plus :

`N + C + D <= R <= N + C + D + T`.

Chaque insertion inédite et chaque première annulation contribuent une révision. Une confirmation effective livre au moins une entrée ou progresse d'au moins un tic entier. Les répétitions sans changement n'ajoutent aucune révision. Un résultat traité mais non acquitté n'entre pas encore dans `D`. La borne supérieure additionne les contributions maximales possibles ; elle peut être plus large que l'ensemble des historiques réellement atteignables.

La file vide au tic zéro ne peut donc plus importer une révision maximale inventée. Deux acquittements individuels ne peuvent plus être présentés comme une seule confirmation dans la composition. Les vrais lots de la file autonome et les avances vides restent valides.

Ces contrôles s'ajoutent aux liens entre commandes, résultats, statuts et révisions du propriétaire. Ils ne prouvent ni le contenu passé des callbacks ni l'origine externe des données. Toute future forme de compactage devra redéfinir les bornes à partir de son historique résumé.

## 4. Lire la progression sans exécuter le domaine

`ScheduledCommands.query_progress(target=None)` rend une vue Python distincte du format de sauvegarde :

| Champ | Sens |
| --- | --- |
| `status` | `empty`, `not_due`, `ready`, `blocked` ou `awaiting_acknowledgement` |
| `blocker` | Code de blocage connu, ou `None` |
| `next` | Première entrée non acquittée, ou `None` ; contient seulement `command_id`, `at`, `phase`, `rank` ; pendant un résultat en cours, désigne encore cette commande déjà traitée |
| `pending_command_id` | Identité du résultat déjà traité qui attend son acquittement, ou `None` |
| `queue_revision` | Révision du protocole de file |
| `owner_revision` | Nombre d'acceptations chez le propriétaire |
| `acknowledged_until` | Frontière actuellement acquittée, de type `Instant` |

Une cible absente examine la prochaine entrée quelle que soit sa date. Une cible fournie est validée comme pour le traitement : type exact, même horloge, aucun retour avant la frontière. `invalid_time`, `clock_mismatch` et `past_target` restent des `ContractError`. Une cible située après la frontière mais avant un résultat déjà traité donne en revanche `blocked` avec `pending_after_target` dans cette lecture ; `process_next` lève cette erreur lorsqu'on tente effectivement le traitement.

La lecture traite d'abord le résultat éventuellement en cours, puis l'absence d'entrée, puis une entrée située après la cible. Pour une entrée à traiter, elle examine les quotas et préconditions observables. `ready` signifie que ces contrôles n'ont trouvé aucun blocage ; la transition métier et la validation de taille du candidat peuvent encore refuser ou échouer. Une lecture ne prédit pas un résultat métier et ne réserve rien.

| Priorité après validation de la cible | Diagnostic |
| --- | --- |
| Résultat déjà produit | `awaiting_acknowledgement` / `pending_acknowledgement`, ou `blocked` / `pending_after_target` |
| Aucune entrée non acquittée | `empty`, sans blocage |
| Première entrée après la cible | `not_due`, sans blocage |
| Quota épuisé au tic courant | `blocked` / `instant_limit` |
| Précondition de révision différente de l'état propriétaire | `blocked` / `stale_revision` |
| Registre de reçus plein | `blocked` / `capacity_exceeded` |
| Révision de file à sa borne maximale, acquittement impossible | `blocked` / `integer_range` |
| Aucun obstacle trouvé par ces contrôles | `ready`, sans blocage connu |

`query_state()` conserve son API : il donne l'état métier copié et le résultat en cours. `query_progress()` répond à une autre question sans copier cet état ni restituer les données utiles de la commande. Son coût est un parcours de l'historique temporel en `O(H)`, en espace auxiliaire `O(1)` hors décodage de la seule prochaine commande. Il n'exporte pas les anciens enregistrements et n'exécute ni transition ni validateur de domaine.

Deux petites lectures sont également disponibles sur les composants autonomes : `EventQueue.next_record()` rend le prochain enregistrement immuable, `EventQueue.instant_remaining` le quota restant au tic courant. `CommandOwner.remaining_receipts` donne en `O(1)` les places non utilisées dans le registre des reçus. Ces nombres ne remplacent pas les plafonds du codec.

### Ordre et clôture de phase

L'ordre reste `(tic, phase, rang)`. Après un acquittement à `(5, 0)`, une nouvelle entrée au même tic et à la même phase peut encore recevoir un rang ultérieur. Lorsque le curseur a dépassé cette phase, elle ne peut plus être réouverte. Acquitter une entrée ou constater une file momentanément vide n'atteste pas que tous les producteurs ont terminé leurs émissions.

Une application qui a besoin d'une phase close doit définir les producteurs concernés et leur convention de clôture. C01d n'installe aucun registre distribué ni barrière globale. La [spécification temporelle](TEMPS_ET_CAUSALITE.md) distingue désormais cette convention de l'ordre déjà livré.

Le traitement unitaire reste essentiel : A en phase 0 peut entraîner, après son acquittement, la planification de C en phase 1 avant B déjà prévu en phase 2. Une future optimisation par lots devra préserver ce parcours et ses points de reprise.

## 5. Coût CPU : constat et prochaine étape

Le [banc du dépôt](../benchmarks/c01_history.py) construit des historiques réels par les API publiques et mesure une seule commande active : planifier, traiter, acquitter. L'état métier est un entier. La restauration du préfixe est hors cycle ; le comptage des appels et le traçage mémoire sont séparés des chronométrages. Les données brutes conservent les empreintes des modules exécutés et les limites de l'environnement.

```bash
python3 -B -S -m benchmarks.c01_history --prefixes 0,8,32 --samples 5 --allocations
```

Les relevés [avant correction](../receipts/c01d-history-baseline-2026-12-26.json) et [après correction](../receipts/c01d-history-2026-12-26.json) servent à expliquer le mécanisme de coût. Ils ne fixent aucun seuil chronométrique dans la CI. La machine est un hôte Linux x86-64 partagé, pas le Chromebook. Les mesures de la critique jusqu'à 128 acceptations restent des mesures de cette critique ; cette campagne bornée ne les présente pas comme de nouvelles exécutions.

Un [contrôle court alterné](../receipts/c01d-history-paired-2026-12-26.json), à huit commandes historiques, compare aussi deux processus de chaque version avec trois cycles par processus. Les durées varient largement et les plages se recouvrent. Ces essais ne permettent pas d'attribuer un facteur de ralentissement stable au correctif, ni de revendiquer une accélération. Le constat robuste est le nombre de reconversions :

| Historique terminé | Enregistrements temporels exportés par cycle | Reçus exportés par cycle | Enregistrements/reçus exportés par inspection C01d |
| ---: | ---: | ---: | ---: |
| 0 | 18 | 9 | 0 / 0 |
| 8 | 178 | 121 | 0 / 0 |
| 32 | 658 | 457 | 0 / 0 |

Ces comptes sont identiques avant et après correction pour les mutations de ce scénario. L'inspection avec une entrée pendante décode une commande et ne dépend pas du nombre de reçus pour sa sérialisation ; sa recherche du minimum reste un parcours des entrées conservées.

Le problème structurel persiste dans les mutations : anciennes entrées et anciens reçus sont reconvertis à chaque commande. Un tas temporel ne supprimerait pas ce travail. C01d donne une inspection légère et une meilleure référence de comportement ; il ne rend pas encore le protocole approprié à une boucle de nombreuses entités ou à 120 appels par seconde.

La prochaine optimisation suivra cet ordre :

1. Conserver cette implémentation comme témoin, avec comparaison des résultats, erreurs et instantanés après chaque opération.
2. Distinguer les structures d'exécution et le format d'export ; partager les valeurs immuables, indexer les reçus et refus, valider les liens modifiés. Garder la validation intégrale à l'import et dans le contrôle différentiel.
3. Calculer les contributions exactes aux budgets : octets UTF-8, nœuds, profondeur, conteneurs, séparateurs, croissance des nombres et statuts, résultat en cours et acquittement possible.
4. Mesurer séparément historique terminé, échéances actives, annulations et taille des données avant de choisir un index temporel.
5. Traiter une rétention segmentée ou compactée comme une évolution du contrat. Définir où retrouver le reçu exact et quoi répondre à une intention ancienne ; ne jamais libérer une identité en l'oubliant silencieusement.

Le premier critère de passage sera structurel : à taille d'état fixe, une commande supplémentaire ne devra plus reconvertir chaque ancien reçu. Le second sera comportemental : mêmes décisions d'admission, mêmes erreurs, mêmes résultats historiques, mêmes reprises, y compris au voisinage des plafonds. Le budget de confort sur Chromebook sera établi sur cette cible.

## 6. Généralité : conséquences pour les prochaines briques

**Les invariants appartiennent à leurs capacités.** Le même transport temporel peut servir à un transfert ou à une notification. Le premier conserve une quantité déplacée ; la seconde peut laisser l'émetteur informé. Une forme de graphe commune ne suffit pas à rendre ces lois interchangeables.

**Le propriétaire doit correspondre à l'invariant.** Une seule révision pour un monde entier créerait des conflits artificiels. À l'inverse, deux `apply` indépendants ne garantissent pas un transfert indivisible. Le premier magasin local réunira les emplacements dont le bilan doit être engagé ensemble. Des propriétaires distincts ne seront coordonnés qu'avec un contrat explicite de préparation/publication ou de transit durable.

**Le détail dépend de la décision autorisée.** Le plus petit fait utile est celui dont une variation peut changer une décision du profil. Une propriété de définition, une quantité détenue, une dérivation, une observation, une réservation et une entrée extérieure n'ont pas la même autorité ni les mêmes besoins de sauvegarde. Un cache supprimable ne doit pas changer une décision future. Une valeur inconnue n'est pas égale à zéro.

**L'identité ne doit pas être confondue avec un nom affiché.** Un changement de libellé ne modifie pas une loi. Une réattribution d'identifiants nécessite une bijection de leurs références ; toute influence sur un départage ou un tirage doit être déclarée. Supprimer toutes les comparaisons d'identité casserait la déduplication et la provenance.

Ces principes conduisent aux premières tranches suivantes, détaillées dans le [plan](PLAN_AVANCEMENT.md) : adresses et interfaces orientées ; nomenclature statique avec bilan pur ; occupation seulement avec la tranche utile d'indexation ; lien dirigé/contextuel autonome, puis avis différé. Les projets clients et leurs contenus spécialisés restent ultérieurs.

## 7. Preuves de conformité et limites restantes

Les régressions locales couvrent les valeurs nominales, les révisions d'import, la lecture sans effet et l'intercalation des phases. L'[oracle de parcours](../tests/test_checkpoint_paths.py), repris de la critique avec attribution, calcule ses attentes sur des entiers et tuples indépendants du tri du noyau : 24 ordres de soumission et trois choix d'annulation, soit 72 scénarios. Chaque scénario compare exécution directe et exécution avec reprises avant et après acquittement, avec répétitions et lectures supplémentaires.

Le [reçu du lot](../receipts/c01d-2026-12-26.json) consigne les commandes réellement exécutées, leurs résultats, les fichiers et leurs empreintes. Les reçus des lots précédents restent historiques et ne certifient pas rétroactivement ce nouveau code.

Le noyau reste une référence expérimentale, sans éviction, pour appels sérialisés et un propriétaire métier par composition. Aucun solveur physique, moteur relationnel complet, stockage durable, migration ambiguë, transaction multipropriétaire ou seconde implémentation linguistique n'est livré ici. La bibliothèque et les tests restent utilisables hors navigateur, hors réseau et sans dépendance de GPU.
