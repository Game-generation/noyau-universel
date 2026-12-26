# Fiche de brique — à compléter avant implémentation

**Identifiant / famille :**

**Statut, version et date :**

## Responsabilité et usages

Décrire le besoin, un premier client et un autre contexte utile. Délimiter les hypothèses du modèle et les responsabilités laissées à l’hôte.

## Primitive et données

| Champ | Sens / unité / domaine | Obligatoire ou optionnel | Propriétaire |
| --- | --- | --- | --- |

Préciser identité, schéma, révision, dates/horloges, références et gestion de l’inconnu.

## Contrat

Entrées, sorties, préconditions, erreurs, effets autorisés et idempotence. Distinguer lecture, proposition et engagement. L’interface est-elle pure, avec état, ou temporalisée ?

## Temps

Date de validité, prochaine échéance/horizon, interruptions, ordre simultané, conversions et politique d’ambiguïté. Profil 1/120 s seulement s’il convient aux échanges nécessaires.

## Couplages

| Port | Capacité requise | Condition | Absence / erreur | Données et autorité |
| --- | --- | --- | --- | --- |

Lister les imports séparément. Prévoir un fournisseur minimal indépendant pour vérifier les ports.

## Invariants et reprise

Bilans, quantités, identités, droits, causalité et limites. Décrire l’export des états invisibles : réservations, intentions, file, rangs et aléatoire. Décrire les pertes lors d’une migration.

## Coût et conformité

Profil E/N/S, domaine testé, tolérances ou critères, budgets et limites de taille. Aucun chiffre n’est présenté comme mesuré avant exécution sur un environnement identifié.

## Lots

| Étape | Livrable | Dépendance minimale | Critère de passage |
| --- | --- | --- | --- |

## Sources et preuves

Sources primaires pour les faits techniques, versions des réemplois, commandes exécutées, résultats, limites et points non testés.
