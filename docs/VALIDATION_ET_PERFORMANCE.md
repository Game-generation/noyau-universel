# Validation, performances et admission des composants

**Statut : protocole progressif.** Les tests C01a à [C01e](C01E_EXECUTION_ET_BUDGETS.md) portent sur des valeurs, échéances, commandes et reprises abstraites. Un banc CPU du coût de l’historique est disponible ; les mesures publiées concernent l’hôte de développement x86-64. Les scènes inter-familles ci-dessous sont futures et ne conditionnent pas la livraison de ces fondations. Aucun nombre de cellules, de citoyens ou d’images par seconde n’est garanti sur Chromebook par ce document. Voir [F17](families/F17-validation.md) et [portabilité](PORTABILITE_ET_DEPENDANCES.md).

## 1. Trois questions de validation

Un composant doit répondre à trois questions distinctes : respecte-t-il son modèle ? S’intègre-t-il sans violer les contrats d’autres composants ? Son coût convient-il au contexte visé ? Un test de sauvegarde ne valide pas une loi physique ; une bonne cadence d’affichage ne valide pas les bilans de ressources.

La référence de correction est explicitée pour chaque cas : résultat analytique, invariant, modèle indépendant, comportement conservé d’un ancien jeu ou critère statistique. L’ancien moteur ne devient pas un oracle de vérité universel. Une différence peut corriger un défaut ; elle doit alors être documentée et soumise au critère pertinent.

## 2. Scènes communes

| Scène | Capacités sollicitées | Propriétés recherchées |
| --- | --- | --- |
| S01 — Pièce sous accélération | Espace, matière, repère, champ et appui | Orientation du poids apparent ; support ; domaine du modèle |
| S02 — Habitat posé et chute libre | Champs et conversions de repère | Réaction de sol conservée ; annulation commune dans le repère en chute libre ; marées si modèle actif |
| S03 — Laboratoire avec porte et conduite | Assemblages, passages, réseau et tâches | Interface unique ; débit/accès invalidés à l’ouverture ; bilan de matière |
| S04 — Atelier médiéval | Même géométrie, matériaux et processus | Pas de dépendance à catalogue SF ; travail interrompu ; produit réellement construit |
| S05 — Relations sans carte | Identités, dates, observations et liens | Aucun import physique ; liens dirigés ; connaissance retardée ; reprise |
| S06 — Société agrégée | Groupes, institutions, cohortes et échanges | Pas d’obligation de corps individuels ; un seul registre d’effectifs ; norme distincte de paiement |
| S07 — Patron puis réalisation | Génération et capacités cibles | Budget borné ; échec sans objets fantômes ; plan distinct de construction |
| S08 — Migration d’un service | Ancien fournisseur, nouveau fournisseur, reprise | Comparaison sans effets dupliqués ; transfert d’autorité ; sauvegarde restaurable |

Ces scènes sont petites et paramétrables. Elles deviendront des cas de conformité lorsque les capacités correspondantes seront disponibles. Leur intérêt futur ne justifie pas de développer immédiatement des constituants thématiques. Les tests de fondation actuels restent indépendants de tous ces scénarios.

## 3. Invariants et essais ciblés

| Risque | Épreuve significative |
| --- | --- |
| Double dépense | Deux travaux demandent la même quantité limitée ; un seul engagement valide ou partage explicite |
| Effet dupliqué | Même commande/reçu livré deux fois, avec sauvegarde entre les livraisons |
| Temps dépendant du dessin | Même journal de commandes avec rendu absent, lent, rapide et irrégulier |
| Lecture causale | Multiplier les consultations sans changer la trajectoire ni les tirages de simulation |
| Avance trop longue | Un contact ou une pénurie survient avant la cible ; toutes les propositions couplées s’arrêtent à la frontière |
| Arrondi causal | Deux dates proches non commutatives deviennent ambiguës ; refus, affinement ou politique annoncée |
| Perte de stock au raffinement | Somme des enfants et quantités en transit comparées au parent ; sources/pertes explicites |
| Individus réinventés | Rencontrer une identité, agréger puis détailler ; identité, engagements et faits protégés conservés |
| Monde omniscient | Un fait privé ne modifie pas les décisions d’un acteur non informé |
| Dépendance cachée | Import et exemple autonome avec seulement les capacités requises et fournisseurs minimaux |
| Panne de module | Erreur avant engagement sans état partiel ; indisponibilité distincte de mode simple |
| Transformation mécanique | Changement de masse sur corps actif refusé ou traité par politique conservatrice déclarée |
| Reprise incomplète | Arrêt pendant tâche, réserve ou message en transit ; reprise sans oubli ni double effet |

Les tests doivent inclure les frontières et cas négatifs du contrat, pas seulement répéter l’implémentation. Une simple valeur calculée une fois ne remplace pas un test de conservation sur un parcours composé.

## 4. Profils de conformité

**E — Exact discret** : comparer états canoniques, identifiants, ordre, réservations et effets. Même entrée, modèles et versions doivent produire la même sortie dans la matrice annoncée.

**N — Numérique tolérant** : déclarer tolérances absolues/relatives, domaine d’entrée, erreurs de conservation et événements aux seuils. Comparer plusieurs pas pertinents lorsqu’une incertitude sur l’intégration le justifie. Ne pas accepter une position finale proche si les collisions ou conséquences diffèrent illicitement.

**S — Statistique** : préciser la grandeur étudiée, les échantillons, le critère choisi à l’avance et les limites. Une variation statistiquement acceptable ne permet pas de modifier des identités déjà déterminées ou de perdre des stocks exacts.

Le passage Python/Nim réutilise les mêmes entrées et vecteurs de conformité. Les optimisations sont comparées avec les options de compilation, types, tolérances et versions. Les garanties ne dépassent jamais les configurations effectivement vérifiées.

## 5. Protocole Chromebook

Le premier relevé renseigne modèle de processeur, architecture, mémoire disponible, environnement Linux, interpréteur, compilateur éventuel, mode d’alimentation et définition de l’affichage utilisé. Les résultats de la machine de développement sont publiés séparément.

Mesurer séparément : démarrage/import, lecture des définitions, construction d’un état, avance sans rendu, pics d’activité, sauvegarde/reprise, projections et dessin. Mesurer durée médiane, percentile élevé défini, mémoire maximale, tailles de files/caches, nombre de composants actifs et retard accumulé. Les seuils de confort sont fixés après la première mesure de référence, puis conservés pour évaluer les évolutions ; ils ne sont pas ajustés rétrospectivement pour faire passer un lot.

Faire varier une dimension à la fois : grille 1 m/0,5 m à scène physique identique ; monde dense/creux ; liens rares/denses ; réseau au repos/actif ; événements clairsemés/simultanés ; petit/grand historique. Le nombre théorique de cellules adressables ne doit pas être confondu avec le nombre réellement alloué.

Le protocole vérifie l’exécution sans contexte graphique et sans réseau. Il ne prétend pas désactiver le compositeur de ChromeOS : la contrainte du composant est de ne pas dépendre d’un GPU de calcul ou d’une accélération de dessin pour son usage minimal.

## 6. Optimiser après avoir identifié le coût

L’ordre proposé est : réduire le travail inutile ; améliorer les index et la représentation ; traiter par lots ; séparer le froid et l’actif ; ajuster les modèles de résolution explicitement ; porter une boucle mesurée ; paralléliser les tâches indépendantes. Les gains sont rapportés avec leurs effets sur mémoire, précision et maintenance.

Une optimisation qui change le modèle est une nouvelle configuration, pas une accélération transparente. Les résultats avec agrégation de population ne sont pas comparés à un modèle individuel comme s’il s’agissait du même calcul.

Le [banc C01](../benchmarks/c01_history.py) fait varier l’historique terminé avec une seule commande active. Ses relevés [de référence](../receipts/c01d-history-baseline-2026-12-26.json) et [C01d](../receipts/c01d-history-2026-12-26.json) distinguent chronométrage, profilage des appels et allocations Python. Ils conservent les empreintes des modules exécutés. La répétition des reconversions de reçus justifie de séparer représentation d’exécution et sauvegarde avant de choisir un index temporel ou un port natif. L’inspection légère ajoutée en C01d ne corrige pas ce coût des mutations.

Le [contrôle différentiel C01e](../tests/test_c01e_differential.py) compare les mêmes traces à la référence C01d figée : résultats, erreurs, état canonique, reprise, refus sans effet et possibilité d’acquittement après publication. Pour les budgets incrémentaux, comparer aussi les décisions aux plafonds réels du codec, aux frontières UTF-8, profondeur, nœuds, taille des conteneurs et croissance des compteurs. Une baisse du coût obtenue en admettant un état non sauvegardable est un échec.

Le [banc comparatif C01e](../benchmarks/c01e_comparison.py) mesure séparément les cycles et les lectures, avec temps, comptes d’appels et allocations dans des passes distinctes. Le [relevé](../receipts/c01e-comparison-2026-12-26.json) porte sur les historiques 0, 8, 32 et 128 avec une seule commande active. Les caches suppriment la reconversion du contenu historique au profil constant mais augmentent la mémoire retenue. Le [rapport](C01E_EXECUTION_ET_BUDGETS.md) donne ce compromis, les coûts résiduels et les limites de la mesure. Aucun seuil chronométrique n’est imposé par la CI.

Le [relevé C10a](../receipts/c10a-changes-2026-12-26.json) et son [script](../benchmarks/c10a_changes.py) comptent les invalidations sur 1 000 instances : aucune reprojection ni dessin au repos ; une seule instance reprojetée après un déplacement local. Un adaptateur de comptage observe les appels de dessin. Ce résultat ne mesure ni la cadence de Tk ni le Chromebook. La recette native séparée ouvre réellement une fenêtre Tk sous Xvfb dans le job `graphics-native`, sans exiger d’accélération 3D.

Le [relevé C02c](../receipts/c02c-counts-2026-12-26.json), produit par le [script d’occupation](../benchmarks/c02c_occupancy.py), conserve les comptes de stockage, candidats et tests de paires sur 1 000 occupations espacées. Il vérifie une couverture recalculée et 999 enregistrements partagés après modification locale, ainsi que le stockage d’un grand volume en une seule référence. Les requêtes elles-mêmes restent calculées à la demande ; les compteurs ne sont pas un benchmark de fluidité. Les [vecteurs de conformité](../tests/fixtures/c02c-vectors.json) donnent des entrées/sorties utilisables pour un futur portage, sans créer un format de sauvegarde runtime.

## Trajets et interactions C02d

Le contrôle de translation est comparé à un oracle indépendant qui partitionne les temps critiques, puis évalue les recouvrements sur les intervalles. Il couvre mouvements relatifs, tangences, unions, parois minces et diagonales. Les régressions numériques portent sur l'enveloppe conservatrice et la cohérence de la pose finale arrondie avec C02c.

Les tests d'interaction distinguent capacités émises/acceptées, formule commune/spécialisée, score/stock, remplacement/pénétration, plan courant/périmé. Les contrôles secondaires et finaux partagent le même budget. Un refus tardif doit préserver tous les participants, y compris dans l'adaptateur graphique.

Le [banc C02d](../benchmarks/c02d_interactions.py) produit le [relevé de coût](../receipts/c02d-costs-2026-12-26.json) sur 1 000 objets dont deux changent. Il sépare nombre de tests, couvertures recalculées, objets réutilisés, durée murale de préparation et allocations Python tracées. Les cinq séries de cent préparations partent du même état ; la médiane porte sur les cinq moyennes de séries, pas sur les latences individuelles. `time.perf_counter` ne mesure pas le temps CPU du processus. Construction de scène, rendu, stockage et intégration temporelle sont exclus. La mémoire tracée ne mesure ni le RSS du processus ni les allocations natives. Ces résultats sur hôte partagé ne qualifient pas le Chromebook.

## Mécanique élémentaire C04a

Les trente tests de [C04a](../tests/test_mechanics.py) comprennent neuf vecteurs de conformité et des calculs indépendants rationnels. La convergence est vérifiée sous accélération constante : pour une durée totale fixe, diviser le pas par deux divise l’erreur de position du modèle par deux. Cela ne qualifie ni les contacts ni une stabilité universelle pour tous les systèmes mécaniques.

Le [banc autonome](../benchmarks/c04a_mechanics.py) et son [relevé](../receipts/c04a-costs-2026-12-26.json) mesurent un corps avec 0, 1, 16 ou 128 contributions de force. Les horloges de durée murale et de temps CPU du processus sont distinctes. Les moyennes de cinq séries de mille calculs, puis leurs médianes, décrivent cet hôte partagé ; les sources sont construites avant le chronométrage. Une passe séparée relève les allocations Python d’un résultat retenu, sans mesurer le RSS. Géométrie, affichage, sauvegarde et performances Chromebook restent hors mesure.

Les [exemples exécutés et liens vérifiés](../receipts/c04a-docs-2026-12-26.json), le [paquet isolé](../receipts/c04a-package-2026-12-26.json) et le [reçu](../receipts/c04a-2026-12-26.json) complètent la recette. Importer la mécanique ne charge aucune autre famille. L’occupation, les interactions et l’export SVG conservent leurs imports indépendants.

## Appui, réveil et publication C04b

Les [tests d’appui](../tests/test_mechanics_motion.py) et leurs [dix vecteurs](../tests/fixtures/c04b-vectors.json) couvrent contact, glissement, refus sur le second segment, budget global, départ sous le plan, arrondis d’atterrissage, retrait d’appui et preuve de repos invalidable. Les [tests du raccord graphique](../tests/test_graphics_mechanics.py) vérifient la publication commune, les états périmés, les échecs de préparation/publication, la concordance des formes, l’indépendance de la caméra et la conservation de la physique d’un objet masqué.

Le [banc C04b](../benchmarks/c04b_mechanics.py) et son [relevé](../receipts/c04b-costs-2026-12-26.json) utilisent 1 000 occupants espacés. Une pièce de 6 × 3 × 2 m reste un seul occupant avec une seule boîte. Le contact puis le glissement effectuent deux recalculs de couverture et réutilisent les 999 autres occupants. Les quatre requêtes d’index n’y examinent aucune paire : ce cas creux ne mesure pas un monde rempli de contacts.

Après validation du repos sur l’instantané, cent répétitions sous la même gravité avec budget géométrique nul ne font ni requête ni recalcul de couverture. La réaction d’appui reste calculée et attribuée. Retirer le support invalide la preuve et réveille le mouvement. L’initialisation séparée du cas au repos ne simule aucun freinage du cas précédent.

Le chronométrage distingue durée murale et temps CPU, cinq séries de cent préparations depuis la même source. Une passe distincte mesure les allocations Python avec le plan retourné retenu ; elle ne mesure pas le RSS. Les copies de dictionnaires subsistent pour les corps mobiles. Ni ces durées ni l’absence de requête au repos ne garantissent une cadence sur le Chromebook.

Les [exemples et liens](../receipts/c04b-docs-2026-12-26.json), le [paquet isolé](../receipts/c04b-package-2026-12-26.json) et le [reçu courant](../receipts/c04b-2026-12-26.json) fixent l’état validé. La CI native conserve le parcours existant ; l’adaptateur mécanique est exercé sans fenêtre dans la suite Python et les exemples. Aucune commande de gravité n’est ajoutée à l’atelier Tk dans ce lot.

## Stocks conservatifs C05a

Les [tests C05a](../tests/test_stocks.py) comprennent onze [vecteurs manuscrits](../tests/fixtures/c05a-vectors.json), des bilans indépendants calculés sur les préfixes des lots, les limites entières, les refus tardifs et la conservation séparée des ressources. La suite distingue un total nul connu d’une ressource inconnue, un lot vide d’un transfert nul invalide, et un cycle admissible d’un dépassement temporaire de capacité.

Le [banc C05a](../benchmarks/c05a_stocks.py) et son [relevé](../receipts/c05a-costs-2026-12-26.json) mesurent un registre de 1 000 bacs. Un transfert change deux valeurs et réutilise les 998 autres ; les définitions et totaux conservés sont partagés. Une somme indépendante vérifie le cache hors chronométrage. Le dictionnaire des références aux bacs reste copié, donc aucune complexité totale constante n’est revendiquée.

Les cinq séries de mille préparations partent du même état déjà construit. Elles distinguent temps mural et CPU du processus ; une passe séparée relève les allocations Python avec le plan conservé. Construction, publication, oracle, rendu et persistance sont exclus. Les nombres décrivent l’hôte partagé et ne qualifient pas un débit Chromebook. Un lot refusé à la troisième demande et un cycle sans changement final complètent les comptes de comportement.

Le [reçu](../receipts/c05a-2026-12-26.json), les [exemples et liens vérifiés](../receipts/c05a-docs-2026-12-26.json) et le [paquet isolé](../receipts/c05a-package-2026-12-26.json) conservent les preuves de livraison. L’import du stock ne charge aucune autre famille, y compris la mécanique désormais disponible dans le même paquet.

## Information reçue et effets C03b

Les [tests de valeurs et d’inbox](../tests/test_information.py), [de livraison](../tests/test_information_delivery.py) et [d’effet relationnel](../tests/test_information_relations.py) couvrent les trois dates, l’absence de révélation avant réception, les refus d’effet et les échecs sans publication partielle. Des sauvegardes volontairement incohérentes éprouvent les liens entre avis, file, état reçu, commande et résultat. La comparaison canonique distingue notamment `1` et `true` dans le manifeste d’une règle.

Les [douze vecteurs C03b](../tests/fixtures/c03b-vectors.json) sont écrits à la main. Leur [oracle](../tests/test_information_vectors.py) calcule l’ordre par dates/phases/rangs et les valeurs rationnelles sur des enregistrements bruts, puis compare les scénarios avec et sans reprises intermédiaires. Les contradictions d’assertions distinctes sont conservées ; une identité d’assertion ne change pas de définition dans l’historique local.

Le [banc C03b](../benchmarks/c03b_information.py) et son [relevé](../receipts/c03b-costs-2026-12-26.json) font varier 0, 8 et 32 réceptions conservées. Admission, réception, lecture et restauration sont mesurées séparément, avec et sans effet relationnel. Chaque opération mutante part d’une restauration fraîche hors chronométrage ; la restauration a sa propre mesure. Les compteurs de callbacks/JSON et les allocations Python sont relevés dans des passes séparées des horloges murale et CPU. Les lectures immuables `received()` réutilisent leurs valeurs ; la validation d’une réception et la reprise parcourent encore l’historique. Ces mesures n’imposent aucun seuil chronométrique à la CI et ne qualifient pas le Chromebook.

Les [exemples exécutés](../receipts/c03b-docs-2026-12-26.json), le [paquet isolé](../receipts/c03b-package-2026-12-26.json) et le [reçu](../receipts/c03b-2026-12-26.json) fixent les preuves du lot. Les imports de l’information sans relations/espace et de C03a sans information sont vérifiés séparément. Le parcours graphique historique reste couvert par la CI ; aucune interface de communication ou de locomotion n’est ajoutée à l’atelier.

## Déplacements prescrits datés C04c.1

Les [tests C04c.1](../tests/test_locomotion.py) vérifient les deux règles temporelles, les repères et unités explicites, les points 2D/3D, l’arrivée exacte et les limites des valeurs portables. Une lecture calcule la position depuis l’origine et le début du segment ; la suite de dates interrogées ne change donc pas son résultat. La vitesse maximale fixe le premier tic d’arrivée admissible, sans dépassement dû à un arrondi vers le bas. Les positions intérieures non représentables dans le profil rationnel sont refusées explicitement.

Les [vecteurs manuscrits](../tests/fixtures/c04c1-vectors.json) et leur [oracle indépendant](../tests/test_locomotion_vectors.py) comparent la progression et les durées à des calculs de référence, sans utiliser le calcul de racine du module. Le [banc](../benchmarks/c04c1_locomotion.py) et son [relevé](../receipts/c04c1-costs-2026-12-26.json) séparent la préparation d’un plan, son échantillonnage et les allocations Python. Ils ne mesurent ni une foule, ni la vérification d’obstacles, ni une cadence d’affichage ou la cible ARM64.

Le [guide](C04C1_DEPLACEMENTS_DATES.md), les [exemples vérifiés](../receipts/c04c1-docs-2026-12-26.json), le [paquet isolé](../receipts/c04c1-package-2026-12-26.json) et le [reçu](../receipts/c04c1-2026-12-26.json) délimitent la tranche livrée. C04c.2 fournit maintenant le parcours et l’attente ; C04c.3 ajoute l’exécution interruptible avec ses propres preuves ci-dessous. Le raccord spatial facultatif reste C04c.4. Le résultat pur de C04c.1 est une proposition de position datée ; il ne publie aucune pose et n’accorde aucun passage à travers un obstacle.

## 7. Preuves et intégration à l’outillage

Chaque livraison conserve la version du code, les paramètres, entrées, graines/états pertinents, environnement, commandes réellement exécutées, résultats et limites. Les rapports distinguent proposé, exécuté, réussi, échoué et non testé. Les preuves historiques du Vaisseau et du Germe restent des preuves de ces instantanés ; elles ne certifient pas le nouveau noyau.

Un adaptateur **Omnitest** pourra ultérieurement lancer les commandes de conformité et de mesure. Le format de sortie et les codes de retour seront documentés ; le noyau ne dépendra pas d’Omnitest pour être importé. Aucun serveur ni campagne payante ne sont requis par ce plan.

Un lot est admis lorsque son usage autonome, ses garanties et ses limites sont démontrés. Les modifications documentaires se vérifient par leurs liens et leur cohérence. Les changements de contrat reçoivent des cas négatifs et positifs, les mutations un contrôle d’absence d’effet partiel et de rejeu, les échéances une reprise au point critique, les optimisations une comparaison à leur témoin. Le [reçu C01e](../receipts/c01e-2026-12-26.json) distingue les tests exécutés et les travaux restant à faire.

## Parcours composés et attentes C04c.2

Les [tests C04c.2](../tests/test_routes.py) et [vecteurs indépendants](../tests/test_routes_vectors.py) vérifient qu’un parcours suit les étapes fournies, conserve ses angles et ses attentes, et choisit la bonne étape aux frontières. La progression globale est une progression en temps, distincte de la distance parcourue. Les consultations denses, espacées ou inversées ne changent aucune future position. Une route refusée pour son budget ou pour une étape tardive invalide ne devient jamais un préfixe annoncé arrivé.

L’export de la définition est facultatif. Les tests exercent un calcul sans appel à l’export global, un refus d’export qui préserve les consultations, puis une reconstruction qui recrée segments et index à partir des entrées. Le budget d’étapes reste celui de l’hôte et ne provient pas du document importé. Aucun journal, fichier, propriétaire de pose ou stockage de positions intermédiaires n’est imposé par ce calcul.

Le [banc de coût](../benchmarks/c04c2_routes.py) fait varier le nombre d’étapes. Il sépare préparation, consultation d’une étape, export explicite, encodage d’un enregistrement déjà préparé et reconstruction. Les consultations ne rejouent pas l’historique ; les validations et encodages locaux de chaque segment C04c.1 restent comptabilisés à la préparation. Les mesures CPU et de temps écoulé sont distinctes, les allocations Python sont observées séparément, et un export refusé n’est pas transformé en mesure de reprise réussie.

Voir le [guide](C04C2_PARCOURS_ET_ATTENTES.md), les [exemples exécutés](../receipts/c04c2-docs-2026-12-26.json), les [mesures](../receipts/c04c2-costs-2026-12-26.json), le [paquet isolé](../receipts/c04c2-package-2026-12-26.json) et le [reçu](../receipts/c04c2-2026-12-26.json). Ces preuves portent sur un parcours prescrit, pas sur une activité exécutée, une recherche de chemin ou une autorisation de passage. La qualification Chromebook/ARM64 reste ouverte.

## Exécution interruptible C04c.3

Les [tests du contrôleur](../tests/test_route_execution.py) vérifient les opérations complètes : préparation sans effet, publication d’un snapshot, une révision par changement daté, refus atomique, pause/reprise des déplacements et des attentes, remplacement depuis la position atteinte et arrivée à sa date réelle. Lire l’état courant ne fait avancer ni la position ni l’horloge et ne réévalue pas le parcours. La reprise d’un trajet suspendu conserve sa définition et son index ; l’arrêt et l’arrivée libèrent la route du contrôleur, mais l’hôte peut encore retenir ses propres anciennes références.

Les [vecteurs](../tests/fixtures/c04c3-vectors.json) et leur [oracle](../tests/test_route_execution_vectors.py) comparent les chronologies par un calcul cumulatif distinct du moteur. Les faits de déplacement sont indépendants du nombre de consultations aux dates représentables ; le compteur de révision représente les publications, pas une grandeur physique. Les tests de [reprise facultative](../tests/test_route_execution_state.py) comparent la continuation après reconstruction et refusent les états courants contradictoires. Ils ne prétendent pas attester un historique que le format choisit de ne pas conserver.

Le [banc](../benchmarks/c04c3_execution.py) distingue les lectures passives, les avances actives ou suspendues, les commandes d’interruption et l’export explicite. Les parcours sont préparés hors chronométrage ; leur construction est mesurée séparément dans le relevé C04c.2. L’avance suspendue utilise un tic logique de la simulation ; le libellé anglais `wall-clock tick` de ce scénario dans le script ne désigne pas le temps mural mesuré par le chronomètre. Les compteurs de travail vérifient l’absence de reconstruction de route et d’encodage dans les avances, pauses et reprises. Le relevé inclut les limites de ses chronomètres et une observation séparée de la mémoire, sans promettre une fréquence d’affichage ou un débit de foule. Les mesures d’un hôte partagé x86-64 ne qualifient pas un Chromebook ARM.

Voir le [guide](C04C3_EXECUTION_ET_INTERRUPTION.md), les [exemples exécutés](../receipts/c04c3-docs-2026-12-26.json), les [mesures](../receipts/c04c3-costs-2026-12-26.json), le [paquet isolé](../receipts/c04c3-package-2026-12-26.json) et le [reçu](../receipts/c04c3-2026-12-26.json). La publication locale ne vaut pas transaction avec une scène ou un stock. L’admission du chemin réellement parcouru et sa composition avec la pose restent le lot C04c.4.
