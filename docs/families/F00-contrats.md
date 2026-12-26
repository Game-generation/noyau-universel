# F00 — Contrats, identités et quantités

**Statut : conception proposée.** Famille de fondation ; elle décrit les échanges sans imposer un moteur de stockage ou une organisation de toutes les entités. Voir [architecture](../ARCHITECTURE_ET_CONTRATS.md).

**Tranches disponibles :** C01a fournit les identités opaques, origines déclarées, rationnels bornés, unités linéaires et diagnostics ; voir [son API](../C01A_FONDATIONS.md). C01b fournit les enveloppes de commande, capacités et reçus avec un propriétaire de référence facultatif ; voir [son API](../C01B_COMMANDES.md). F00.1 et F00.2 restent partiels : pas de vecteurs, d’intervalles, de négociation générale des capacités ou de coordination multi-propriétaires. F00.3 (dont aléatoire) et F00.4 restent à réaliser.

**C01d–e consolident les tranches existantes :** valeurs canoniques et reçus indexés, avec partage immuable lors des écritures et comparaison à la référence. Le propriétaire reste indépendant du temps. Voir [C01d](../C01D_CORRECTIONS_ET_INSPECTION.md) et [C01e](../C01E_EXECUTION_ET_BUDGETS.md).

## Sous-familles et granularité

- **Identités et références** : identifiant persistant, espace de noms, génération locale, référence typée, période d’existence, alias de présentation.
- **Valeurs et unités** : scalaire, quantité, vecteur, intervalle, catégories déclarées ; dimensions, unités et conversions explicites.
- **Schémas et capacités** : version, domaine d’entrée, propriété requise, propriété optionnelle, service fourni/requis, politique d’absence.
- **Commandes et événements** : intention, précondition, proposition d’effets, résultat accepté, cause et clé de déduplication.
- **Politiques numériques** : entiers bornés, arrondis, nombres réels finis, tolérances, ordre stable, limites de taille.
- **Aléatoire de simulation** : interface d’un générateur existant, graines/flux identifiés, état exportable et version de l’algorithme ; aucune fonction de sécurité.
- **Diagnostics** : erreur typée, capacité indisponible, état invalide, limite de coût atteinte, avertissement d’approximation.

La primitive la plus fine est une **valeur dont le sens est défini**, ou une référence stable. Une quantité peut exister sans identité propre. Un identifiant ne force pas l’existence d’un objet physique. Une relation, un lieu abstrait et une cohorte sont adressables de la même façon sans partager les mêmes attributs.

## Caractéristiques nécessaires et optionnelles

| Élément | Nécessaire | Optionnel |
| --- | --- | --- |
| Identifiant | Domaine/espace de noms, égalité stable, représentation d’échange | Nom humain, étiquette graphique, index compact |
| Quantité | Type numérique, dimension, unité, domaine admissible | Incertitude, provenance, résolution de mesure |
| Commande | ID, cible/capacité, données, préconditions | Auteur, délai, priorité autorisée |
| Événement | ID, type, effet accepté, date/horloge, causalité | Audience, observation locale, résumé textuel |
| Capacité | Nom/version, entrées/sorties, limites, erreurs | Implantations alternatives, coût estimé |
| Aléatoire | Identité du flux, version, état contrôlé | Flux de décoration indépendant |

Le format d’échange des dates est défini par F01. Un score abstrait a une échelle nommée, pas une unité SI inventée. Les propriétés nécessaires sont celles de la capacité activée : un objet affiché comme icône peut ne pas avoir de masse ; un calcul de gravité exige la masse ou le paramètre physique prévu par son modèle.

## Autorité, invariants et interfaces

F00 ne possède pas les stocks, les relations ou l’horloge de tout le monde. Il spécifie les valeurs et la validation. Le fournisseur d’une entité garde son identité ; la composition détecte les collisions de domaines.

Interfaces conceptuelles : `validate_value(schema, value)`, `compare_ids(a,b)`, `convert_quantity(value, from_unit, to_unit)`, `check_capabilities(required, provided)`, `validate_command(...)`. Les conversions de repère et d’horloge appartiennent aux familles compétentes, pas à une conversion numérique implicite.

Invariants : jamais d’ID réattribué à une autre entité historique ; jamais d’addition de dimensions incompatibles ; aucune mutation après validation échouée ; version requise explicitement reconnue ; pas de `NaN` ou d’infini non prévu ; limites vérifiées avant allocation. Les erreurs sont des données de contrat, pas des chaînes à interpréter pour reconstituer leur sens.

L’aléatoire utilise des générateurs établis, à version fixée. Les appels métier et décoratifs sont séparés. Le contrat exact de séquence ne sera déclaré qu’avec des vecteurs de conformité interlangages. Un même nombre de départ n’est pas à lui seul une garantie de mêmes résultats si les algorithmes, distributions ou ordres d’appel diffèrent. On ne développe pas un nouveau générateur pour ce projet.

## Interactions et autonomie

| Partenaire | Usage | Condition |
| --- | --- | --- |
| F01 | Dates, durées et rangs | Horloge/version connue |
| F03/F05/F12 | Quantités, stocks et écritures | Unités et autorité compatibles |
| F08/F10/F11 | Références à des acteurs abstraits | Identité stable sans masse ni position requise |
| F13 | IDs et paramètres de génération | Construction distincte de l’état réalisé |
| F15/F16 | Formats d’échange et affichage | Ne pas confondre alias/texte et identité |
| F17 | Jeux de conformité | Profil numérique annoncé |

Le paquet minimal s’utilise en fonctions pures sans ordonnanceur, UI, base de données ou catalogue de jeu. Aucun registre global mutable n’est nécessaire pour additionner deux quantités compatibles.

## Coût et portabilité

Les métadonnées de schéma peuvent être partagées par type/tableau. Il n’est pas nécessaire de transporter une longue chaîne d’unité sur chaque valeur de boucle. Les frontières valident ; les boucles internes peuvent travailler avec une représentation compacte garantie par leur type.

Les limites entières, chaînes et tableaux sont documentées pour éviter que la précision arbitraire de Python cache un débordement dans un port Nim/C. Les formats d’échange transportent les grands entiers sans passage obligé par un nombre flottant de navigateur. Les assertions de diagnostic peuvent être plus coûteuses que le mode normal, mais les validations indispensables de frontière restent actives.

## Plan de développement

| Lot | Livrable | Dépendances | Critères de passage |
| --- | --- | --- | --- |
| F00.1 | Vocabulaire, identités, unités et erreurs minimales | Aucune autre famille | Une relation et un objet utilisent les mêmes contrats sans champs inutiles ; conversions incompatibles rejetées |
| F00.2 | Commandes, résultats, révisions et capacités | F00.1 | Précondition périmée sans effet ; ID dupliqué traité une fois ; capacité inconnue diagnostiquée |
| F00.3 | Contrats numériques, flux aléatoires et formats portables | F00.1, entrée de F15 | Bornes/arrondis explicités ; reprise des flux ; décoration sans effet sur tirages métier |
| F00.4 | Second consommateur dans un autre langage | F00.1–3, F17 | Vecteurs d’échange exacts pour le discret ; erreurs identiques ; aucun pointeur ou objet Python dans le contrat |

## Exemples et limites

Une planche médiévale et une pièce de station ont des quantités et des références ; leurs propriétés de matériau ne sont pas incluses dans F00. Une coalition et une relation de confiance possèdent des identités sans volume. Un compteur de tours utilise les mêmes règles de version sans supposer de seconde physique.

Ce socle ne décide pas de la validité sociale d’une norme, de la stabilité d’un solveur ou du rythme d’un jeu. Il donne les moyens de les décrire sans ambiguïté. Une brique supplémentaire n’y entre que si plusieurs familles en ont besoin ; la seule possibilité d’un usage futur ne suffit pas.
