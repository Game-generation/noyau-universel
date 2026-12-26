# Causalité, provenance et limites du modèle

**Statut : contrat de conception — 26 décembre 2026.** Ce document précise les décisions D09 à D11 du [registre](DECISIONS.md). Il décrit une exigence de cohérence et une progression ; il ne certifie pas l'existence d'un moteur ou d'un système complet de traçage.

## 1. Une influence a une représentation et une origine

Toute grandeur qui modifie un résultat accepté doit appartenir à un état, à une règle ou à une entrée déclarée. L'interface peut masquer cette information au joueur ; le modèle doit néanmoins savoir d'où elle vient et qui peut la modifier. Une valeur par défaut significative appartient elle aussi au contrat : elle ne remplace pas silencieusement une donnée manquante.

Cette exigence porte sur le niveau décrit par la brique. Une évolution peut être calculée à partir d'une température moyenne sans représenter chaque particule. Un seuil peut dépendre d'un indice contextuel sans détailler toutes ses composantes. La fiche indique alors ce que la valeur représente, comment elle évolue et quelles conclusions elle ne permet pas de tirer.

La granularité minimale est **sémantique** : le plus petit fait ou processus qu'il faut distinguer pour tenir les engagements du composant. Elle n'est ni une taille géométrique universelle, ni un pas de temps imposé à toutes les familles. Une quantité, un lien, une échéance et un opérateur peuvent avoir des granularités différentes.

## 2. Modèle fermé, modèle ouvert et frontières explicites

Une brique annonce le périmètre sur lequel elle raisonne. Un modèle fermé représente tous les échanges pertinents à l'intérieur de ce périmètre. Un modèle ouvert accepte des échanges avec une frontière identifiée. Il n'est pas nécessaire d'implanter le système qui se trouve au-delà de cette frontière.

| Origine | Déclaration minimale | Exemple abstrait |
| --- | --- | --- |
| État initial | Auteur ou scénario de référence, valeurs, unités, date initiale | Quantité initiale affectée à un stock |
| Interaction interne | Participants, règle, entrées pertinentes et date d'effet | Transfert accepté entre deux stocks |
| Source extérieure | Identité, domaine fourni, politique d'évolution et autorité | Entrée de quantité issue d'une frontière |
| Règle configurée | Version, paramètres et domaine d'application | Variation d'une valeur selon un taux déclaré |
| Décision extérieure | Commande, cible, arguments et préconditions | Modification demandée par l'application hôte |

Une source peut être constante, échantillonnée ou calculée par un autre module. Le choix reste visible dans la composition. « Source non simulée » est une limite honnête ; « quantité apparue sans origine » est une rupture du contrat. Lorsqu'une source devient ensuite détaillée, son adaptateur remplace la frontière en conservant le sens des échanges.

## 3. Causalité, trace et explication sont distinctes

**La causalité du modèle** décrit les entrées et les règles capables de produire un changement. Elle existe même lorsque le calcul ne conserve pas tous ses états intermédiaires. Une transition précise ses préconditions, ses lectures pertinentes, ses écritures et sa date effective.

**La trace** est l'enregistrement choisi de ce qui a été exécuté. Elle peut contenir des identifiants de commandes, révisions, causes, résultats et versions de règles. Sa rétention, sa taille et son niveau de détail sont configurables. Une simulation n'est pas obligée de conserver chaque calcul numérique ; en revanche, elle doit conserver les informations nécessaires aux garanties qu'elle revendique, notamment déduplication et reprise.

**L'explication** est une vue destinée à une personne ou à un outil. Elle peut résumer plusieurs causes, cacher des états ou exprimer une incertitude. Elle ne modifie pas les faits et ne reconstitue pas comme certain un historique qui n'a pas été enregistré. Une explication plausible ne remplace pas la règle ayant réellement produit l'effet.

Le premier socle évite donc une obligation de journal exhaustif. Les contrats définissent les origines requises ; chaque capacité documente ensuite les éléments conservés et les questions auxquelles elle sait répondre.

## 4. Propriétés partagées et capacités spécialisables

Une propriété commune conserve sa signification entre producteurs et consommateurs. Son schéma précise la dimension, l'unité, le domaine valide et, lorsque cela s'applique, le référentiel et l'intervalle de validité. Un nombre seul ne permet pas de distinguer une quantité accumulée d'un taux, ni un instant d'une durée.

Une capacité expose une opération avec ses conditions. Le consommateur n'a pas besoin de connaître toute l'implémentation du fournisseur ; il doit connaître les critères qui influencent la validité de l'échange. Deux ports portant la même unité peuvent rester incompatibles si leurs domaines admis, conventions ou calendriers divergent. La composition valide ces critères avant l'engagement.

Le socle ne réunit pas toutes les propriétés possibles dans un objet universel. Une fonction pure accepte ses valeurs utiles. Une entité détient son état propre. Un service publie les capacités disponibles. Les schémas spécialisés sont ajoutés lorsque la responsabilité correspondante existe, sans imposer leurs champs aux autres familles.

## 5. Une autorité par fait, un engagement par effet

Chaque fait a un propriétaire : une vue, un cache ou une mesure n'est pas une seconde autorité d'écriture. Une croyance sur une valeur constitue en revanche un autre fait, qui peut différer de l'état observé et possède sa propre origine.

Un effet composé s'appuie sur une vue cohérente. Ses propositions sont validées puis engagées par les autorités concernées. L'échec d'une précondition ne laisse pas un transfert incomplet. La répétition d'une intention déjà traitée n'applique pas une seconde fois son effet. Ces garanties et leurs limites de portée sont explicites ; elles ne supposent pas un protocole distribué.

Le temps fait partie de la causalité. Une lecture n'avance pas une horloge. Une cause et son effet emploient des instants comparables selon une conversion déclarée. Les événements simultanés suivent la règle stable du profil ; l'ordre de parcours accidentel des modules ne choisit pas leur signification. Voir [Temps et causalité](TEMPS_ET_CAUSALITE.md).

## 6. Conservation conditionnelle et bilans

Chaque modèle déclare les grandeurs qu'il conserve et les échanges qui peuvent modifier leur bilan. Pour un transfert fermé sans perte, le retrait chez la source correspond à l'ajout chez la destination. Si le contrat représente une perte ou une conversion, celle-ci apparaît dans le bilan avec sa destination ou sa règle.

Cette exigence n'est pas universellement additive. Copier une information ne la retire pas de sa source ; un score relationnel n'est pas un stock matériel. La brique expose l'invariant approprié à sa responsabilité : conservation, bornes, unicité, ordre, compatibilité ou autre règle testable. Un registre commun de quantité ne doit pas imposer une loi physique aux familles qui n'en ont pas besoin.

Une précision numérique et une approximation sont également déclarées. Une tolérance autorisée peut borner l'écart d'un bilan ; elle ne justifie pas une nouvelle ressource ou un changement de règle caché. Les profils exacts et numériques restent distincts.

## 7. États masqués, agrégats et détail ultérieur

La visibilité relève de la présentation ou de l'accès à l'information. Un état non affiché peut participer au calcul. À l'inverse, ouvrir une vue ne doit pas créer un état influent, avancer le temps ou consommer l'aléatoire de simulation.

Un agrégat peut remplacer plusieurs éléments si son contrat garantit les propriétés utiles. Il précise ce qui est conservé, perdu ou seulement estimé. Le passage à davantage de détail utilise les informations disponibles et une politique de reconstruction explicite ; il ne prétend pas retrouver des événements individuels jamais calculés. Les identités protégées et les engagements en cours doivent survivre au changement de résolution.

La généralité consiste à rendre ces choix composables. Elle ne demande pas que chaque première brique fournisse dès sa naissance toutes les résolutions, tous les solveurs ou une représentation de chaque influence imaginable.

## 8. Développement progressif et critères de passage

La progression suit les dépendances utiles de la bibliothèque :

1. **Fixer les contrats nécessaires au premier incrément.** Identités, valeurs, temps et erreurs sont définis assez précisément pour des cas abstraits. La provenance requise est annoncée sans introduire un objet universel ni un moteur d'explication.
2. **Implanter une responsabilité isolée.** Des tests établissent ses invariants, sa lecture sans effet et son comportement face aux entrées invalides. Les garanties restent limitées à ce qui est effectivement implanté.
3. **Composer des capacités disponibles.** Les tests vérifient autorité, dates, compatibilité et absence d'effet partiel. Une capacité manquante produit une indisponibilité explicite ou une politique choisie par le profil.
4. **Ajouter les besoins de reprise et d'observation pertinents.** L'état exporté contient ce qui permet de poursuivre correctement ; le diagnostic conserve ce que la capacité promet d'expliquer.
5. **Éprouver les contrats dans des applications.** Les clients introduisent leurs catalogues et règles lorsque les primitives suffisent. Leurs besoins peuvent révéler une extension justifiée, sans rendre leurs objets obligatoires dans le noyau.

Le vaisseau et le village de gestion appartiennent à cette dernière étape progressive. Ils restent des clients distincts, sans composants applicatifs exigés par le premier socle. Le [plan d'avancement](PLAN_AVANCEMENT.md) détaille les incréments ; ce document précise les règles auxquelles leurs réalisations seront confrontées.
