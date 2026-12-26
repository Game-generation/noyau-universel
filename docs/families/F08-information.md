# F08 — Information, perception et mémoire

**Statut : tranches assertion et livraison C03b implémentées, API expérimentale ; extensions proposées.** Cette famille définit des mécanismes explicites de circulation et d'interprétation de l'information ; elle n'impose pas de modèle psychologique universel ni de moteur de langage.

[C03b](../C03B_AVIS_DIFFERES.md), version `0.1.0a15`, fournit `noyau.information` et `noyau.information_delivery`. Les assertions, leurs avis adressés et le registre de réceptions restent distincts. Trois instants dans une même horloge délimitent le premier profil : fait rapporté ≤ émission ≤ réception. La vue reçue n’expose aucun avis en transit ; la sauvegarde complète est une vue d’hôte. Les effets sont facultatifs, versionnés et publiés avec la réception. Aucun moteur de perception, arbitrage de vérité, oubli ou réseau de communication n’est ajouté.

## 1. Responsabilité et sous-familles

F08 distingue ce qui existe dans le monde, ce qu'une source a observé, ce qu'un destinataire a reçu et ce qu'il considère comme plausible. Cette séparation rend possibles la découverte, l'incertitude, les communications retardées, les rumeurs et des décisions qui ne disposent pas de toute la vérité du simulateur.

- **Observables** : faits qu'un domaine accepte de publier, précision, période de validité et conditions d'accès.
- **Capteurs et perceptions** : observation d'un observable, couverture, coût, bruit et limites déclarées.
- **Messages** : émission, destinataires, contenu, délai, livraison, échec et duplication.
- **Assertions et croyances** : proposition contextualisée, source, soutien, contradiction, révision et suspension du jugement.
- **Mémoire** : traces d'expérience, résumés, rappel, oubli paramétré et index de recherche.
- **Connaissances et transmission** : savoir-faire, information disponible, apprentissage et diffusion entre détenteurs.

F08 ne possède pas la température physique d'une salle : F04 ou F05 peut la posséder. Elle possède une mesure de cette température et l'historique de sa réception. Elle ne déduit pas d'un message qu'une transaction a effectivement eu lieu ; elle peut seulement enregistrer l'affirmation, jusqu'à réception d'une preuve reconnue par le scénario.

## 2. Granularité minimale et données

La primitive est **une assertion située, attribuée à une source**, datée lorsque le profil le demande. Elle peut concerner un objet, une personne, un lieu, une règle ou une proposition abstraite. Une application n'ayant besoin que de messages peut utiliser cette sous-famille sans moteur de croyance ni mémoire individuelle détaillée.

| Élément | Nécessaire | Optionnel |
| --- | --- | --- |
| Assertion | Identifiant, type de proposition, contenu structuré, source, contexte | Modalité, justificatifs, confiance, expiration |
| Observation | Observable ciblé, valeur reçue, instant observé, méthode ou profil | Position, couverture, précision, coût |
| Livraison | Message, émetteur, destinataire, instant d'émission et état de livraison | Canal, portée, file d'attente, accusé |
| Croyance | Détenteur, proposition, état de jugement, modèle de mise à jour | Poids, sources contradictoires, seuil d'action |
| Mémoire | Détenteur, référence à la trace, politique de conservation | Saillance, résumé, index sémantique externe |

« Inconnu », « faux », « non observé », « périmé » et « impossible à déterminer » sont distincts. La confiance n'est obligatoire que pour un profil qui sait l'interpréter. Une probabilité calibrée, un score heuristique et une catégorie qualitative ne peuvent pas être substitués sans conversion explicite.

## 3. État de référence et temps

Il faut distinguer au minimum **instant du fait ou de l'observation**, **instant de réception** et **intervalle de validité** lorsque le mécanisme en a besoin. L'horodatage technique d'enregistrement sert au suivi ; il ne remplace pas ces temps simulés. Une nouvelle reçue tard ne réécrit pas les décisions déjà prises avec les informations disponibles à l'époque.

F08 possède les messages et représentations internes qu'elle gère. Les faits de référence restent dans leurs domaines. Un reçu économique, un droit institutionnel ou une position spatiale ne devient pas modifiable en éditant sa copie dans une mémoire. Chaque entrée garde sa provenance et les corrections se rattachent à l'entrée corrigée.

Les opérations conceptuelles sont `déclarer_observable`, `observer`, `émettre`, `livrer_jusqu'à`, `réviser_jugement`, `interroger_connaissances` et `oublier_selon_politique`. Elles produisent des observations, livraisons, changements de croyance ou résultats de recherche. Elles ne modifient pas directement la physique, les relations ou les comptes.

Le contrat F01 sert aux délais, expirations et révisions. Une table hors temps peut se limiter à F00 ; le port temporel devient nécessaire dès qu'un profil active une évolution. Un appel de consultation de l'interface doit rester sans effet. Un acte de perception qui dépense une ressource est en revanche une commande explicite, enregistrée et soumise au temps du jeu.

## 4. Couplages conditionnels

Le mode autonome est un registre d'assertions et un réseau de messages alimenté par l'hôte. Ni carte, ni corps, ni citoyens individuels, ni intelligence artificielle générative ne sont nécessaires.

| Famille | Couplage possible | Conditions et comportement sans port |
| --- | --- | --- |
| F02 / F04 / F05 | Visibilité, distance, signal ou mesure d'un milieu | Le domaine expose une requête bornée ; à défaut le scénario fournit une disponibilité abstraite |
| F06 | Recherche, enquête, formation ou observation coûteuse | Résultat publié après réalisation ; aucune connaissance accordée par la seule intention |
| F09 | Information utilisable pour choisir une action | Vue filtrée par détenteur et contexte ; accès au monde complet interdit sauf profil omniscient explicite |
| F10 | Diffusion par relations, crédibilité attribuée à une source | Type de lien et règle de transmission déclarés ; aucune assimilation automatique confiance sociale/probabilité de vérité |
| F11 | Rôles, secrets institutionnels, procédures de publication | Port d'autorisation explicite ; absence du port implique une politique locale déclarée, pas un accès illimité implicite |
| F12 | Prix connus, offres et reçus | Séparer information commerciale, offre engageante et opération réalisée |
| F14 / F15 | Résumés, rétention, sauvegarde | Conservation déclarée de la provenance, des contradictions et des messages encore en transit |

Une observation physique peut être exacte tout en étant ancienne. Une source réputée fiable peut transmettre une information fausse. Le couplage doit pouvoir représenter ces deux situations sans modifier le modèle sous-jacent.

## 5. Contrats d'interprétation et garde-fous

Un texte libre peut accompagner une proposition structurée, mais ne doit pas devenir l'unique moyen de déclencher un effet. Une extension de langage peut proposer une assertion ou une intention. Le domaine destinataire vérifie les identifiants, préconditions, droits, durée et ressources avant de l'accepter. La bibliothèque de base fonctionne sans cette extension.

Une politique de révision précise son comportement face aux sources contradictoires : conserver les alternatives, privilégier certaines preuves, demander une observation ou suspendre le jugement. Le noyau ne tranche pas universellement la « vérité sociale » par moyenne des scores.

Les savoirs techniques demandent une séparation particulière. **Connaître un procédé** relève de F08 ; **disposer d'une recette exécutable** relève de F06 ; **avoir le droit de l'utiliser** peut relever de F11 ; **posséder les moyens matériels** relève des registres et services concernés. Acquérir une connaissance ne crée donc ni atelier ni matériaux. La recherche peut produire une hypothèse, un résultat d'essai, un savoir transmissible ou une amélioration de procédé ; le profil précise lequel. Un graphe de prérequis est possible, mais un arbre technologique scénarisé reste un contenu, pas une hiérarchie universelle inscrite dans le moteur.

La suppression d'une mémoire peut réduire les capacités futures de rappel. Elle ne supprime ni une dette réelle, ni une relation existante, ni un événement du journal d'audit conservé par F15. Si un profil veut modéliser un oubli qui modifie une relation, il émet une commande relationnelle distincte selon une règle explicite.

## 6. Exécution CPU et granularité adaptable

Les index portent d'abord sur identifiants, types de propositions, détenteurs et intervalles. Ils sont bornés et paginés. Une recherche textuelle simple peut suffire ; embeddings, serveur vectoriel et GPU restent des choix d'adaptateur, jamais des dépendances du socle.

La diffusion parcourt les destinataires choisis, pas tous les habitants du monde. Les politiques plafonnent messages simultanés, taille des contenus, nombre de sources par croyance et durée d'historique. Une agrégation doit distinguer information supprimée, résumée et encore récupérable. Une surcharge CPU peut retarder le calcul réel d'une livraison, sans modifier son instant simulé ni laisser les consommateurs dépasser cette frontière causale. Un retard dans le monde simulé n'est introduit que par un modèle explicite de capacité ou de congestion du canal ; il dépend de l'état simulé, pas des performances de la machine.

Les résumés agrégés d'une population peuvent conserver une distribution de croyances. Remplacer toute une ville par une opinion unique serait un changement de modèle, à déclarer, et non une optimisation transparente.

## 7. Plan de développement

| Lot | Livrable | Dépendances d'entrée | Critères de passage |
| --- | --- | --- | --- |
| **F08.1** | Assertions, provenance, observables et vues par détenteur | F00 ; contrat de temps si données datées | Inconnu distinct de faux ; références stables ; une vue ne révèle aucun champ non autorisé |
| **F08.2** | Messages, délai, livraison et duplication contrôlée | Tranche assertion de F08.1, dates F01 ; reprise minimale F15 ou fournisseur hôte conforme si état en transit | Réception tardive ; sauvegarde en transit ; accusé dupliqué sans double effet |
| **F08.3** | Jugements contradictoires et politiques de révision | F08.1–2 | Deux sources incompatibles conservées ; correction traçable ; absence de confiance numérique acceptée |
| **F08.4** | Mémoire, rétention et rappel borné | F08.3 ; port F15 facultatif | Oubli reproductible ; provenance du résumé ; limites mémoire observables |
| **F08.5** | Adaptateurs de perception et de transmission | Ports F02/F06/F09/F10/F11 selon exemple | Exécution autonome inchangée ; erreur claire si le profil exige un port manquant |

**Convergence progressive avec les relations.** C03a valide un lien statique de F10.1 sans F08. La livraison [C03b](../C03B_AVIS_DIFFERES.md) ajoute une assertion et un avis à réception différée ; elle n’exige ni perception physique, ni moteur de croyance, ni institution complète. Son scénario sépare la date du fait, l’émission et la réception, recharge un message en transit et répète sa livraison sans appliquer deux fois l’effet promis. Une réception ne modifie un lien que si une règle relationnelle déclarée la prend en compte.

La diffusion d’une information ne suit pas le bilan d’un transfert matériel : l’émetteur peut conserver ce qu’il sait après réception par le destinataire. Ce sont deux invariants de domaine distincts, même si les deux opérations réutilisent une enveloppe datée ou un protocole de résultat. Le noyau commun ne doit pas les confondre.

Les tests doivent couvrir l'ordre des messages, la livraison après expiration, un destinataire supprimé, une contradiction, une tentative d'écriture du monde par une mémoire et la lecture répétée d'un même état. Une simulation relancée avec le même journal doit reproduire les informations effectivement reçues, dans le profil déterministe annoncé.

## 8. Usages comparés

Dans un vaisseau, un équipage reçoit des mesures et des rapports retardés. Dans un village, des témoins transmettent des récits partiels à travers leurs liens. Dans une simulation abstraite, des organisations échangent seulement des messages sur un réseau sans coordonnées spatiales.

Ces applications peuvent partager la livraison, la provenance et la révision des assertions. La portée d'un capteur, la vitesse d'un messager et les règles de divulgation restent configurables dans les adaptations. C'est cette distinction qui permet d'ajouter plus tard de la physique ou des institutions sans réécrire les mémoires existantes.
