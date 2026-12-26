# F10 — Relations et interactions

**Statut : lien statique C03a et effet facultatif de réception C03b implémentés, API expérimentale ; extensions proposées.** Cette famille ne propose pas une théorie universelle des relations humaines. Elle fournit des représentations et mécanismes configurables, testables séparément des autres domaines.


La [livraison C03a](../C03A_LIENS_CONTEXTUALISES.md) fournit `noyau.relations` : liens dirigés/contextualisés, échelles exactes et index immuable. Elle distingue lien absent, dimension non déclarée, valeur inconnue et zéro connu ; elle admet plusieurs liens identifiés entre les mêmes participants. Les 27 tests et vecteurs portables vérifient son autonomie sans espace, horloge ou agent. L’extension [C03b](../C03B_AVIS_DIFFERES.md), dans `noyau.information_relations`, ajoute une règle explicite de delta à une dimension connue d’un lien désigné. Son contexte filtre l’assertion ; ses participants et le lien cible ne sont pas déduits de l’émetteur. Une dimension absente ou inconnue, une échelle incompatible ou une valeur hors bornes refuse l’effet, tout en conservant la réception. L’existence datée, les interactions générales, la décroissance et les engagements décrits ci-dessous restent futurs.

## 1. Responsabilité et arbre des sous-familles

F10 représente les liens entre participants, les interactions qui les modifient et les attentes qu'ils rendent pertinentes. Elle doit convenir à une relation entre personnages, à des liens entre organisations ou à un réseau abstrait dépourvu de carte.

- **Liens** : participant source, cible, type de lien, direction, contexte et intervalle d'existence.
- **Dimensions relationnelles** : confiance accordée, affinité, hostilité, reconnaissance, dépendance ou autres dimensions définies par le profil.
- **Interactions** : proposition, participation, réponse, refus, réalisation et conséquences déclarées.
- **Réciprocité et engagements interpersonnels** : attente, promesse informelle, service rendu et obligation ressentie.
- **Évolution** : accumulation, décroissance, seuils, saturation, habituation et rupture.
- **Structure du réseau** : voisinage, groupes observés, intermédiaires et diffusion sur liens choisis.

Tous les graphes ne sont pas relationnels : une canalisation appartient à F05, une route à F02 et une chaîne de fabrication à F06. F10 peut réutiliser des algorithmes de graphe, mais ses liens portent une sémantique sociale. Un droit d'accès formel appartient à F11 ; un attachement affectif ne le remplace pas.

## 2. Granularité et caractéristiques

La primitive est **un lien typé et contextualisé d'une source vers une cible**. Une interaction élémentaire est un événement distinct qui peut créer ou transformer ce lien. La réciprocité n'est jamais implicite : A peut faire confiance à B sans que B fasse confiance à A.

| Élément | Nécessaire | Optionnel |
| --- | --- | --- |
| Lien | Identifiant, source, cible, type et contexte | Dimensions, justificatifs, visibilité ; état temporel si le profil date l’existence du lien |
| Dimension | Identifiant sémantique, domaine de valeurs, règle d'interprétation | Décroissance, seuils, saturation, incertitude |
| Interaction | Identifiant, participants, type, instant, phase et résultat | Ressource échangée, témoins, canal, durée |
| Mise à jour | Règle et version, événements utilisés, état précédent attendu | Décomposition lisible des facteurs, réversibilité |
| Engagement informel | Participants, contenu, condition de satisfaction | Date limite, mémoire du service, importance subjective |

Un profil peut utiliser des catégories sans score, plusieurs valeurs distinctes ou un état discret. Une « amitié » unique ne constitue pas un champ obligatoire. Un lien familial ou un partenariat peut exister avec des dimensions affectives inconnues ; le modèle ne doit pas inventer leur valeur pour accepter le lien. Une dimension inconnue reste distincte d’une dimension connue égale à zéro, et ces deux états restent distincts de l’absence de lien.

Les entités participantes peuvent être des identifiants externes. Le moteur relationnel ne demande pas que chaque participant soit une instance d'agent F09, un corps F07 ou un habitant détaillé de F11.

## 3. Autorité, interprétation et invariants

F10 possède les liens et dimensions relationnelles qu'il gère. F08 possède ce qu'un participant croit à leur sujet. F11 possède les appartenances formelles et droits. F12 possède les dettes comptables. Une promesse, un sentiment d'obligation, un contrat opposable et une créance sont donc quatre objets susceptibles d'être reliés, pas quatre copies du même champ.

Chaque interaction est appliquée une seule fois à une règle donnée, même si sa livraison est répétée. Les bornes des dimensions sont respectées. Une relation supprimée ou terminée conserve une identité historique si elle reste référencée. Les mises à jour concurrentes suivent un ordre déclaré ou une règle de fusion explicitement démontrée.

L'existence d'un lien n'implique pas que tous les autres participants le connaissent. Les témoins reçoivent des observables via F08. Une règle de réputation peut utiliser ce qui a été diffusé, mais ne doit pas consulter secrètement toutes les interactions privées du monde.

Les conséquences relationnelles doivent être attribuées à des faits précis : interaction réalisée, perception reçue, engagement rompu, événement institutionnel. Un accès répété à une fiche de personnage ne modifie aucun lien.

## 4. Contrat conceptuel et temporalité

Les opérations proposées sont `déclarer_type_relation`, `créer_lien`, `soumettre_interaction`, `appliquer_résultat`, `évaluer_évolution(jusqu'à)`, `interroger_voisinage` et `terminer_lien`. Les sorties sont des liens actualisés, événements de seuil ou possibilités d'interaction, jamais une décision automatique à la place de F09.

Une interaction peut être instantanée ou suivre plusieurs étapes. Un échange exigeant présence, ressource ou autorisation doit attendre les reçus correspondants. F10 peut aussi traiter des interactions abstraites dont toutes les préconditions sont fournies par l'hôte. Le choix du profil est enregistré.

Le temps F01 est nécessaire pour les durées, échéances et décroissances ; un registre statique peut être utilisé sans boucle de simulation. Une décroissance analytique n'exige pas de parcourir chaque lien à chaque tic : une valeur peut être évaluée à partir de son état daté, sous réserve de planifier les franchissements de seuil qui ont des effets. Les liens ne décroissent pas par défaut ; c'est une propriété de leur profil.

## 5. Couplages et conditions

Le fonctionnement autonome est un réseau de participants, de liens et d'événements importés. Il peut servir à une simulation relationnelle en ligne de commande. Les ports absents n'autorisent aucune approximation silencieuse.

| Famille | Interaction possible | Condition explicite |
| --- | --- | --- |
| F02 / F05 | Rencontre, canal et possibilité de contact | Présence requise uniquement pour les types d'interaction qui la déclarent |
| F06 | Activité commune, service, aide ou formation | Résultat effectif du processus ; abandon et échec distingués de l'achèvement |
| F08 | Perception d'une interaction, récit, réputation et connaissance d'un lien | Diffusion et accès déclarés ; croyance distincte du lien de référence |
| F09 | Préférence d'interaction, coopération, refus | L'agent reçoit une vue et propose une action ; F10 ne possède pas ses objectifs |
| F11 | Appartenance, mandat, norme et sanction | Événements institutionnels convertis selon des règles de profil ; aucun droit déduit automatiquement de l'affinité |
| F12 | Échange, dette réglée, cadeau ou prix accepté | Transfert réellement confirmé ; valeur économique et effet relationnel séparés |
| F14 | Agrégation d'un réseau | Conserver les propriétés revendiquées ; densité moyenne seule insuffisante si les chemins de contact comptent |

La coopération matérielle ne prouve pas une affection, et une hostilité n'interdit pas un échange. Le profil peut les corréler, mais doit rendre cette règle visible et modifiable.

## 6. Coût CPU et limites de représentation

Le stockage est parcimonieux : seuls les liens existants ou explicitement pertinents sont matérialisés. Les requêtes portent sur voisinage, type et contexte. Évaluer toutes les paires de participants à chaque cycle est exclu comme comportement initial. Les interactions de groupe déclarent leurs participants et la manière dont leurs effets se répartissent ; elles ne créent pas nécessairement un graphe complet.

Les analyses globales de réseau sont des tâches demandées, avec budget et fréquence propres. Si une simulation emploie une approximation, elle en conserve la version et les limites. Un plafonnement de relations ne doit pas effacer silencieusement une promesse ou un lien qui influence une autre famille.

La granularité peut varier par contexte : relation suivie entre deux personnes, lien entre deux organisations, distribution agrégée d'attitudes. Ces représentations ne sont pas supposées équivalentes. Les promotions et agrégations passent par F14 avec tests sur les propriétés conservées.

## 7. Plan de développement

| Lot | Livrable | Dépendances d'entrée | Critères de passage |
| --- | --- | --- | --- |
| **F10.1** | Liens dirigés, contextes et requêtes parcimonieuses | Types F00 seulement ; aucune horloge ni file obligatoire | A vers B distinct de B vers A ; participant sans agent ni carte ; dimension inconnue distincte de zéro et de l’absence de lien |
| **F10.2** | Interactions et mises à jour paramétrées | F10.1 ; contrat F01 si effets datés ; F08.2 seulement si réception simulée | Réapplication sans double effet ; règle versionnée ; effet attribuable à un événement ; connaissance et existence du lien séparées |
| **F10.3** | Durées, seuils et engagements informels | F10.2 | Décroissance indépendante du rendu ; échéance au bon instant ; engagement terminé une seule fois |
| **F10.4** | Réputation et interactions collectives | F10.2, port F08 si diffusion simulée | Témoins filtrés ; rumeur distincte du fait ; coût mesuré selon participants réellement concernés |
| **F10.5** | Couplages institutionnels et économiques | F10.3, ports F11/F12 | Sentiment distinct du droit ; échec du transfert sans effet « cadeau réalisé » ; retrait d'un port détecté |

**Première preuve C03a.** Deux participants externes, deux contextes et un lien dirigé suffisent. Consulter A vers B dans un contexte ne crée ni B vers A ni une valeur dans l’autre contexte. Ajouter un lien de valeur connue zéro, puis une dimension explicitement inconnue, permet de vérifier que ces cas restent discernables après échange de données. Le test ne charge pas de carte, de file d’événements, de modèle d’agent ou de module d’information.

**Preuve livrée C03b.** Le [guide et ses exemples](../C03B_AVIS_DIFFERES.md) ajoutent une notification différée avec la tranche utile de F08.2 et une règle explicite de F10.2. L’état d’un lien ne doit pas se propager aux connaissances d’un destinataire avant la réception. Reprendre pendant le transit puis répéter la livraison vérifie les engagements temporels. Réputation collective, droits institutionnels et économie restent des couplages ultérieurs, sans devenir des prérequis à la primitive relationnelle.

Les tests comprennent relations asymétriques, contextes contradictoires, interaction interrompue, événement dupliqué, participants devenus indisponibles, plusieurs sources de réputation et sauvegarde avant une échéance. Un exemple avec trois participants doit montrer qu'une information privée ne devient pas automatiquement collective.

## 8. Trois usages

Un équipage spatial peut entretenir confiance professionnelle et tensions personnelles séparées. Un atelier médiéval peut distinguer parenté, reconnaissance du métier et obligations informelles. Une simulation abstraite peut représenter les liens entre institutions sans individus ni positions.

L'intégration à un jeu existant commence par un adaptateur qui lit ses interactions et conserve ses identifiants. Le nouveau registre peut d'abord calculer sans effet sur le jeu, puis prendre l'autorité sur une seule dimension relationnelle après comparaison. La migration n'exige pas de remplacer en même temps économie, personnages et interface.
