# C11 — Système de combat générique (proposition)

Proposition de famille de briques pour un **système de combat spatial générique**, indépendante de tout univers, conforme aux contraintes du noyau : CPU seul, pas de GPU, fonctionnement local, temps explicite, une autorité par fait, influences explicites, coût borné et mesurable, portabilité par contrats. Le jeu client (ex. *Le Vaisseau*, 2156-2256) fournit ses catalogues, ses unités et ses conventions ; ce document ne fournit que la structure.

Conçu avec le skill `creation-systeme-de-jeu` ; le document maître spécifique au Vaisseau est déposé dans le dépôt *Le-vaisseau* (`docs/systeme-de-combat.md`).

## 1. Principes

1. Le combat lit l'état réel de l'entité qui combat et y écrit ses conséquences : aucune statistique propre.
2. Lois physiques du monde client toujours vraies ; seule l'ingénierie varie. Trois limites universelles : masse à éjecter, énergie disponible, chaleur à évacuer.
3. Pas de barre de vie : un impact touche un composant précis et ce qui s'y trouve.
4. Granularité choisie par le jeu : respecter les lois sans simuler chaque détail.
5. Le joueur (ou le PNJ joueur) choisit : toute proposition d'assistant cède à sa décision.

## 2. Temps et commandement

- Le combat avance par **pas de temps** (durée adaptée au contexte, ex. 1–120 s).
- **Pause tactique** automatique à chaque événement et sur demande, à tout moment, quel que soit le pas courant. Pendant la pause, on programme des ordres pour les prochains pas ; ces ordres sont bornés par les mêmes délais que le temps réel (délai du poste, attention de l'opérateur). **Aucun ordre instantané.**
- Le temps de combat est un temps logique explicite, distinct du temps d'affichage.

## 3. Cinématique (brique mouvement)

Chaque **mobile** (vaisseau, projectile guidé, drone, leurre) : position r (3D), vitesse v, accélération propre a, masse m, réserve d'ergol, poussée par axe, attitude et couples.

```
dv = a·dt ; dr = v·dt ; m -= débit·dt ; a = F/m(t)
énergie d'impact = ½·m·|v_rel|² (+ énergie propre de la charge)
pesanteur apparente à bord = -a_propre - ω×(ω×r) - α×r - 2ω×v_rel
```

Gravitation : intégration newtonienne des corps centraux ; au-delà du régime newtonien, le jeu client fournit sa loi de translation (ex. boosts de Lorentz). Manœuvres : mise à portée, alignement d'arme, évasion, fuite, « rouler » pour présenter le flanc protégé. Rien ne freine tout seul : freiner = même Δv qu'accélérer.

## 4. Détection et signatures

- **Signatures** d'une entité : thermique, radar, optique, émissions, sillage — somme pondérée, réductible par des traits de furtivité, augmentée en poussant ou en tirant.
- **Capteurs** passifs (direction seule) et actifs (direction + distance, détectables par la cible). Portée effective modulée par l'opérateur (humain : 75–125 %) ou une IA.
- **Solution de tir** σ ∈ [0, 100 %] : `modificateur_tir = 0,8 + 0,4·(σ/100)`. Passifs seuls plafonnent σ. Les projectiles non guidés perdent σ.
- **Contre-mesures de détection** : brouillage, faux échos, leurres (feux, paillettes, complets, sosie), drones en leurre, silence radio.

## 5. Armes

| Famille | Principe | Contre-mesure |
|---|---|---|
| Projectile guidé (missile/torpille) | petit mobile autonome, Δv limité, guidage par canaux | leurres, antimissiles, brouillage |
| Cinétique (canon/railgun) | ½·m·v² + vitesse relative de la cible | blindage, évasion |
| Faisceau (laser/particules) | énergie déposée, divergence | bouclier magnétique (particules), miroirs, manœuvre |
| Non cinétique (chimique, EMP, viral, biologique) | effet sur systèmes ou personnes | durcissement, isolation, contre-mesures médicales/cyber |

Un projectile guidé est un **assemblage de composants** (corps, moteur, charge, nez/chercheur, équipement) : chaque composant pèse, coûte, exige des technologies, et définit le profil (saturation, pénétration, furtif, seconde passe, charge lourde). Déploiement : inerte, préprogrammé, direct (guidé). Guidage : tant que le canal tient, le projectile corrige et peut être réorienté ; sans guide, autodestruction après minuterie. Saturation : défense finie → probabilité de « leakers » (loi binomiale).

## 6. Défense en couches

```
1. Brouillage / faux échos / sosie
2. Leurres
3. Antimissiles
4. Tir rapproché (canons, faisceaux)
5. Bouclier magnétique (plasma, particules chargées, radiations partielles)
6. Blindage (débris, éclats, lasers atténués)
```
Chaque couche a un coût (énergie, chaleur, munitions, stocks) et un seuil de saturation. Présenter le flanc le plus protégé est une manœuvre.

## 7. Entités semi-autonomes (drones)

Petits vaisseaux obéissant à une mission et une conduite réglée d'avance. Groupes (nombre choisi par le jeu, ex. 4), chacun volant au rythme de son membre le plus lent. Séparation partout ; réunion au hangar ou à proximité. Liaison coupée → conduite préprogrammée. Réserve de Δv : partir, s'arrêter, rentrer comptent triple.

## 8. Conduite, postes et assistance

Chaque sous-système a un **poste** tenu par un opérateur humain ou une IA ; l'autorité suprême (capitaine) valide, refuse, force ou délègue. L'assistance dépend de l'état du poste (énergie, chaleur, compétence, IA). L'IA est un module avec des traits (origine, fiabilité) : elle peut aider ou nuire. Un **veto** humain peut exister sur les actions sensibles.

## 9. Guerre électronique et intrusion

Acteurs : opérateurs offensifs humains ou IA, défenses (firewall, contre-mesures automatiques, traçage et contre-intrusion, audit). Cibles graduées du marginal (capteurs secondaires) au critique (conduite de tir, énergie, IA de bord) au décisif (contrôle du vaisseau — un vaisseau habité garde toujours une part non piratable). Actions graduées : intrusion subtile, force brute, sniffer, spoofer, cheval de Troie, ver, pots de miel, portes dérobées. Protections : systèmes isolés, lignes analogiques, cages durcies.

## 10. Dégâts et entités vivantes

Impact → composant précis (selon point d'impact, orientation, protection de zone) → état du composant, réseaux coupés, incendies, équipements détruits. Les personnes présentes subissent blessures (localisation, gravité, évolution) et stress (attention, réaction, obéissance dans les cas limites). Efficacité = compétence × capacité du moment, limitée par le pire facteur (blessures, fatigue, environnement, stress). Soins : triage, chirurgie, durée. Les dégâts se propagent entre matériel et vivants (brèche = perte d'air, etc.).

## 11. Ressources

Munitions, ergols, énergie, chaleur, stocks de leurres : consommés pour de bon pendant le combat, réapprovisionnables selon les règles du jeu client. Chaleur à évacuer par radiateurs ; énergie fournie par réacteur (+ batterie de secours). Tout sous-système en marche chauffe et consomme.

## 12. Combats multi-entités et rapprochés

Plusieurs adversaires réels (chacun avec état, capteurs, armes, connaissances), partage d'information entre alliés, défense croisée. Cible de référence commune, modifiable par ordre. Convois d'entités non combattantes. Abordage : phase simulée pas à pas sur le plan interne de l'entité, avec sas, portes, défense de coursive — jamais exclue par un combat multi-entités.

## 13. Règles d'engagement

Fixées par l'autorité du joueur avant/pendant le combat, contraignant opérateurs et IA (tir au premier, protection de civils, veto sur armes de destruction massive, autorisation d'intrusion offensive). Fuir, négocier, se rendre sont de vraies issues.

## 14. Progression technologique

Le jeu client fournit un arbre de technologies. Certaines technologies sont des **game changers** : elles changent la nature du combat (contre-technologies, obsolescence de stratégies entières), pas seulement des chiffres.

## 15. Budget de calcul

CPU seul. Pas adaptatif, intégration par pas, calculs par lots, structures parcimonieuses. Coût borné et mesurable par pas de combat (référence : ~0,1–0,2 ms/s simulée pour une bataille moyenne sur machine modeste).

## 16. Pseudo-code de référence

```mermaid
graphe
  A[Début du pas] --> B[Intégrer cinématique + champs]
  B --> C[Capteurs, solution de tir σ]
  C --> D[Projectiles en vol : guider / minuterie]
  C --> E[Armes prêtes : tir selon ordres et ROE]
  D --> F[Impacts : dégâts composant + vivants + effets spéciaux]
  E --> F
  F --> G{Événement ou demande ?}
  G -->|oui| H[PAUSE : programmer ordres bornés]
  H --> I[Reprise]
  G -->|non| I
  I --> J{Combat fini ?}
  J -->|non| A
  J -->|oui| K[Écrire les conséquences dans l'état réel]
```

```
impact(arme, cible, point, orientation) :
  énergie = ½·m·|v_rel|² + énergie_charge
  composant = choisir_composant(cible, point, orientation)
  appliquer_dégâts(composant, énergie)
  pour vivant dans composant : appliquer_blessure + stress
  si effet non cinétique : appliquer_effet_spécial(cible, type)

défense(salve) : pour chaque projectile, dans l'ordre d'arrivée :
  brouillage → leurre (test ECM/ECCM) → antimissile → tir rapproché → sinon LEAKER

ORDRE(type, params, t) :
  délai = délai_poste × (1 + stress) × état_module
  si t < t_courant + délai : rejeté ; sinon mis en file
```

---

## 17. Formules de référence (contrats exécutables)

Ces opérateurs sont donnés comme contrats : toute implémentation doit produire les mêmes ordres de grandeur. Les constantes entre crochets sont des conventions du jeu client.

```
# Cinématique
acc_propre(m, F) = F / m                      # m fond avec le debit d'ergol
energie_impact(m, v_rel) = ½ · m · v_rel²
dv_total = VOL · reserve                      # VOL: constante de volume du client

# Détection
force_jet(P_mw) = clamp(sqrt(P_mw / P_REPERE), bornes)
solution(vues, parallaxe) = 1 - Π(1 - chance_i · precision_i/1000)   # passifs plafonnent sans distance
viser(sol) = TIR_FLOU + (TIR_NET - TIR_FLOU) · sol/ECHELLE            # ~0,8..1,2
percer(gene, d) = gene · d² / (d² + PERCEE²)                            # brouillage percé de près

# Dégâts
elan_missile(m, v) = min(2, 0,5 + 0,5 · (m_sec/m_ref) · (v/v_ref)²)    # têtes "contact"
elan_obus(v_obus, v_rapprochement) = clamp(((v_obus + v_rapp)/v_obus)², 0.25, 2)
degats_bataille = points_catalogue × TAUX                             # TAUX: conversion client (ex. 0,35/0,62)

# Toucher
chance_toucher(arme, distance, v_travers_cible, esquive_cible, gene)
  = base(arme, distance) × f(v_travers) × (1 - esquive) × (1 - gene)
    × (500 + aisance_poste/2)/1000 × pointage × viser(solution)/1000
  esquive_cible = min(1, acc_cible · k)        # cible qui accélère = dure à toucher

# Défense en couches, par missile et par ordre d'arrivée
resoudre_impact(missile):
  pour couche dans [brouillage, leurres, antimissiles, tir_rapproche]:
    si couche disponible et test_couche(ECM, ECCM, ARRETE[famille], competence): return DETOURNE/DETRUIT
  return LEAKER -> impact

# Piratage, par pas de combat
pression += intrusion_adverse
resistance = force_cyber_defense + firewall + bonus_protections_materielles
si pression > resistance: appliquer_effet(cible = matrice[niveau]); niveau += 1
perte_drones = Σ perte[mission_drone] si liaisons non protegees

# Ordres en pause tactique (jamais d'ordre instantané)
ORDRE(pupitre, cle, valeur, t_app):
  delai = delai_base(pupitre) × (1 + stress(operateur)) × (1000 - etat_module)/1000
  si t_app < t + delai: REFUSE
  sinon: file[pupitre].enfiler((t_app, cle, valeur))

# Efficacite d'un vivant
efficacite = competence × min(sante, fatigue, besoins, moral)
```

## 18. Propositions d'extension du noyau (à discuter)

1. **Brique `combat/pas_tactique`** : état (t, pause, file d'ordres) avec autorité unique sur le temps de combat ; fréquence de calcul déclarée, distincte de l'affichage.
2. **Brique `combat/signatures`** : modèle de canaux (thermique, radar, optique, émissions, sillage) avec modificateurs de peinture et modes (silence) ; persistance des mesures entre pas.
3. **Brique `combat/salve`** : assemblage de composants (corps/moteur/charge/nez), élan propre, guidage par canal, minuterie d'autodestruction, têtes multiples, passes.
4. **Brique `combat/defense_couchee`** : couches ordonnées avec seuils de saturation et coûts (munitions, énergie, chaleur, stocks).
5. **Brique `combat/intrusion`** : pression par pas, matrice de cibles graduées, contre-mesures, pots de miel, reprise humaine (part non piratable).
6. **Brique `combat/degats`** : effets par famille d'arme vers (coque, modules, électronique, vivants), dégâts annexes, relève de postes, persistance dans l'état réel de l'entité.
Chaque brique expose fonction + données + limites explicites, composable facultativement, sans GPU.
