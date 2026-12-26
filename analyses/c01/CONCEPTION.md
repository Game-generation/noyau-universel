# Quels mécanismes doivent être universels ?

[Sommaire](README.md) · [Décisions du projet](../../docs/DECISIONS.md) · [Cadre de causalité](../../docs/CAUSALITE_ET_PROVENANCE.md)

**Je jugerais la bibliothèque sur le coût d’une innovation.** Peut-on introduire une configuration crédible en changeant des données ? Une loi nouvelle peut-elle s’ajouter dans un module circonscrit ? Peut-on retirer ce module et savoir exactement quelles opérations deviennent impossibles ? Ces trois essais apportent davantage qu’un décompte de familles.

Cette note distingue les observations exécutées sur C01 des exemples de conception proposés pour les prochains lots. Les exemples matériels, sociaux et procéduraux ne décrivent aucune fonctionnalité déjà livrée dans un jeu.

## 1. Trouver la frontière du partage

Une conduite, une promesse et un message peuvent relier A à B. Tous trois peuvent avoir une échéance, une origine et un résultat observable. Leurs conditions de réussite divergent. Une unité transférée quitte un stock. Une information transmise peut rester connue de l’émetteur. Une promesse crée une obligation et peut expirer sans que l’action promise ait eu lieu.

**Expérience exécutée.** Dans [compositions.py](compositions.py), le même protocole planifie à 5, attend, traite, recharge avant acquittement puis confirme. Deux capacités partent de `[1, 0]`. Le transfert termine à `[0, 1]`, la diffusion à `[1, 1]`. Les deux conservent une seule acceptation. Le noyau ignore le sens des deux cases. Cette petite expérience justifie le partage du transport temporel et laisse à la capacité l’invariant de sa transition. Elle ne démontre ni un réseau complet ni une théorie des croyances.

| Niveau de changement | Où intervenir | Épreuve de découplage |
| --- | --- | --- |
| Variante de données | Définition du contenu, avec unités et plage valide | Un nouvel équipement ou une nouvelle convention sociale réutilise strictement la même loi. |
| Assemblage différent | Connexions, quantités, orientation, priorités et contraintes explicites | Modifier une connexion change le résultat sans changer le nom de l’objet ni le solveur. |
| Nouvelle loi | Fournisseur d’une capacité déclarée et versionnée | Changer le fournisseur laisse les consommateurs existants utilisables dans leur domaine commun. |
| Nouvelle signification | Contrat spécialisé et éventuelle migration | Un ancien client refuse l’effet qu’il ne sait pas interpréter. |

Une règle de calcul qui consulte le nom commercial, le libellé traduit ou la catégorie narrative du producteur signale souvent une dépendance inutile. Une identité stable reste légitime pour retrouver une instance, une définition immuable, une règle versionnée, une cible, un propriétaire ou une provenance. Éliminer toutes les comparaisons d’identifiants à l’aveugle casserait les garanties de C01.

**Test de renommage.** Modifier le libellé laisse l’état canonique causal inchangé. Remplacer les identifiants demande une bijection de toutes les références et une comparaison modulo cette bijection. Si une identité détermine un tirage ou un départage, déclarer cette influence et prévoir une clé de simulation distincte quand l’identité doit pouvoir changer. Confondre renommage et réattribution produirait un mauvais test.

## 2. Décrire ce qui agit sans fabriquer un objet par cause

La granularité minimale est le plus petit fait dont la distinction peut modifier une décision admise par le profil. Pour un effet donné, partir de la question « si cette valeur changeait seule, quel résultat pourrait changer ? ». Si la réponse est précise, identifier la source et le domaine de validité. Cette démarche s’applique aussi à un délai social, à un droit temporaire ou à une politique de partage des ressources.

| Nature d’une donnée | Exemple matériel | Exemple social | Conséquence pour la reprise |
| --- | --- | --- | --- |
| Définition versionnée | Masse à vide | Conditions d’un mandat | Retrouver la version et les paramètres qui ont servi. |
| État faisant autorité | Quantité réellement présente | Mandat effectivement accordé | Sauvegarder la valeur chez son propriétaire. |
| Dérivation | Masse totale, débit admissible | Éligibilité calculée à une date | Recalculer avec les mêmes entrées et dépendances. |
| Observation située | Mesure publiée par un capteur | Message reçu par un tiers | Conserver valeur, source et dates si des décisions futures en dépendent. |
| Décision en cours | Réservation ou débit engagé | Offre, promesse ou contestation | Conserver l’identité de l’opération et ses obligations restantes. |
| Frontière déclarée | Apport externe plafonné | Décision d’une institution hors simulation | Rejouer l’entrée datée ou conserver la règle qui permet de la reproduire. |

Un cache supprimable et recalculable peut rester hors sauvegarde. Si sa suppression modifie la prochaine décision, il manque une donnée d’état ou une règle de départage. Même examen pour une consommation aléatoire, un ordre d’itération ou une date choisie par le rendu. Un champ inconnu, une propriété absente, une capacité désactivée et une mesure égale à zéro ont des conséquences différentes. Une valeur par défaut significative appartient à une définition ou à une migration identifiable.

Je limiterais la première explication à une chaîne courte, interrogeable après un effet important. Quelle règle et quelle version ? Quelles valeurs ou révisions déterminantes ? Quelle condition a limité l’action ? Quel changement a été engagé et par qui ? Une référence `Origin` désigne une cause déclarée. Pour un effet à plusieurs parents, elle peut référencer une décision qui conserve les contributions utiles. Inutile d’imbriquer l’historique entier dans chaque message. Si une pièce de preuve a expiré, l’explication doit le dire.

## 3. Faire porter l’autorité sur l’invariant

Deux expériences de [compositions.py](compositions.py) montrent des risques opposés.

- **Autorité trop large.** Deux écritures indépendantes visent deux cases différentes avec la révision 0. La première passe, la seconde échoue sur `stale_revision`. C’est la garantie normale de `CommandOwner`. Avec une révision pour tout un monde, un changement local invaliderait des intentions sans rapport.
- **Autorité trop étroite.** Une source et une destination pleines détiennent chacune une unité. La source accepte le débit. La destination refuse le crédit. Chacune respecte son invariant local, mais le total passe de 2 à 1. C’est une erreur de composition volontaire qui illustre la limite documentée du propriétaire unique.

Dans un premier magasin, réunir sous une même autorité les emplacements dont le transfert doit être indivisible. Dans une société, une opinion personnelle tenue par un acteur et un droit institutionnel tenu par une organisation ont des histoires indépendantes. Les deux faits peuvent se contredire. Une seule révision commune leur imposerait des conflits artificiels.

Pour une opération traversant réellement plusieurs propriétaires, distinguer deux cas avant d’écrire un coordinateur.

1. **Échange instantané.** Préparer sur une même vue, vérifier révisions et disponibilités, puis publier ensemble débit, crédit et résultat. En cas de refus, aucune écriture métier. Définir le point de publication unique. Deux appels successifs à `apply` ne le fournissent pas.
2. **Opération durable.** Réserver, prélever, placer en transit, livrer ou constater la perte. À chaque frontière, désigner qui possède la quantité. Une réservation diminue la disponibilité, tout en restant incluse dans le stock physique jusqu’au prélèvement. Le transit est compté une seule fois. Une interruption conserve le travail déjà fait.

Exemple de test futur en système fermé. Au départ, 10 unités sont en source. Une réservation de 4 laisse 6 disponibles et 10 présentes. Après prélèvement, 6 sont présentes et 4 en transit. Après livraison partielle de 3, 6 sont en source, 1 en transit, 3 en destination. Une interruption doit conserver ce total et nommer le sort de la dernière unité. Reprendre à chacune des frontières puis répéter la dernière demande. Le total, la disponibilité et les engagements doivent rester cohérents.

## 4. Géométrie, propriétés et mécanique

### Une grille de construction qui laisse les objets indépendants

Pour [F02](../../docs/families/F02-espaces.md) et [F03](../../docs/families/F03-matiere.md), conduire un seul essai à deux résolutions. Une surface carrée de 1 m de côté sépare deux régions. Deux faces orientées y portent des accessoires distincts. Un passage et un élément fin traversent le support. Explorer la même scène sur une grille de 1 m puis de 0,5 m.

- La subdivision d’une face en quatre zones de couverture conserve l’identité de la pièce physique, sa masse et ses ouvertures. La couverture indexée et le nombre d’objets possédés sont deux décomptes distincts.
- Un élément de section inférieure à la cellule peut longer ou traverser plusieurs cellules. Son encombrement dépend de sa géométrie et du dégagement exigé. Deux segments qui se croisent ne deviennent raccordés qu’en présence d’une jonction admise.
- L’orientation de la face sert au repérage. La fonction de protection, de séparation ou d’appui dépend de la définition et du voisinage. Une région inconnue ou non chargée ne vaut pas automatiquement un extérieur.
- Un plan, un aperçu et un objet construit ont des statuts différents. La confirmation d’une pose doit retrouver une pièce initiale, apportée ou produite. Le simple fait de dessiner une surface ne justifie ni matière gratuite ni masse ajoutée deux fois.

Une grille divisée par deux sur chaque axe multiplie par huit le nombre de cellules d’un volume 3D entièrement matérialisé. Cela ne prédit pas la mémoire d’une scène clairsemée. Compter les cellules réellement allouées, les références d’occupation et les objets actifs. Faire le même essai en atelier, dans une installation industrielle et dans un habitat mobile lorsque ces clients seront prêts. Les différences de matériaux et de conventions appartiennent aux données des clients.

### Une contribution mécanique commune, des conditions propres à chaque producteur

Un câble qui tire une charge et un actionneur qui expulse de la matière peuvent fournir au même calcul une contribution d’effort. Le contrat utile précise le corps cible, le vecteur, le repère, le point d’application, l’intervalle de validité et la cause. Le modèle de production indique ce qui a réellement permis cet effort et où se trouve la contrepartie. Une valeur nominale affichée ne suffit pas.

Pour [F04](../../docs/families/F04-dynamique.md), tester d’abord deux fournisseurs fictifs qui donnent la même contribution sur le même corps, à masse et conditions initiales égales. Attendre la même variation mécanique. Déplacer ensuite le point d’application hors de la ligne passant par le centre de masse. La rotation peut changer. Ajouter un appui ou changer de repère donne encore un autre problème. Le profil de mouvement doit distinguer accélération du repère, champ externe et réaction du support. Une vitesse constante seule ne crée aucun appui.

Pour [F05](../../docs/families/F05-reseaux.md), une liaison directe et un chemin composé de segments peuvent fournir la même prestation si leurs ports, limites, pertes et délais le permettent. Le chemin doit déclarer son domaine de fonctionnement. Transport de matière, transport d’énergie et transmission d’un ordre sont trois services distincts. Le modèle choisit où la conversion a lieu. Une alimentation électrique seule ne justifie pas une poussée sans mécanisme d’échange de quantité de mouvement déclaré. Un catalogue d’infrastructures technologiques précises peut attendre les clients.

Épreuve de bout en bout proposée. Une commande demande une prestation. Le réseau annonce une capacité, le stock autorise une quantité, le fournisseur calcule l’effet réalisable. Si une rupture survient à 3 avant la cible 10, recalculer jusqu’à 3 les contributions couplées. Vérifier les bilans, les pertes et les invalidations de masse, de centre et d’inertie. La capacité maximale d’un contenant reste distincte de son contenu. Un effort déjà pris en compte par le flux ne doit pas être ajouté une seconde fois par l’actionneur.

### Jusqu’où pousser les unités ?

Je conserve la recommandation d’une algèbre dimensionnelle **facultative** pour les domaines qui commencent à combiner des grandeurs. Le profil exact actuel traite bien des conversions multiplicatives et de petites quantités discrètes. Avant F04/F05, essayer des signatures comme `débit × durée → quantité` et `masse × accélération → force`. Une composition dimensionnellement valide peut encore être sémantiquement fausse. Un travail et un moment de force peuvent s’exprimer avec les mêmes dimensions. Le second exige aussi une orientation. Une température absolue et un écart de température ont des conventions de conversion différentes.

Garder les comptes et les décisions discrètes exacts là où ils le sont. Autoriser les intégrateurs numériques à travailler dans une représentation mesurée, avec domaine, unités, erreurs et règles de franchissement des seuils. Tester les deux côtés d’un seuil et le cas ambigu. Une trajectoire proche qui a franchi une ouverture fermée est un échec si le passage était interdit. Un modèle statistique de groupe doit annoncer ce qu’il redistribue et respecter les identités ou obligations déjà acquises. Ces garanties peuvent coexister dans une même application.

## 5. Prouver l’indépendance sans géométrie

**Cas proposé pour C03.** À 2, une institution retire un mandat. B reçoit un avis à 5, A à 9. À 7, A peut encore croire le mandat valide et tenter une action. Le service d’autorisation applique la règle institutionnelle courante. L’acteur apprend l’éventuel refus selon la politique de communication. Sa confiance en B peut évoluer seulement si une règle et une information qu’il a reçue le justifient.

Le test doit distinguer la date du fait, l’émission, la réception et l’usage de l’information. Interrompre la simulation à 6, reprendre, répéter l’avis, changer le libellé de B et consulter dix fois une vue non autorisée. Vérifier le sens A vers B et B vers A, l’absence de révélation anticipée et l’unicité de chaque effet. Une vue omnisciente de diagnostic et la vue d’un participant ont des droits différents. La lecture de l’une ne doit modifier ni l’autre ni les tirages de la simulation.

Cela prépare les enjeux cachés et le marchandage sans introduire une classe universelle de personnage. Posséder un titre, avoir l’objet en main, savoir qu’il existe, pouvoir agir et choisir de le faire sont des faits différents. Une offre peut être acceptée sans que la livraison se soit produite. Une rupture d’engagement peut avoir une conséquence institutionnelle et n’affecter que plus tard une relation, selon les preuves disponibles.

Lors d’une génération procédurale, séparer le candidat, la validation et la réalisation. Deux agents peuvent recevoir des rôles possibles sans qu’un mandat soit déjà accordé. Un budget de recherche épuisé donne « inconnu dans ce budget ». Une incompatibilité démontrée donne « impossible selon ces contraintes ». Distinguer les deux évite qu’un ordinateur plus lent modifie silencieusement les lois du monde. Conserver version, paramètres, état du tirage ou résultat engagé selon la promesse de reprise.

## 6. Réduire les lots sans réduire l’ambition

Le [plan de convergence](../../docs/PLAN_AVANCEMENT.md#L41-L50) reste pertinent. J’en modifierais la granularité à trois endroits.

| Étape | Tension dans les documents | Décision proposée et vérification |
| --- | --- | --- |
| C02, espace | Le lot cite F02.1–2. Les empreintes sous-cellule relèvent de [F02.3](../../docs/families/F02-espaces.md#L91). | Commencer par adresses, deux vues d’une interface et changement de repère. Pour revendiquer l’occupation, joindre uniquement la tranche utile de F02.3 et vérifier les recouvrements contre une recherche exhaustive. |
| C02, assemblage | [F03.3 dépend de F03.2](../../docs/families/F03-matiere.md#L87-L88), qui appelle des transactions. La coordination entre propriétaires arrive dans C05. | Fournir d’abord une nomenclature statique, des références uniques et un bilan pur. Un magasin local peut suivre. La construction avec prélèvement et réservation exige son propre essai d’engagement. |
| C03, relation | [F10.1](../../docs/families/F10-relations.md#L80) exige seulement F00. [F08.2](../../docs/families/F08-information.md#L81) introduit le délai de transmission. | Prouver d’abord un lien dirigé avec contexte et valeur inconnue, sans file ni espace. Puis ajouter un avis différé et son point de reprise. |
| C04–C05 | Des délais, contacts et ruptures peuvent invalider une prévision. | Commencer par une loi sans rendu, puis une interruption commune et une reprise à la frontière. Ne mutualiser que le protocole réellement partagé. |
| C06–C08 | Les agrégats peuvent préserver les totaux et perdre les engagements individuels. | Protéger une identité et une obligation avant agrégation. Exiger leur conservation au raffinement et rendre les pertes déclarées consultables. |
| C09 | Une migration simultanée de plusieurs responsabilités rend les écarts difficiles à expliquer. | Faire calculer une seconde implémentation en lecture seule sur les mêmes entrées. Comparer les résultats utiles puis transférer l’autorité une fois. Tester retour et sauvegarde. |

**Présentation.** Je maintiens l’intérêt d’une inspection visuelle précoce. Je commencerais avec [F16.1](../../docs/families/F16-presentation.md), une vue lisible de la même scène en coupe et du même lien en chronologie. L’utilisateur doit pouvoir sélectionner un élément, retrouver le propriétaire du fait affiché et comprendre un refus. Le dessin ne possède aucun stock. Un essai avec affichage absent, lent ou irrégulier doit préserver les résultats causaux pour les mêmes commandes datées. Un moteur graphique complet ne constitue pas un préalable aux deux premières preuves.

**Discipline de développement.** Pour une règle pure, un exemple, une limite et un contre-exemple peuvent suffire. Pour une mutation, ajouter le refus sans effet partiel et le rejeu. Pour une échéance, ajouter la reprise au pire moment. Pour une optimisation, rejouer la même entrée face au témoin avec instrumentation séparée. Archiver le cas qui a départagé deux options. Éviter de relancer une campagne longue et inchangée quand un seul scénario permet d’expliquer l’écart.

La bibliothèque aura franchi un cap lorsque deux clients très différents pourront réutiliser une même capacité, qu’un troisième pourra s’en passer, et que tous trois sauront expliquer le résultat d’une action avec les seuls composants qu’ils ont choisis.
