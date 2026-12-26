# F11 — Société, institutions et démographie

**Statut : proposition de conception et plan de développement.** Les règles sociales sont des modèles configurables. Cette bibliothèque ne présente ni des indicateurs de jeu comme des lois humaines universelles, ni une configuration politique comme l'aboutissement obligatoire d'une simulation.

## 1. Responsabilité et sous-familles

F11 représente les collectifs, les positions qu'ils reconnaissent, les règles qu'ils appliquent et leur évolution. Elle permet de simuler une famille, une équipe, une association, une administration, une communauté ou une population agrégée sans imposer l'ensemble de ces échelles à chaque application.

- **Collectifs et appartenances** : groupe, membre, affiliation multiple, entrée, sortie et dissolution.
- **Positions et mandats** : rôle, titulaire, compétence attribuée, délégation, durée et révocation.
- **Normes et règles** : condition, prescription, interdiction, permission, exception et champ d'application.
- **Institutions et procédures** : décision collective, attribution, succession, vote éventuel, arbitrage et exécution.
- **Culture et pratiques** : conventions partagées, répertoires, transmission, adoption et variation.
- **Population et démographie sociale** : unités de compte, ménages ou groupes, cohortes, transitions et migrations.
- **Événements et histoire institutionnelle** : création, réforme, changement de règle, crise, résolution et provenance.

F11 ne remplace ni les affects de F10, ni les croyances de F08, ni les transactions de F12. Elle peut déclarer une obligation, mais sa réalisation matérielle et son paiement ont leurs propres propriétaires. Une pratique connue, une norme revendiquée, une règle appliquée et un comportement effectivement observé sont des états distincts.

## 2. Granularité minimale

La primitive institutionnelle est **une attribution ou une règle située, portant sur des participants identifiables et un contexte**. La primitive démographique est une unité de compte avec une appartenance ou une catégorie définie. Une institution peut fonctionner avec cinq acteurs nommés ; une population peut fonctionner comme une distribution sans matérialiser tous ses individus.

| Élément | Nécessaire | Extension optionnelle |
| --- | --- | --- |
| Collectif | Identifiant, type, état, règles d'appartenance | Territoire, ressources, symbole, récit |
| Appartenance | Participant, collectif, type, début et fin éventuelle | Rang, reconnaissance contestée, droits associés |
| Mandat | Titulaire, portée, autorité d'origine, durée ou révocation | Délégation, responsabilité, rémunération |
| Règle | Identifiant/version, conditions, effet, champ, autorité | Exception, procédure de recours, sanction |
| Population | Unité de compte, effectif ou membres, catégories | Distribution spatiale, ménages, traits et cohortes |
| Pratique | Description structurée, détenteurs ou distribution, règle de transmission | Prestige, ancienneté, variantes et observabilité |

Les champs nécessaires dépendent de la sous-famille utilisée. Un groupe sans règles formelles n'a pas à inventer une autorité juridique. Un registre de mandats peut fonctionner sans modèle de population. Une communauté peut connaître plusieurs appartenances simultanées ; les catégories exclusives doivent être annoncées comme telles.

## 3. Autorité et cohérence

F11 possède les appartenances institutionnelles, mandats et règles activés par le profil. Le registre de population faisant autorité est désigné une fois : F07 peut fournir les événements biologiques, tandis que F11 gère les classifications sociales, ou un hôte peut fournir les effectifs. Deux modules ne doivent pas chacun « créer » la même naissance ou compter séparément une migration unique.

Une règle porte un intervalle de validité. Sa modification n'altère pas automatiquement les effets légalement ou conventionnellement acquis sous une version précédente ; le profil doit préciser rétroactivité, transition et conservation. Les droits effectifs sont évalués à partir de la version pertinente, pas déduits d'un nom de rôle figé dans le code.

Les délégations doivent avoir une portée bornée et un mécanisme de terminaison. Le profil déclare si elles peuvent être transitives, contestées ou cumulées. Les décisions collectives suivent une procédure choisie ; le vote n'est pas obligatoire. Une proposition de décision, une décision adoptée et son exécution sont trois étapes distinctes.

La bibliothèque conserve l'histoire des changements significatifs sous forme d'événements. La production d'un récit littéraire ou d'un scénario appartient au client ; elle ne doit pas créer des changements institutionnels en dehors des commandes validées.

## 4. Contrat conceptuel et temporalité

Les opérations proposées sont `créer_collectif`, `attribuer_appartenance`, `conférer_mandat`, `évaluer_permission`, `soumettre_décision`, `appliquer_procédure`, `réviser_règle` et `enregistrer_transition_population`. Les sorties sont des autorisations, obligations, refus motivés, événements de changement ou nouvelles demandes d'exécution vers un autre domaine.

F00 fournit les identités et contrats. Les règles datées, élections, durées de mandat ou évolutions démographiques utilisent F01. Un hôte peut appeler les composants à ses propres rendez-vous. Aucune cadence mensuelle n'est imposée à toutes les sociétés : certaines transitions sont événementielles, d'autres périodiques et explicitement configurées.

La démographie agrégée doit déclarer comment elle traite les nombres non entiers issus d'une estimation : représentation d'une espérance, tirage documenté ou reste conservé pour une transition ultérieure. Arrondir indépendamment chaque catégorie peut créer ou perdre des personnes. Les identifiants individuels suivis ne sont pas redistribués arbitrairement lors d'une agrégation.

## 5. Couplages conditionnels et autonomie

Un mode autonome peut simuler des groupes, règles et décisions à partir d'une liste d'acteurs et d'événements. Il ne nécessite ni carte, ni corps, ni monde physique, ni moteur de langage. Le profil de composition décide des ports réellement requis.

| Famille | Couplage possible | Conditions et frontières |
| --- | --- | --- |
| F02 | Territoire, résidence ou compétence géographique | Topologie seulement si la règle en dépend ; une institution abstraite peut n'avoir aucun lieu |
| F06 | Procédures exécutées, service public, formation | L'exécution reçoit ressources et durée ; décision adoptée distincte du résultat matériel |
| F07 | Naissances, décès, capacités ou catégories biologiques | Définir l'autorité des effectifs et éviter le double traitement d'un événement |
| F08 | Règles connues, archives, pratiques transmises | Règle en vigueur distincte de la connaissance de cette règle ; information manquante possible |
| F09 | Décisions individuelles ou collectives | Les agents proposent ; la procédure institutionnelle valide selon son profil |
| F10 | Reconnaissance, confiance, appartenance perçue | Liens affectifs distincts des mandats et appartenances formels |
| F12 | Propriété, taxe, salaire, contrat et distribution | Règle fixe une obligation ; registre économique réalise et comptabilise le transfert |
| F14 | Individus, cohortes et institutions agrégées | Comptages, appartenances suivies et transitions compatibles ; précision déclarée |

Un module dépourvu de F12 peut produire un ordre de prélèvement abstrait. Il ne doit pas annoncer « taxe payée » sans avoir reçu une exécution réelle ou un résultat fourni par l'hôte. Cette règle vaut pour tout effet délégué.

## 6. Culture, technologies et diversité des modèles

Les pratiques peuvent être représentées comme des variantes transmises, adoptées ou abandonnées. Le profil choisit les voies de transmission et les conditions : apprentissage, imitation, accès matériel, contrainte, reconnaissance ou autre mécanisme explicite. Aucun paquet « culture » ne doit automatiquement imposer une personnalité à tous les membres d'un groupe.

Une technologie met en relation plusieurs registres : connaissance du procédé dans F08, description exécutable du procédé dans F06, moyens matériels dans F03/F05 et éventuel droit d'usage dans F11. La société peut organiser la recherche ou sa diffusion ; elle n'est pas propriétaire de toutes ces dimensions. Un arbre technologique scénarisé peut être un contenu client, sans devenir une succession universelle dans le moteur.

Les exemples médiévaux et spatiaux sont des configurations de jeu, pas des reconstructions historiques ou prédictions scientifiques. Leurs paramètres, exclusions et causalités assumées doivent être lisibles.

## 7. CPU, plans et critères de passage

Les règles sont indexées par portée, type d'action et participants. Les abonnements aux événements évitent une réévaluation de toutes les institutions à chaque tic. La taille des procédures, chaînes de délégation et historiques est bornée. Un calcul agrégé doit conserver des catégories utiles au mécanisme ; une moyenne globale n'est pas une substitution automatique aux institutions locales.

| Lot | Livrable | Dépendances d'entrée | Critères de passage |
| --- | --- | --- | --- |
| **F11.1** | Groupes, appartenances, rôles et mandats | F00 et temps F01 si durées | Appartenances multiples ; révocation ; acteur sans corps ni carte ; identités stables |
| **F11.2** | Règles, permissions, obligations et versions | F11.1 | Exceptions et conflits traités par politique déclarée ; décision datée reproductible ; absence de règle distinguée d'un refus |
| **F11.3** | Procédures collectives et transitions | F11.2 | Décision interrompue ; titulaire indisponible ; vote facultatif ; exécution externe confirmée |
| **F11.4** | Cohortes et transitions démographiques | F11.1 ; port F07/F14 selon profil | Effectifs conservés ; migrations uniques ; coexistence d'individus suivis et d'agrégats sans double compte |
| **F11.5** | Pratiques, transmission et histoire institutionnelle | F11.2–4 ; F08 facultatif | Variantes préservées ; changement attribuable ; retrait des modules physiques sans rupture du modèle social |

Les tests doivent inclure une succession, une règle révisée pendant une procédure, un mandat périmé, un conflit d'autorité, une migration aller-retour et une institution sans individus détaillés. Le coût sera mesuré selon règles actives, participants concernés et événements, sans promesse préalable de taille de société sur Chromebook.

## 8. Usages comparés

Un habitat spatial délègue des responsabilités de maintenance et gère des affectations. Un village organise les appartenances, pratiques et droits d'usage d'un atelier. Une simulation abstraite représente des organisations, leurs procédures et leurs effectifs sans géométrie.

Ces applications peuvent partager les mécanismes de mandat et de transition tout en adoptant des normes incompatibles. La bibliothèque doit faciliter cette variation, et pouvoir accueillir ultérieurement un nouveau simulateur de société derrière les mêmes contrats.
