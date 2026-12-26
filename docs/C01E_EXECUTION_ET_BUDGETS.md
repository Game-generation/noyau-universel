# C01e — Exécution en mémoire et budgets de sauvegarde

**API expérimentale `0.1.0a5` — 26 décembre 2026 ; schémas filaires en version 1.** Ce lot traite le coût des reconversions de l’historique identifié par la [critique indépendante](https://github.com/ThomasValbret/noyau-universel/blob/52cee380d58269473045c601b6d29dbdc03fc411/analyses/c01/COUT.md) et mesuré dans [C01d](C01D_CORRECTIONS_ET_INSPECTION.md). La représentation d’exécution réutilise désormais les valeurs déjà validées et des fragments immuables de sauvegarde. Les résultats, erreurs, ordres de livraison, limites de rétention et données exportées gardent leur contrat.

Les quatre premières PR ont été fusionnées dans `main` avec l’autorisation de Quentin, dans l’ordre [1](https://github.com/ThomasValbret/noyau-universel/pull/1), [2](https://github.com/ThomasValbret/noyau-universel/pull/2), [3](https://github.com/ThomasValbret/noyau-universel/pull/3), [4](https://github.com/ThomasValbret/noyau-universel/pull/4). La base de ce lot est `fa502db20109702ab992f97d302e22b5dd359c4a`, dont l’arbre est celui de C01d. La [CI de cette base](https://github.com/ThomasValbret/noyau-universel/actions/runs/51887029560) a réussi sous Python 3.12 et 3.13. La branche de critique reste intacte et distincte.

## 1. Le problème et le changement

Un cycle consiste ici à planifier une commande, la traiter puis acquitter sa livraison. C01d reconstruit plusieurs fois les sauvegardes de la file et du propriétaire pendant ce cycle. Les commandes et reçus anciens sont donc décodés et revalidés alors qu’ils sont immuables. Ce travail augmente avec l’historique terminé, même lorsqu’une seule échéance est active.

C01e conserve trois représentations complémentaires :

| Représentation | Rôle | Propriété |
| --- | --- | --- |
| Valeurs typées et états publiés | Exécuter les commandes et consulter les résultats | Valeurs immuables, index privés et remplacement des structures lors d’une écriture |
| Fragments privés de document | Calculer les budgets du candidat et de sa réserve | Sous-arbres immuables réutilisés ; contributions exactes et composables |
| Document JSON public | Sauvegarder, transférer, examiner et reprendre | Schéma existant, copie fraîche ; admission complète à l’import |

Le module privé [`noyau/_wire.py`](../noyau/_wire.py) sert aux budgets. Il n’ajoute aucun type d’objet de jeu, service distant ou dépendance. Le propriétaire de commandes reste utilisable sans horloge ; la file temporelle reste utilisable sans règles métier ; leur composition reste facultative.

### File temporelle

La file conserve des fragments par rang et réutilise les charges utiles déjà admises. Modifier le statut d’une entrée remplace son enveloppe. Une copie privée de la file peut partager ses cartes jusqu’à la prochaine écriture : aucune carte partagée n’est modifiée en place.

La réserve majore déjà les compteurs futurs et la taille des statuts. Après une annulation ou une livraison, ces majorants restent valides. Si les plafonds changent, une vérification du document courant ne suffit pas à valider la réserve sous le nouveau profil : seul un contrôle de cette réserve renouvelle sa signature de validation.

### Propriétaire de commandes

Un index immuable donne accès aux reçus par identité. Une acceptation conserve les anciens reçus et leurs fragments, puis ajoute seulement le nouveau reçu et le nouvel état. La répétition exacte d’une commande acceptée retrouve toujours son résultat avant les contrôles de révision courante ou de saturation.

Un refus autonome conserve le comportement de C01b : il ne réserve pas l’identité et ne produit pas de reçu accepté. Les cartes et tuples candidats ne sont publiés qu’après validation.

### Composition temporelle

Une commande planifiée est canonisée une fois et conservée dans un index privé. Le traitement utilise cette valeur ; une inspection de progression n’a plus à décoder la prochaine commande lorsque les plafonds sont inchangés. Les refus terminaux de la livraison disposent également d’un index et de fragments réutilisables.

La composition continue de posséder ses composants privés. Elle construit un candidat isolé, contrôle le document complet, sa réserve et son état réel après acquittement, puis remplace l’état publié. Un résultat n’est donc pas exposé si son acquittement ne peut pas être validé sous les mêmes plafonds.

## 2. Contrôler exactement les budgets sans réencoder le passé

Chaque fragment porte cinq contributions :

- **Octets du document UTF-8 canonique**, avec guillemets, échappements, virgules, accolades et séparateurs.
- **Nombre de nœuds**, clés des objets comprises.
- **Profondeur maximale des conteneurs**, avec le conteneur racine au niveau un.
- **Taille maximale d’un conteneur**, liste ou objet.
- **Longueur maximale d’une chaîne en octets UTF-8**, clés comprises ; cette limite diffère de la longueur JSON après échappement.

Un conteneur compose les contributions de ses enfants. Un même fragment référencé deux fois compte deux fois dans le document, même si sa mémoire est partagée. Les fragments ne conservent aucun alias vers des listes ou dictionnaires modifiables fournis par un appelant.

Quand les cinq budgets passent, le contrôle ne matérialise aucun ancien sous-arbre. Quand un plafond est dépassé, le contrôle reconstruit le document et appelle le codec de référence. L’ordre initial des clés est préservé pour cette validation, avant la sérialisation canonique : si plusieurs limites sont dépassées, le diagnostic prioritaire reste celui du codec existant. Une optimisation des budgets ne doit pas transformer une erreur de profondeur en erreur de taille selon un nouvel ordre arbitraire.

Le codec public lui-même est inchangé. Les limites de taille ne sont ni relevées ni contournées. La rétention conserve les annulations et résultats : aucun historique n’est supprimé pour obtenir les mesures.

### Trois frontières de validation

1. **Entrée nouvelle** : mêmes vérifications publiques des identités, types, charges utiles, capacités et préconditions.
2. **Mutation d’un état déjà admis** : règles locales du protocole, validation du nouvel état métier, budgets composés et essai du futur acquittement. Les structures précédemment validées sont réutilisées.
3. **Import d’un instantané** : vérification complète du document, des composants et de leurs liens dans l’ordre historique, avant reconstruction des index de commandes. Aucun cache fourni par un client n’est cru ni chargé depuis la sauvegarde.

Si les constantes de plafonds du codec changent en cours d’exécution, le chemin historique complet est réactivé aux points correspondants. Cette compatibilité est testée ; elle n’introduit pas une nouvelle API de configuration à chaud.

Les callbacks et validateurs doivent rester purs conformément à C01b : leurs résultats dépendent des valeurs transmises et de définitions immuables versionnées. Le nombre d’appels de validation, l’identité mémoire d’une copie et l’organisation des caches ne sont pas des entrées métier. Réduire les validations répétées d’un état inchangé ne doit donc pas modifier les effets d’un modèle conforme.

## 3. Compatibilité, isolation et complexité

**Les sauvegardes restent en version 1.** Les exports canoniques des parcours comparés sont identiques à ceux de C01d, y compris au point de reprise entre traitement et acquittement. Les index et fragments sont des données dérivées privées, reconstruits en isolation depuis les données importées et publiés uniquement avec un état intégralement validé. Les applications continuent d’utiliser les mêmes méthodes publiques.

`export_state()` conserve volontairement son parcours complet et ses copies fraîches. Il reste proportionnel au document exporté ; sauvegarder l’historique entier à chaque image annulerait une partie du bénéfice. Un hôte choisit explicitement ses points de sauvegarde et peut utiliser `query_progress()` pour une inspection plus légère.

Le gain porte sur la suppression des reconversions des données anciennes pendant les opérations courantes. Il ne rend pas l’ensemble de la bibliothèque constant en temps ou en mémoire :

| Travail | Coût résiduel ou limite |
| --- | --- |
| Recherche d’un reçu | Accès moyen constant via l’index Python ; aucune garantie de temps réel dur |
| Mutation avec historique | Copies et agrégations de références encore proportionnelles à `H`, selon l’opération |
| Sélection des échéances | Parcours des entrées ; tri des entrées admissibles dans `preview_until` |
| Lecture de progression | Parcours de la file en `O(H)` ; aucun ancien contenu JSON converti avec des plafonds inchangés |
| Nouvel état et nouveau résultat | Coût lié à leur taille ; validation métier toujours exécutée |
| Export et import | Travail complet sur le document et les liens ; pas de stockage durable ajouté |
| Mémoire | Index et fragments supplémentaires, en échange de moins de reconstructions temporaires |

Les appels restent sérialisés par l’hôte. La copie lors des écritures n’établit pas une synchronisation entre threads ni une transaction entre plusieurs propriétaires métier. Une seule livraison traitée attend son acquittement. Le compactage, la fermeture coordonnée des phases et les changements de schéma restent des contrats distincts.

## 4. Preuves de non-régression

La version C01d au commit `639e2d6876c0185403ff593fb70b7eb85ec63223` est figée dans [`tests/reference_c01d`](../tests/reference_c01d), avec les empreintes des sept modules dans [`SOURCE.json`](../tests/reference_c01d/SOURCE.json). Les tests vérifient ces empreintes. Cette référence n’est pas incluse dans le paquet d’exécution et n’importe pas la nouvelle implémentation.

Le [harnais différentiel](../tests/test_c01e_differential.py) construit les types exacts de chaque version séparément à partir des mêmes entrées portables. Il compare les retours, diagnostics, sauvegardes canoniques après chaque opération et l’absence de mutation lors des erreurs. Il couvre :

- des parcours avec insertion de phase intermédiaire, refus, erreur de transition, état invalide, répétitions et coupures de reprise ;
- 384 opérations générées de façon déterministe sur huit traces, avec quotas de rétention et par instant ;
- sept profils fixes de plafonds, puis annulation et avance jusqu’à la borne entière ;
- 30 configurations autour des bornes exactes de taille, nœuds, profondeur, conteneurs et chaînes pour des résultats acceptés ou refusés ;
- 324 combinaisons d’état, opération et changement de plafonds ;
- 25 instantanés corrompus, dont plusieurs défauts simultanés pour vérifier la priorité des diagnostics ;
- la réservation du futur acquittement à `INT64_MAX` et la reprise après rétablissement des plafonds.

Les tests propres aux fragments comparent aussi 360 combinaisons de plafonds sur 120 arbres déterministes, ainsi que les valeurs limites, l’Unicode, les cycles et les sous-arbres partagés. Les tests de runtime interdisent les convertisseurs des anciens enregistrements pendant un cycle normal et vérifient l’indépendance des branches et des anciennes vues publiées.

La suite totale contient **194 tests**, dont les 145 tests précédents. L’oracle indépendant de 72 scénarios direct/reprise de C01d est conservé. Le [journal local](../receipts/c01e-tests-2026-12-26.txt) et le [reçu de livraison](../receipts/c01e-2026-12-26.json) décrivent les vérifications exécutées. Les résultats de CI sont attachés au commit publié dans GitHub Actions. Ces preuves portent sur les contrats essayés ; elles ne démontrent ni tous les historiques possibles ni un modèle physique ou social.

## 5. Mesures CPU et mémoire

Le [banc comparatif](../benchmarks/c01e_comparison.py) et son [relevé complet](../receipts/c01e-comparison-2026-12-26.json) utilisent un compteur entier abstrait. Pour chaque longueur `H`, une seule nouvelle commande est active. Un cycle mesure `schedule`, `process_next` et `acknowledge`. Une deuxième opération mesure `query_progress` avec une commande due.

Les créations d’entrées, restaurations, exports et vérifications restent hors chronométrage. Les versions alternent entre échantillons. Le comptage d’appels et les allocations sont mesurés dans des passes distinctes. Les préfixes `H=0` et `H=8` sont construits indépendamment des deux côtés ; pour `H=32` et `H=128`, le préfixe construit par C01e est importé et validé par C01d avant comparaison. Chaque cycle mesuré part de ce même état et doit produire le même instantané. Le mode `--prefix-mode public` permet de reconstruire aussi toute l’histoire dans la référence.

Mesure finale : Python 3.12.16 sur AMD EPYC 9V74, sept échantillons alternés par point ; trois passes de mémoire. Les durées ci-dessous sont les médianes de temps réel.

| Historique terminé `H` | Cycle C01d | Cycle C01e | Rapport observé C01d/C01e |
| --- | ---: | ---: | ---: |
| 0 | 9,91 ms | 2,14 ms | 4,6 |
| 8 | 66,68 ms | 2,00 ms | 33,3 |
| 32 | 266,88 ms | 2,57 ms | 104,0 |
| 128 | 1099,61 ms | 3,72 ms | 295,3 |

Le gain de ce microbanc augmente avec l’historique parce que C01d reconvertit de plus en plus de contenu ancien. Il ne faut pas appliquer ce rapport au débit d’un jeu entier. Les échantillons bruts et les durées CPU sont conservés dans le JSON.

| Appels durant un cycle | C01d, `H=128` | C01e, chaque `H` mesuré |
| --- | ---: | ---: |
| `codec.loads` | 6717 | 9 |
| `codec.dumps` | 2735 | 6 |
| `Command.from_wire` | 1160 | 1 |
| `ScheduledRecord.to_wire` | 2578 | 0 |
| `AcceptedReceipt.to_wire` | 1801 | 1 |

La seule conversion de reçu de C01e concerne le nouveau reçu. Les cinq comptes d’appels de `query_progress` sont nuls dans C01e sur les quatre points. Sa lecture reste un parcours des entrées : avec `H=128`, sa médiane passe ici de 136,13 µs à 6,23 µs.

**Le compromis mémoire est réel.** Les caches augmentent les allocations retenues avant le cycle, tandis que le surplus temporaire du cycle diminue :

| `H` | Retenu avant, C01d | Retenu avant, C01e | Surplus de pic, C01d | Surplus de pic, C01e |
| --- | ---: | ---: | ---: | ---: |
| 0 | 2,1 Kio | 16,1 Kio | 86,5 Kio | 64,4 Kio |
| 8 | 22,8 Kio | 164,7 Kio | 237,1 Kio | 63,8 Kio |
| 32 | 77,6 Kio | 598,1 Kio | 656,9 Kio | 64,2 Kio |
| 128 | 239,8 Kio | 2284,6 Kio | 2400,7 Kio | 73,8 Kio |

À `H=128`, la mémoire retenue tracée est environ 9,5 fois plus élevée. Le pic total durant le cycle reste dans ce relevé d’environ 2 640 Kio pour C01d et 2 358 Kio pour C01e : réduire les allocations temporaires n’efface pas le coût permanent des caches. Un hôte avec beaucoup de propriétaires doit dimensionner cette rétention, et une future optimisation mémoire devra conserver les mêmes garanties.

Les chiffres de mémoire sont les allocations Python suivies par `tracemalloc`, après restauration et collecte, puis le pic durant l’opération. Ils excluent les objets d’entrée déjà présents avant le traçage, les imports et le pic de restauration. Ils ne mesurent ni le RSS total ni la mémoire totale d’un jeu. Les petites allocations des variables de mesure ne sont pas soustraites.

Ces relevés concernent un hôte Linux x86-64 partagé. Les écarts de temps sont des observations de ce protocole ; les comptes d’appels démontrent la suppression des reconversions pour ce scénario. Aucun seuil de temps n’est imposé dans la CI. Le Chromebook ARM64 de Quentin reste à mesurer avant toute promesse de cadence ou de capacité.

## 6. Reproduire et poursuivre

Depuis la racine du dépôt, avec Python 3.12 ou ultérieur :

```bash
python3 -B -S -m unittest discover -s tests -v
PYTHONHASHSEED=0 python3 -B -S -m benchmarks.c01e_comparison \
  --prefixes 0,8,32,128 --samples 7 --progress-reads 100 \
  --memory --memory-samples 3 > comparaison-c01e.json
```

Le banc refuse les résultats si les sources ont changé pendant son exécution. Le JSON contient les empreintes du code et du script, les paramètres, l’environnement et les échantillons bruts. Il peut être exécuté depuis le dépôt sans installation, GPU, navigateur ou dépendance externe. Le paquet construit n’inclut que `noyau` ; le témoin et le banc restent dans les outils du dépôt.

La suite du projet reprend les deux preuves autonomes prévues : **C02a, adresses et interfaces spatiales**, et **C03a, lien dirigé et contextualisé sans carte ni horloge**. Les caches de C01e n’ont pas à devenir leur modèle de stockage. Avant d’ajouter un index temporel ou un port natif, les mesures devront séparer l’historique terminé, le nombre d’échéances actives, les annulations et la taille des contenus. Une optimisation de mémoire pourra également être évaluée contre le même témoin et les mêmes budgets. Voir [le plan d’avancement](PLAN_AVANCEMENT.md).
