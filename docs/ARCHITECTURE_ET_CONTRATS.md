# Architecture et contrats communs

**Statut : proposition de conception, 26 décembre 2026.** Les signatures ci-dessous décrivent l’architecture visée. Les capacités expérimentales effectivement implémentées sont recensées dans le [plan d’avancement](PLAN_AVANCEMENT.md) ; le [profil graphique C10a](C10A_BRIQUES_GRAPHIQUES.md) donne une façade pratique sans imposer ces opérations conceptuelles à chaque forme. Voir [les décisions](DECISIONS.md) et [l’arbre](ARBRE_DES_FAMILLES.md).

## 1. L’unité de conception : une responsabilité testable

Une brique possède un rôle assez petit pour être testée seule, assez complet pour être utile à une application. Un vecteur, une cellule ou un seuil est une primitive ; une recherche de chemin, une loi d’évolution ou un contrat d’échange est un processus ; un habitat peut être décrit comme un objet agrégé ou comme un assemblage, selon le contrat utile. Les trois ont leur place, sans exiger la même forme de classe.

On distingue cinq niveaux :

| Niveau | Contenu | Exemple |
| --- | --- | --- |
| Valeur | Donnée sans identité persistante propre | Masse, durée, direction, intervalle de confiance |
| Entité | Identité stable et état dont un module est propriétaire | Objet, acteur, relation, groupe |
| Opérateur | Transformation contrôlée d’entrées en sorties | Projection, intégration, tri, dégradation |
| Service | Frontière utilisable par un client | Réserver un stock, interroger un passage, proposer une action |
| Composition | Assemblage choisi de services et de règles | Atelier avec production, relation de travail et institution |

Dans C10a, la définition graphique est une ressource partagée, l’instance graphique porte une identité de présentation et la vue possède ses caches. La cellule de grille est une adresse : elle ne crée pas une entité. L’objet métier, lorsqu’il existe, garde sa propre identité et ses propriétés ; un lien explicite relie son apparence à cet objet. Ni l’emprise ni le nombre de formes dessinées n’imposent la décomposition matérielle.

Une famille regroupe des responsabilités proches. Elle ne doit pas devenir une classe `UniversalEntity` avec masse, croyances et dettes sur chaque cellule. Les composants peuvent employer tableaux, graphes, structures spécialisées ou objets selon leurs coûts. L’architecture n’impose ni ECS global, ni héritage universel, ni base de données unique.

La généralisation est justifiée lorsqu’une même responsabilité sert à deux contextes différents avec le même contrat. Une extension propre à un seul jeu reste possible, mais elle réside dans son profil ou son adaptateur, sans champs obligatoires dans toutes les entités.

## 2. Socle de données minimal

F00 spécifie des types d’échange et les erreurs. Une fonction pure n’est pas obligée de recevoir tout ce socle : seules les valeurs qu’elle utilise lui sont transmises.

| Donnée | Contrat nécessaire | Extension facultative |
| --- | --- | --- |
| Identifiant | Espace de noms, identité stable, égalité définie | Étiquette lisible, index local, provenance de génération |
| Quantité | Valeur, dimension et unité définies par le schéma | Incertitude, qualité, méthode de mesure |
| Référence | Identifiant cible, type attendu, politique si absent | Résolution différée ou référence externe |
| Version | Schéma et révision de l’état consommé | Version d’implémentation, empreinte du contenu |
| Date | Horloge et instant ; ordre comparable seulement après conversion déclarée | Intervalle d’incertitude, temps propre, calendrier |
| État | Propriétaire, domaine valide, version | Qualité de résolution, diagnostic d’approximation |
| Commande | Identifiant d’intention, cible, arguments, préconditions | Auteur, échéance, clé de déduplication persistante |
| Événement | Identifiant, type, date effective, cause, résultat accepté | Date d’observation, visibilité, groupe transactionnel |

L’unité peut être portée par le schéma plutôt que répétée dans chaque élément d’un tableau. Une valeur de chaleur n’est pas une température ; une puissance n’est pas une énergie ; un score de confiance n’est pas une probabilité sans modèle qui l’établisse. Une capacité d’inventaire et un volume géométrique peuvent être reliés, mais ne sont pas synonymes.

Les identifiants survivent aux renommages, aux changements d’affichage, aux tris et au chargement. Les références à un objet retiré deviennent explicitement absentes ou historiques. Un index de tableau n’est pas une identité durable. Les périodes d’existence sont conservées lorsque l’histoire en dépend.

## 3. Contrat d’un service

Chaque service publié fournit une fiche compatible avec le [modèle de brique](templates/FICHE_BRIQUE.md). Elle contient :

1. Sa responsabilité et ce qu’il ne possède pas.
2. Les données nécessaires et leurs unités, domaines, conventions et schémas.
3. Les commandes acceptées, préconditions, erreurs et effets validés.
4. Ses lectures, écritures et invariants, ainsi que l’autorité de chaque champ.
5. Ses exigences temporelles et la manière dont il interrompt une avance.
6. Les capacités requises, facultatives et incompatibles.
7. Son comportement autonome et les politiques d’absence de service.
8. Les limites de coût, de taille et de précision.
9. L’export/reprise de l’état, y compris actions en cours et aléatoire.
10. Les cas de conformité et le profil de reproductibilité revendiqué.

Une façade minimale peut exposer ces opérations conceptuelles :

| Opération | Résultat et garantie |
| --- | --- |
| `describe()` | Capacités, versions, domaines d’emploi et exigences de composition |
| `query(request, view)` | Lecture d’une vue identifiée, sans effet métier |
| `validate(command, view)` | Acceptation ou erreurs explicites, sans mutation |
| `prepare(command_or_interval, view)` | Proposition d’effets, préconditions et prochaine frontière temporelle |
| `commit(prepared, authority)` | Publication atomique du changement accepté par son propriétaire |
| `export_state()` / `import_state(...)` | État complet, versionné ; import invalide sans effet partiel |

Un calcul pur peut n’exposer qu’une fonction. Un moteur intégré à un ordonnanceur existant peut n’exposer que la transition et ses échéances. Ces opérations n’obligent pas chaque brique à implémenter une façade dynamique identique. Un futur port natif peut les regrouper en appels par lots.

## 4. Dépendances et composition

**Trois graphes distincts** doivent être documentés : imports de code, besoins de capacités, effets à l’exécution. Une relation peut dépendre des contrats temporels sans importer l’ordonnanceur de F01. Un réseau de fluides peut utiliser un fournisseur de positions sans importer la grille F02. Un profil complet peut relier ces deux moteurs.

La composition reçoit une liste de services et de connexions explicites. Elle vérifie les versions, unités, repères, horloges, droits d’écriture, règles de résolution, capacités et limites. Une connexion générique `on_event -> anything` ne suffit pas : la cible, la sélection des événements, la règle de conversion et l’effet doivent être identifiés.

```mermaid
flowchart TD
  P["Profil de simulation"] --> C["Vérification des contrats"]
  C --> T["Ordonnancement et transactions"]
  T --> A["Moteur physique"]
  T --> B["Moteur relationnel"]
  A --> V["Vues de lecture"]
  B --> V
  V --> I["Interface choisie"]
  I --> T
```

Les flèches représentent des responsabilités d’orchestration, pas des dépendances obligatoires entre moteurs. Le profil relationnel peut omettre complètement le moteur physique. Le profil physique peut omettre complètement les relations.

Un besoin est **obligatoire pour une capacité**, pas automatiquement pour toute une famille. Par exemple, « passage soumis à un droit » exige un évaluateur de droits ; « recherche de chemin géométrique » n’en exige pas. En son absence, l’application peut refuser la première capacité et conserver la seconde. Elle ne transforme pas silencieusement l’absence de droit connu en autorisation universelle.

## 5. Une autorité par fait, plusieurs vues

| Fait | Propriétaire proposé | Exemples de consommateurs |
| --- | --- | --- |
| Existence, matière et quantité disponible d’un lot | F03 ou magasin compatible fourni par l’hôte | F05, F06, F12 |
| Connectivité et géométrie statique | F02 | F04, F05, F09 |
| Pose/vitesse d’un corps mobile | F04 lorsqu’il est actif | Index F02, rendu F16 |
| Réservation et progression d’un travail | F06 ; verrou de quantité chez le magasin | F09, F12 |
| Observation reçue, croyance et souvenir | F08 ou fournisseur déclaré | F09, F10 |
| État d’une relation | F10 | F09, F11, affichage |
| Appartenance et droit institutionnel | F11 | F02 via contrôle d’accès, F12 |
| Compte monétaire et engagement économique | F12 | F06, F11 |
| File temporelle de la composition | F01 ou ordonnanceur hôte | Toutes les capacités temporalisées |

Le choix exact peut varier, mais il est fixé dans le manifeste du profil et les sauvegardes. Une projection n’est pas une seconde copie librement modifiable. Le stockage physique peut être commun ; cela ne supprime pas les frontières de responsabilité.

L’inventaire économique indique la propriété d’un lot ; il n’invente pas un deuxième lot. Le réseau demande un débit au magasin ; il ne soustrait pas directement de sa mémoire interne. Un personnage peut posséder une opinion sur un stock erronée : c’est un fait informationnel distinct, pas une contradiction de l’inventaire.

## 6. Effets composés : commande, préparation, engagement

Exemple : construire une porte consomme une planche, du temps et éventuellement un paiement. Un simple échange d’événements successifs pourrait payer deux fois, consommer sans construire, ou construire sans ressource.

Lorsque plusieurs propriétaires devront engager un effet commun, une tranche ultérieure introduira un **coordinateur dans un seul processus** : il prendra une vue cohérente, demandera aux propriétaires de préparer leurs changements, vérifiera les préconditions de révision et de disponibilité, puis publiera l’ensemble accepté à une frontière temporelle. Les événements métier seront visibles après cet engagement. Une validation échouée ne devra laisser aucun effet partiel. La préparation proposera des réservations sans modifier la disponibilité métier ; leur acquisition et le démarrage seront engagés ensemble. D’éventuels verrous internes temporaires seront distincts et libérés en cas d’échec.

**Ce coordinateur entre propriétaires métier n’appartient pas à C01.** C01a prépare puis confirme des lots de livraison dans une file d’échéances. C01b ajoute une référence facultative pour l’engagement d’un effet chez un seul propriétaire, avec état, révision et reçu publiés ensemble en mémoire. C01c compose ces deux services en conservant une livraison traitée avant acquittement, avec validation de l’instantané commun. Ce point de reprise du protocole distingue l’effet déjà accepté de la frontière temporelle déjà acquittée. La coordination de plusieurs propriétaires métier demeure un travail séparé.

Si un solveur découvre une frontière antérieure à la cible commune, le coordinateur retient la première frontière effectivement atteinte. Toute proposition allant au-delà est invalidée ou recalculée depuis la même vue engagée jusqu'à cette date. Aucun état préparé au-delà n'est publié. Une réutilisation partielle n'est admise que si le fournisseur garantit sa validité sur l'intervalle raccourci.

Pour un travail long, la réservation appartient à l’état durable. La matière consommée, les produits intermédiaires, le travail effectué et les pertes déjà réalisées ne sont pas annulés magiquement lors d’une interruption. La fiche du procédé indique ce qui est libéré, récupéré, perdu ou reporté. Un événement de fin déjà traité est dédupliqué à la reprise.

Le journal et les notifications sortantes sont engagés avec l’état lorsqu’une reprise durable est requise. Une éventuelle distribution sur plusieurs processus exigera son propre protocole ; ce plan ne prétend pas résoudre des transactions distribuées par un bus d’événements. Voir [l’intégration progressive](INTEGRATION_PROGRESSIVE.md).

## 7. Boucles et simultanéité

Une pompe utilise de l’énergie, son débit refroidit un générateur, qui modifie l’énergie disponible. Une popularité influence une élection, dont le résultat influence ensuite cette popularité. Ces boucles ne se résolvent pas automatiquement dans un ordre arbitraire d’abonnés.

Chaque couplage choisit une des sémantiques suivantes :

- **Observation d’un état validé puis effet à l’échéance suivante** : délai explicite, adapté à de nombreuses règles sociales.
- **Calcul groupé sur la même vue** : propositions concurrentes arbitrées avec une règle stable avant engagement.
- **Résolution numérique commune** : solveur, tolérance, nombre d’itérations, domaine de convergence et conduite en cas d’échec déclarés.

Les cycles de durée nulle sont détectés et bornés. Une non-convergence suspend l’avance de la composante concernée avec un diagnostic ; elle ne remplace pas ses résultats par zéro. Une composante indépendante peut continuer uniquement si le profil garantit qu’elle ne consomme aucun résultat futur de la composante bloquée.

## 8. Profils de fidélité et de reproductibilité

La cohérence recherchée relève du contrat : conservation d’un stock, causalité d’un effet, condition d’accès, continuité d’identité. Un modèle simple peut être cohérent. Un modèle détaillé sans frontières claires peut ne pas l’être.

Chaque brique précise ce qu’elle représente exactement et ce qu’elle approxime. Un score social est une variable du modèle, pas une loi psychologique. Une résistance de matériau définie pour le jeu n’est pas une certification mécanique.

Trois promesses sont séparées : **discret exact** pour certains états entiers et décisions ordonnées ; **numérique à tolérances** pour les trajectoires et solveurs ; **statistique** pour certaines représentations agrégées. Une composition ne revendique pas un niveau plus fort que celui de ses composants influents. Les tolérances ne doivent pas masquer une divergence de décision à un seuil ; les tests examinent aussi les événements observables.

## 9. Extensions sans inflation du noyau

Un nouveau besoin entre par une capacité optionnelle et une version. Les champs inconnus non sémantiques peuvent être préservés ; les exigences inconnues qui changent les conséquences imposent un refus explicite. Une sauvegarde ancienne n’obtient pas de passé inventé pour satisfaire une extension.

Les univers fournissent leurs catalogues de matériaux, métiers, valeurs, procédés, institutions, technologies et textes. Les composants fournissent la structure des règles, les calculs et les diagnostics. Une technologie est une connaissance/capacité conditionnelle ; un arbre technologique historique universel n’appartient pas au socle.

## Références de conception

La distinction entre modèles, interfaces de cosimulation, horloges et capacités a un précédent industriel dans [FMI 3.0.2, introduction et concepts communs](https://fmi-standard.org/docs/3.0.2/). Nous retenons ici le principe de contrats explicites ; FMI, son XML et ses binaires ne sont pas des dépendances retenues. Les choix précis de cette architecture sont des propositions propres au projet.
