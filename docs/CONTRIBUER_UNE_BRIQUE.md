# Marche à suivre pour développer une brique

**Statut : méthode de travail proposée pour les premières implémentations.** Utiliser la [fiche type](templates/FICHE_BRIQUE.md) et le [plan](PLAN_AVANCEMENT.md). Cette procédure vise une capacité concrète ; elle ne demande pas de concevoir tout un moteur avant de commencer.

## 1. Partir d’un besoin observable

Écrire ce qu’un client veut demander et ce qu’il doit recevoir : réserver trois unités, trouver un passage, appliquer un acte connu à une relation, avancer jusqu’à une échéance. Donner un cas simple et un refus significatif. Nommer un second contexte qui emploie la même responsabilité.

Chercher la famille et les capacités déjà décrites. Réutiliser un contrat existant s’il convient. Créer une nouvelle famille seulement lorsqu’une frontière distincte est démontrée ; une variante de matériau, d’époque ou de politique ne suffit pas.

## 2. Définir la primitive et les propriétaires

Préciser ce qui est une valeur, une entité, un opérateur ou un service. Lister les champs nécessaires et optionnels, unités, plages, repères, dates, versions et identités. Nommer le propriétaire de chaque fait et les lectures autorisées. Écarter les propriétés qui ne servent qu’à un client particulier.

Décider ce qui est calculé à la demande sans effet et ce qui exige une transition métier. Une lecture ne fait pas vieillir un lien ni consommer une réserve. Une projection peut être datée ; le consommateur doit en connaître la validité.

## 3. Écrire le contrat avant les optimisations

Définir entrées, sorties, préconditions, erreurs, capacités, effets et sémantique du temps. Une commande doit pouvoir échouer sans état partiel. Une tâche longue précise ses réservations, quantités consommées, annulations et reprises. Un solveur publie la date réellement atteinte et ses limites.

Déclarer E, N ou S comme profil de conformité, avec domaine et critères. Les ports optionnels ont une politique d’absence. Les dépendances d’import sont distinguées des fournisseurs requis à l’exécution. Une géométrie fournie directement peut remplacer un moteur spatial ; un registre d’actes peut remplacer une perception détaillée.

## 4. Construire une référence utile

Commencer par une implémentation lisible, locale, CPU, avec un exemple sans interface. Elle peut être petite. Ne pas ajouter un serveur, un modèle IA, une fenêtre ou un framework de plugins avant qu’un besoin ne les justifie.

L’implantation peut être optimisée en interne ; son contrat reste indépendant du langage et du stockage. Les données de définition sont séparées de l’état courant. Les fonctions pures restent des fonctions ; elles n’ont pas à porter un mécanisme de transaction qui ne leur sert pas.

## 5. Vérifier les risques du contrat

Choisir des essais qui peuvent révéler un défaut : manque de ressources, valeur hors domaine, répétition, interruption, frontière temporelle, sauvegarde, autre fréquence de lecture ou fournisseur facultatif absent. Une capacité avec état doit démontrer une reprise complète avant d’être annoncée compatible avec la sauvegarde.

Exercer au moins un fournisseur minimal de test pour les ports facultatifs. Vérifier que le composant ne dépend pas en réalité d’un objet global du jeu. Documenter les sources et tests réemployés ; ne pas recopier des assertions scientifiques non établies.

## 6. Mesurer avant de porter

Mesurer un cas représentatif, déterminer le coût dominant et la mémoire. Améliorer d’abord la quantité de travail et les structures. Un port Nim ou autre se fait sur une frontière stabilisée, avec les mêmes vecteurs de conformité. Le comparer au modèle Python ; noter les options et les écarts.

Le résultat est propre à l’environnement mesuré. Les résultats d’un serveur ne certifient pas un Chromebook. Une dépendance optionnelle est justifiée par besoin, plateformes et bénéfice ; elle n’entre pas dans l’installation de toutes les autres familles.

## 7. Publier et intégrer

La livraison comprend contrat, exemple, documentation, tests appropriés, limites, versions, dépendances effectivement utilisées et résultats réellement obtenus. Le statut du lot Fxx.n est mis à jour avec son commit. Les points ouverts deviennent des décisions explicites, sans affirmer qu’un plan est déjà une fonctionnalité.

Pour un client existant, suivre M1–M6 du [guide d’intégration](INTEGRATION_PROGRESSIVE.md). Une nouvelle implémentation ne prend l’autorité qu’après migration et comparaison. Ne pas supprimer l’ancien format sans un chemin documenté pour les sauvegardes concernées.

## Structure future du dépôt

Les chemins suivants sont une organisation envisagée, à créer seulement au moment des livraisons : `src/` pour les implémentations, `contracts/` pour les schémas stabilisés, `examples/` pour les petits consommateurs, `tests/` pour les cas, `benchmarks/` pour les protocoles, `adapters/` pour les frontières avec les applications. Les documents et le catalogue existent déjà dans `docs/` et `catalogue/`.

Le nombre de dossiers ne doit pas dicter le nombre de paquets publiés. Le premier paquet peut fournir plusieurs modules à imports indépendants ; une séparation de distribution sera justifiée par les usages et dépendances constatés.
