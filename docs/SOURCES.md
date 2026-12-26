# Sources et périmètre des constats

**Consultation et rédaction : 26 décembre 2026, Europe/Paris.** Les documents du dépôt sont une proposition d’architecture. Les sources ci-dessous justifient des constats précis ; elles ne valident pas globalement la proposition et ne constituent pas une liste de dépendances installées.

## Mandat et continuité

- Demande actuelle de Quentin : bibliothèque généraliste, quasi-absence de GPU sur Chromebook, familles indépendantes mais composables, temps commun, portabilité et publication dans GitHub.
- [35m — Organisation du développement des Germes, §13.2–13.3](https://app.notion.com/p/44070f92670b8163b401df1a775ce9c2) : décisions spatiales/temporelles et ratification d’un noyau indépendant destiné au remplacement progressif.
- [03 — Systèmes partagés et simulation mutualisable](https://app.notion.com/p/45170f92670b83ae9357010cf0131ecb) : contexte antérieur sur acteurs, installations, contrats, connaissance, événements et couches activées selon les jeux. Ce contexte ne constitue pas un cahier des charges imposant 2155 au nouveau noyau.

Les liens Notion peuvent demander l’accès à l’espace concerné. Les prescriptions techniques nécessaires à ce dépôt sont reproduites dans ses documents ; leur lecture n’exige pas l’accès à ces pages privées.

## Projets sources

- [Le Vaisseau, instantané 8482578b7baf291b1247cd67233edb53a3134557](https://github.com/ThomasValbret/Le-vaisseau/tree/8482578b7baf291b1247cd67233edb53a3134557).
- [Le Germe, instantané 7a3f1bd412a78ef41dc025dc24463bf0b5d4be24](https://github.com/ThomasValbret/LeGerme/tree/7a3f1bd412a78ef41dc025dc24463bf0b5d4be24).
- [Réemploi et migration](REEMPLOI_ET_MIGRATION.md) : chemins exacts, responsabilités candidates, limites de l’inspection et tests historiques.

Aucun code de ces projets n’a été copié dans cette livraison documentaire. Leur présence comme source n’établit pas à elle seule une licence de redistribution ou une compatibilité générale. Les preuves historiques restent attachées aux versions citées.

## Références techniques primaires

| Référence | Ce qu’elle étaye | Ce qu’elle n’impose pas |
| --- | --- | --- |
| [SimPy — Time and Scheduling](https://simpy.readthedocs.io/en/latest/topical_guides/time_and_scheduling.html) | Ordre explicite des événements de même date et représentation du temps | Choix de SimPy ou de ses données internes |
| [FMI 3.0.2](https://fmi-standard.org/docs/3.0.2/) | Distinction interfaces, capacités, horloges et cosimulation | Adoption de FMI, de son XML ou d’un environnement industriel |
| [Glenn Fiedler — Fix Your Timestep!](https://gafferongames.com/post/fix_your_timestep/) | Séparation du pas physique et du rendu, interpolation et coût du rattrapage | Pas universel ou précision garantie d’un nouveau solveur |
| [Box2D — Simulation](https://box2d.org/documentation/md_simulation.html) | Distinction corps/formes/contacts/événements et sous-pas | Choix de Box2D, qui est 2D, comme moteur 3D |
| [Nim — Compiler User Guide](https://nim-lang.org/docs/nimc.html) et [FFI](https://nim-lang.org/docs/manual.html#foreign-function-interface) | Voie native via C et interface interlangages | Performance sur Chromebook ou ABI déjà stabilisée |
| [Python — ctypes](https://docs.python.org/3/library/ctypes.html) | Possibilité d’appeler des bibliothèques partagées | Choix définitif de la liaison native |
| [RFC 8259 — JSON](https://www.rfc-editor.org/rfc/rfc8259.html) et [Python — JSON](https://docs.python.org/3/library/json.html#standard-compliance-and-interoperability) | Limites d’interopérabilité numérique et besoin d’un profil strict | Format définitif de toutes les données denses |
| [SQLite — Transactions](https://www.sqlite.org/transactional.html) et [format portable](https://www.sqlite.org/onefile.html) | Transactions et portabilité du stockage | Atomicité automatique de mutations en mémoire ou de services distribués |
| [Qt — QRasterWindow](https://doc.qt.io/qt-6/qrasterwindow.html) | Existence d’un chemin de dessin raster sur CPU | Disponibilité de paquets PySide ARM64 précis ou cadence garantie |
| [Python — perf_counter_ns](https://docs.python.org/3/library/time.html#time.perf_counter_ns) | Mesure de durée d’exécution | Utilisation du temps réel comme autorité du monde |

Les recommandations propres au projet sont signalées comme propositions ou hypothèses. Les propriétés sociales, biologiques et économiques d’un profil de jeu ne sont pas présentées comme des lois empiriques universelles. Aucune campagne scientifique de calibration ni étude exhaustive de tous les moteurs n’a été conduite pour ce lot.
