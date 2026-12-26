# F13 — Génération, contraintes et construction procédurale

**Statut : conception proposée.** Cette famille fournit des opérateurs composables. Elle ne contient pas un jeu, un éditeur obligatoire ou une cosmologie universelle.

## Arbre des sous-familles

- **Paramétrage** : domaine de valeurs, distributions de simulation, graines et versions, contraintes du profil.
- **Patrons** : assemblage, plan spatial, schéma de groupe, relation initiale, recette ou organisation de processus.
- **Opérateurs** : sélectionner, combiner, subdiviser, connecter, transformer, allouer et placer.
- **Contraintes** : admissibilité locale, compatibilité de ports, accessibilité, stocks/coûts, contraintes globales et objectifs souples.
- **Recherche bornée** : ordre de choix, budget de candidats, retour arrière, diagnostic d’échec et solution partielle explicitement typée.
- **Réalisation** : candidat, plan réservé, construction progressive, état réellement instancié, validation atomique.
- **Provenance** : entrée, versions, graines, dépendances, raisons des choix et modifications humaines.
- **Génération différée** : sous-plan latent avec contraintes et identités réservées ; réalisation enregistrée avant usage causal.

La primitive la plus fine est un **opérateur produisant un candidat** avec préconditions, empreinte d’effets et justification des contraintes satisfaites. Une cellule n’est pas l’unité obligatoire d’une génération de relations.

## Données et caractéristiques

| Objet | Nécessaire | Optionnel |
| --- | --- | --- |
| Opérateur | ID/version, entrées typées, préconditions, sorties, erreurs | Objectif de qualité, coût estimé, explication |
| Patron | Paramètres, composants/références, points de connexion | Géométrie, culture, style, variantes |
| Recherche | Budget, ordre stable, contraintes dures | Score souple, stratégie d’exploration |
| Candidat | Données proposées, provenance, état de validation | Visualisation et rapport de coût |
| Réalisation | Commandes approuvées et révisions attendues | Étapes de chantier F06, réservations F03/F12 |

Les données d’époque sont injectées : bois/pierre, alliages, normes institutionnelles ou métiers. Les règles communes décrivent, par exemple, « passage relié à une sortie » ou « appartenance dans une limite de capacité », pas « toutes les maisons ont une cheminée » ou « toute société utilise une monnaie ».

## Autorité et interfaces

F13 possède la définition du générateur et les candidats en préparation. Il ne possède pas l’état physique ou social après leur réalisation. Les familles cibles valident et engagent leurs objets ; une génération ne contourne pas leurs invariants.

Interfaces conceptuelles : `propose(parameters, constraints, budget, random_stream)`, `validate_candidate(candidate, capabilities)`, `explain_failure(...)`, `instantiate(candidate, expected_revisions)`. Une fonction pure peut seulement proposer une liste de valeurs. Un générateur structurel remet un lot de commandes ; la composition vérifie les conflits d’IDs, ressources et dépendances avant engagement.

Le résultat est distingué entre `valid`, `incomplete`, `infeasible_proven` et `budget_exhausted`. Un budget épuisé ne prouve pas l’impossibilité. Un candidat visuellement plausible n’est pas un assemblage construit. Un plan de laboratoire ne consomme rien avant réservation/réalisation explicite.

## Interactions et conditions

| Partenaire | Connexion | Condition d’admission |
| --- | --- | --- |
| F02/F03 | Pièces, interfaces et assemblages | Emprise, connexions, unités et propriété des surfaces vérifiées |
| F04/F05 | Stabilité simplifiée et services | Modèles disponibles ; absence de solveur = propriété non vérifiée, pas résultat positif |
| F06 | Chantier et transformation | Ressources et travail réservés avant étapes effectives |
| F08 | Noms, savoirs et informations initiales | Ne pas créer une connaissance omnisciente non demandée |
| F10/F11 | Liens, groupes et institutions | Cardinalités, temporalité, droits et exclusions propres au profil |
| F12 | Budgets ou dotations | Appels au propriétaire des comptes, aucune duplication de stock |
| F14/F15 | Sous-plans et persistance | Plans latents distincts d’un passé réalisé ; versions et décisions conservées |

Un générateur de liens peut fonctionner sans carte. Un générateur de pièces peut fonctionner sans population. Le lien avec la simulation est souhaitable lorsque le profil veut des constructions réellement réalisables ; il reste explicite.

## Granularité fine, préfabriqués et phase de jeu

Un caisson de 6 m est un patron d’assemblage dont des parties peuvent rester abstraites tant qu’aucune interaction ne nécessite leur détail. Le joueur peut modifier des accès, conduites ou matériaux dès la préparation. Après arrivée, la vue fine montre les mêmes identifiants et engagements.

Une porte ne peut pas être déplacée par une nouvelle génération après qu’un chemin, une fuite ou un témoin a dépendu de sa position. Si un détail était réellement absent, sa matérialisation est une décision de construction du monde à une date donnée, soumise aux contraintes déjà établies. La graine seule n’autorise pas à remplacer l’état modifié par le joueur.

Le détail peut être défini en continu sous la cellule : un conduit de faible diamètre garde ses dimensions même si le placement est aidé par une grille de 0,5 m. Les règles de placement n’exigent pas de transformer chaque centimètre en voxel.

## Coût CPU et limites

Priorité aux patrons, règles locales, index de voisinage et propagation de contraintes simples. La recherche exhaustive de tous les mondes ou l’optimisation globale de chaque village n’est pas une condition d’usage. Les étapes exposent leur nombre de candidats et leur budget ; l’interface peut montrer une progression sans influencer l’ordre des choix.

Les grands solveurs et les modèles génératifs peuvent devenir des adaptateurs optionnels. Un LLM éventuel fournit une proposition à valider, jamais une écriture directe des stocks ou du passé. Aucun LLM, réseau ou GPU n’est requis pour les opérateurs de référence.

Les paramètres influents et versions de règles sont persistés. Une correction de générateur ne régénère pas automatiquement les zones existantes. Les noms cosmétiques ne deviennent pas des IDs.

## Plan

| Lot | Livrable | Prérequis | Critères |
| --- | --- | --- | --- |
| F13.1 | Opérateurs purs, paramètres et résultat candidat | F00, flux aléatoire versionné | Même entrée/version produit le résultat promis ; budget épuisé distinct d’infaisable |
| F13.2 | Patron d’assemblage et patron de groupe | F13.1, F02/F03 ou F10/F11 via ports | Deux familles très différentes utilisent le même mécanisme de validation, sans champs inutiles |
| F13.3 | Réalisation transactionnelle et chantier | F13.2, F06, contrat de stock | Échec sans objet fantôme ; réservation et consommation exactes ; modifications humaines conservées |
| F13.4 | Détail différé et variantes bornées | F13.3, F14/F15 | Zoom sans mutation ; identité stable ; détail nouveau compatible avec les faits antérieurs |

## Scènes d’admission

Assembler un laboratoire avec accès et conduites ; assembler un atelier avec foyer et espace de travail ; générer un groupe avec deux rôles et des relations initiales sans aucune carte. Le mécanisme partagé doit porter paramètres, contraintes et réalisation. Les plans concrets de ces scènes appartiennent aux jeux de tests, pas à des lois de toute architecture ou de toute société.
