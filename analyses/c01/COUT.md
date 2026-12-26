# Combien coûte une commande supplémentaire ?

[Sommaire](README.md) · [Programme de mesure](mesures.py) · [Données et durées brutes du cycle](mesures.json) · [Essai de capacité](capacite.py)

**Verdict.** Le temps logique peut avancer très loin en une opération. Le coût d’une opération croît fortement avec le passé conservé, même quand aucune ancienne tâche ne reste à traiter. Le meilleur premier levier est de dissocier la représentation d’exécution du format de sauvegarde. Un simple changement de structure de tri laisserait ici l’essentiel du travail observé.

## 1. Mesure sur la référence C01c

Linux x86-64, CPU déclaré AMD EPYC 9V74 80-Core Processor, CPython 3.12.16 avec `-B -S`. Un seul flux d’appels, aucun rendu, réseau ou stockage durable sollicité dans la boucle. Environnement de développement partagé, sans maîtrise de la fréquence ni de l’ordonnancement de la machine. **Ce relevé ne qualifie aucun appareil ARM64.**

Le [modèle](modele.py) incrémente un entier et rend le nouvel entier. Chaque commande vise la révision courante, a un identifiant distinct de longueur fixe et une échéance un tic plus tard. Le préfixe de H acceptations a été construit par les API publiques. Tous les résultats antérieurs sont acquittés. À chaque répétition, on restaure le même préfixe en dehors du cycle. On planifie, traite puis acquitte **une** commande. Il n’y a jamais plus d’une entrée en attente.

| H | Instantané initial en octets | Cycle médian en ms | p90 en ms | CPU médian en ms | Pic Python ajouté en Kio |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 994 | 11,33 | 13,47 | 11,34 | 87,9 |
| 8 | 10 999 | 83,47 | 108,60 | 83,52 | 248,8 |
| 16 | 21 057 | 135,71 | 171,90 | 135,54 | 389,3 |
| 32 | 41 185 | 274,65 | 344,34 | 274,62 | 711,0 |
| 64 | 81 442 | 506,92 | 806,73 | 506,89 | 1 341,6 |
| 128 | 162 158 | 1 201,01 | 1 472,37 | 1 188,75 | 2 554,4 |

Après un échauffement, onze répétitions par point. La médiane est la sixième observation triée, le p90 la dixième. Le chronomètre mural emploie `perf_counter_ns`, le temps du processus `process_time_ns`. Le pic est mesuré séparément avec `tracemalloc` démarré après restauration, une fois par point. Il ne couvre ni toute la mémoire résidente ni les allocations natives hors traceur. Les durées de cycle comprennent la légère instrumentation de leurs sous-étapes.

| H | Planifier | Traiter | Acquitter | Lire l’état | Avancer de 1 tic vide | Avancer ensuite de 10¹² tics vides | Restaurer depuis un dictionnaire |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 2,49 | 5,48 | 3,36 | 0,011 | 3,69 | 3,86 | 1,74 |
| 32 | 72,22 | 119,34 | 73,04 | 0,038 | 79,72 | 72,46 | 77,32 |
| 128 | 308,82 | 542,78 | 328,53 | 0,055 | 330,27 | 302,25 | 339,57 |

Toutes les valeurs de cette seconde table sont des médianes murales en millisecondes. Les médianes des parties ne s’additionnent pas nécessairement. Les deux avances suivent le cycle, avec H + 1 commandes conservées. Leur ordre est fixe. On peut constater le même ordre de grandeur, sans conclure que le grand saut est plus rapide. La lecture porte sur un état métier minuscule.

## 2. Le mécanisme compte davantage que le chronomètre

Le cycle médian est multiplié par environ 106 entre H = 0 et H = 128. Ce facteur dépend de la machine. Un comptage séparé par `sys.setprofile` permet de reproduire un résultat plus robuste sur le même code et le même scénario.

| Appels Python par cycle complet | H = 0 | H = 32 | H = 128 | Relation constatée aux six points |
| --- | ---: | ---: | ---: | --- |
| `ScheduledRecord.to_wire` | 18 | 658 | 2 578 | 20 H + 18 |
| `AcceptedReceipt.to_wire` | 9 | 457 | 1 801 | 14 H + 9 |
| `Command.from_wire` | 8 | 296 | 1 160 | 9 H + 8 |
| `codec.loads` | 62 | 1 726 | 6 718 | 52 H + 62 |
| `codec.dumps` | 47 | 719 | 2 735 | 21 H + 47 |

Un appel peut traiter une petite valeur ou un document complet. Ces nombres comptent des passages, sans donner la part exacte de CPU de chaque fonction. Ils s’expliquent par les [copies de file et de propriétaire](../../noyau/delivery.py#L278-L335), la [reconstruction des entrées et reçus](../../noyau/delivery.py#L186-L238), les [budgets et la simulation d’acquittement](../../noyau/delivery.py#L240-L276), puis le [parcours de chaque document par le codec](../../noyau/codec.py#L36-L104).

Sur ce chemin, relire au moins H éléments à chaque cycle entraîne un travail cumulé au moins quadratique avant saturation. La construction continue, chronométrée sur une seule passe, coûte 4,58 s pour 32 acceptations, 19,21 s pour 64 et 75,99 s pour 128. Ce sont des cumuls emboîtés, distincts des onze répétitions. Ni la loi exacte des temps ni un débit de jeu ne se déduisent de ces trois points. Une file de priorité optimise surtout les nombreuses échéances actives. Ici, une seule échéance suffit à reproduire le coût.

## 3. L’historique est aussi un budget de progression

Le [codec](../../noyau/codec.py#L22-L26) limite notamment un document à 1 048 576 octets et 65 536 nœuds, clés comprises. Le nombre d’entrées autorisé s’applique simultanément. Conserver les annulations et reçus préserve la déduplication, mais consomme ce budget.

Sur notre modèle, les [comptages directs](frontieres.json) donnent 126 nœuds à vide, puis 156 supplémentaires par commande acceptée et acquittée. Un résultat accepté en attente ajoute quatre nœuds par rapport à l’état acquitté. Les identifiants et entiers sont des feuilles du schéma, leur longueur influence les octets. À structure inchangée, `126 + 156 × 419 = 65 490`. Il reste 46 nœuds après acquittement.

**Vérification près de la borne.** [capacite.py](capacite.py) fabrique un préfixe de 418 résultats au format v1. Le générateur est comparé octet par octet aux parcours réels de longueurs 1, 2 et 3. La composition recharge le préfixe, exécute réellement le cycle 419, puis tente de planifier le 420ᵉ. [Le résultat](capacite.json) est `json_nodes`, état inchangé, avec 530 273 octets au repos et `max_entries = 1024`. Les 418 premières transitions de ce test de frontière n’ont pas été rejouées. **419 dépend de cette enveloppe précise.** Un autre état, un refus détaillé ou une commande volumineuse changent la limite.

## 4. Ordre des modifications que je testerais

1. **Garder ce chemin complet comme témoin.** Comparer les erreurs, les résultats historiques et les états canoniques après chaque opération sur les petits parcours. Préserver la preuve qu’un effet publié pourra être acquitté. Pour l’optimisation seule, conserver les plafonds et le schéma.
2. **Séparer l’état actif de son export.** Réutiliser les objets immuables et publier uniquement la différence validée. Indexer reçu et refus par identité, tout en conservant l’ordre canonique. Valider les liens modifiés au moment de publier. Garder la validation intégrale à l’import et comme contrôle différentiel. Les données mutables fournies à une transition restent isolées.
3. **Calculer les budgets par contribution.** Conserver taille, nœuds, profondeur relative et longueurs des conteneurs. Inclure séparateurs, écart d’encodage UTF-8, changement de nombre de chiffres, croissance des statuts et résultat en attente. Comparer les décisions d’admission et d’acquittement au codec réel, notamment juste sous et juste au-dessus de chaque plafond.
4. **Mesurer à nouveau avant de choisir un index temporel.** Varier séparément l’historique terminé, les échéances actives, les annulations et la taille des données utiles. Un tas, un index par tic ou une structure plus simple se jugent sur ce second banc. Toute clé conserve l’ordre `(tic, phase, rang)`.
5. **Traiter la rétention comme une évolution du contrat.** Un journal segmenté et un point de reprise peuvent déplacer le passé hors de la mémoire active. Il faut toujours retrouver le reçu exact promis ou définir une version avec horizon de rejeu explicite et refus des anciennes intentions hors horizon. Une empreinte seule ne restitue pas un résultat. Supprimer le journal sans définir le sort des doublons permettrait de réappliquer un effet.

Le premier critère utile d’une variante est structurel. Une commande supplémentaire, à taille d’état fixe, doit cesser de reconvertir chaque ancien reçu. Le second est fonctionnel. Rejouer les mêmes traces, y compris les refus, annulations, erreurs de révision et reprises avant acquittement. Ensuite seulement comparer latence, pic mémoire et coût de chargement sur la cible. Une réécriture native qui conserve les mêmes parcours répétés laisse le problème de croissance entier.
