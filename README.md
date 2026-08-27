# stilhawt-printer

**Votre imprimante jet d'encre imprime mal ? Elle n'est peut-être pas en cause.**

Cet outil fait trois choses, chacune indépendante des autres :

### 1. Il lit les motifs d'alignement à votre place

Votre imprimante vous demande de choisir, sur une trentaine de cases, « celui qui a le moins
de rayures » ? Scannez la feuille, l'outil rend les valeurs à saisir.

```bash
python align.py --scanner
```

```
passe reconnue : 2

  K     -3   net
  L     +3   net
  M     +3   serré

à saisir :
  K=-3  L=+3  M=+3
```

Le calcul est **déterministe** : pas de modèle, pas de réseau, pas d'appel externe — des
projections sur les pixels. La même image rend toujours les mêmes valeurs, et n'importe qui
peut rejouer le calcul.

**Sans rien installer** : la [page web](https://stilhawt.github.io/stilhawt-printer/) fait la
même chose dans votre navigateur, et **votre image ne part nulle part**.

### 2. Il détecte le pilote défaillant que personne ne voit

Couleurs délavées, noir qui tire au gris-bleu, alors que les tests internes de la machine
sortent impeccables ? Le coupable est souvent un pilote générique installé par Windows.

```bash
python printer_check.py --check
```

```
[BLOQUANT] PRN-DRV — Canon TS7450i series
    constat     : pilote 'Microsoft IPP Class Driver' au lieu de 'Canon TS7450i series'
    conséquence : imprime sans la colorimétrie du constructeur ni le noir pigment —
                  couleurs délavées, noir gris-bleu, sans message
    remède      : installer le pilote constructeur de Canon TS7450i series

[AVERT] PRN-DUP — 3 files pour une seule machine
[AVERT] PRN-DEF — Windows gère l'imprimante par défaut : votre correction sera annulée
```

Lecture seule : il constate et propose, il ne touche à rien.

### 3. Il imprime des mires à l'échelle exacte

Les visionneuses appliquent un « ajuster à la page » de quelques pourcents **sans rien
demander**, ce qui ruine toute mire destinée à être mesurée.

```bash
python tools/print_align_chart.py          # mire avec étalon de 50 mm
tools/print_actual_size.ps1 -Path mire.png # impression 1:1 stricte
```

L'étalon imprimé permet de vérifier au réglet, après coup, qu'aucune mise à l'échelle n'a eu
lieu. Utile bien au-delà de l'impression : gabarits, patrons, mires de calibration.

---

## Pourquoi ça existe

Une imprimante jugée bonne à remplacer imprimait « tout pourri » depuis deux ordinateurs,
alors que ses propres motifs de test sortaient parfaits. Elle n'avait rien. Deux causes
**silencieuses** se cumulaient :

- **Un pilote générique** installé par Windows à la place de celui du constructeur. Les pages
  sortent, rien n'échoue — mais sans la colorimétrie du fabricant ni le noir pigment. Aucun
  message, nulle part.
- **Une tête désalignée**, parce que sur beaucoup d'imprimantes la tête est *intégrée à la
  cartouche*. Changer une cartouche, c'est installer une tête neuve. Le constructeur demande
  un alignement après chaque remplacement ; presque personne ne le fait.

Et le détail qui faisait durer le mystère : les motifs de test internes s'impriment en
**passage unidirectionnel**, insensible à un défaut d'alignement bidirectionnel. La machine
se déclarait saine à ses propres tests tout en ratant chaque impression réelle.

Après réglage, sur le cas fondateur :

| Contrôle | Avant | Après |
|---|---|---|
| Pilote des files | générique sur 3 files | constructeur sur la file active |
| Texte imprimé | dédoublé | net |
| Décalage couleur/noir | non mesurable | **médiane 0,001 mm**, écart max 0,037 mm |

Pour référence : un point à 600 dpi mesure 0,042 mm. L'imprimante n'a pas été remplacée.

## Installation

```bash
git clone https://github.com/StilHawt/stilhawt-printer
cd stilhawt-printer
pip install pyyaml opencv-python numpy pillow
python align.py --selftest      # vérifie que tout fonctionne
```

Les scripts PowerShell (scan, impression 1:1) utilisent WIA et System.Drawing, fournis avec
Windows. Le reste fonctionne partout.

## Mesurer au lieu de juger à l'œil

L'alignement manuel d'une tête d'impression demande de choisir, sur une dizaine de colonnes
de onze motifs, « celui qui a le moins de rayures ». C'est un jugement visuel sur des écarts
faibles, non reproductible — et **une erreur dégrade la tête au lieu de la corriger**.

Ici, le même critère est calculé : un motif sans rayure a un profil de densité **plat**, un
motif rayé a un profil ondulé. On classe par l'amplitude de cette ondulation.

```bash
python tools/analyse_alignement.py motif_scanne.png --tailles 11,11,11 --debug
```

```
col  axe  n   choix   score    2e    score 2e  ecart
K    x    11  -3      3.69     -2    4.04      0.35
L    x    11  +3      3.29     +2    5.49      2.20
M    x    11  +3      3.17     +2    4.14      0.97
```

L'outil **refuse de conclure** plutôt que de deviner :

- une colonne dont le compte de motifs ne correspond pas à l'attendu est **rejetée** (la
  valeur se déduit du rang : une colonne amputée décale tout en silence) ;
- un profil **plat** ou à **double creux** est signalé comme sans signal — on saisit alors
  le neutre au lieu de retenir le minimum du bruit ;
- un minimum **au bord de la plage** est signalé : l'optimum est peut-être hors de portée du
  réglage, donc mécanique.

## L'étalon, ou pourquoi vos mires mentent peut-être

Les visionneuses appliquent un « ajuster à la page » de quelques pourcents **sans rien
demander**. Sur une mire, cela détruit précisément ce qu'elle sert à établir.

`tools/print_align_chart.py` génère une mire qui porte un **carré de 50 mm** : un réglet
suffit à détecter après coup toute mise à l'échelle. Et `tools/print_actual_size.ps1`
imprime à taille physique stricte, sans passer par une visionneuse.

Mesuré sur le cas réel après impression et scan : **50,50 mm**, soit +1,0 % — la précision
normale d'une chaîne grand public, et sans commune mesure avec les −12 % d'un « ajuster à la
page ».

## Résultat sur le cas fondateur

| Contrôle | Avant | Après |
|---|---|---|
| Pilote des files | générique sur 3 files | constructeur sur la file active |
| Texte imprimé | dédoublé | net |
| Décalage couleur/noir | non mesurable (photo) | **médiane +0,001 mm**, max 0,037 mm |

Pour référence : un point à 600 dpi mesure 0,042 mm, et l'œil nu distingue environ 0,1 mm.
L'imprimante n'a pas été remplacée.

## Limites connues

Elles sont mesurées, pas supposées.

- **Résolution.** En dessous de **200 dpi** (soit environ 1650 px de large pour une A4
  entière), l'outil refuse de répondre : le bruit d'échantillonnage y dépasse le relief
  qu'on mesure, et le verdict changerait d'un fichier à l'autre. Une photo de téléphone
  récente est très au-dessus ; le refus n'attrape que les images réduites ou trop compressées.
- **Colonnes à faible relief.** Sur une colonne où le réglage n'a presque pas d'effet, le
  choix peut varier **d'un cran** selon la résolution du scan — constaté entre 290 et
  600 dpi sur une colonne. L'outil signale ces cas (`signal faible`, `sans signal`), et la
  conséquence pratique est nulle par construction : si le relief est ténu, le réglage l'est
  aussi. Pour une référence stable, scannez à 600 dpi.
- **Un seul modèle éprouvé.** Le catalogue ne contient que la machine sur laquelle l'outil
  est né. Les quatre géométries supplémentaires validées par les selftests sont
  **synthétiques** : elles couvrent ce qui casse d'ordinaire en changeant de modèle (nombre
  de colonnes, nombre de motifs, plages inégales, axe de lecture), pas le bruit réel d'une
  autre imprimante. Votre contribution vaut mieux que notre simulation.
- **L'axe de lecture ne se déduit pas de l'image.** « Le moins de rayures verticales » ou
  « le moins de bandes horizontales » est écrit dans le dialogue du constructeur, pas dans la
  feuille. Le mode découverte le suggère et le marque à confirmer.
- **Le vérificateur de pilote n'inspecte les files que sous Windows.** Le reste — DSL,
  lecture des motifs, selftests — fonctionne partout.

## Outils

| Outil | Rôle |
|---|---|
| `printer_check.py` | gate : compare le poste au DSL (`--check`, `--list`, `--selftest`) |
| `tools/print_align_chart.py` | génère une mire de contrôle avec étalon dimensionnel |
| `tools/print_actual_size.ps1` | imprime à l'échelle 1:1 stricte |
| `tools/scan_wia.ps1` | scanne sans interface graphique, à résolution imposée |
| `tools/analyse_alignement.py` | lit un motif scanné et désigne le meilleur, ou refuse |
| `tools/saisir_alignement.ps1` | saisit dans l'outil constructeur **et relit chaque champ** |
| `tools/composer_page_photo.py` | page A4 : photo + bande de contrôle mesurable |

Chaque outil qui décide embarque `--selftest`, avec des cas qui **doivent échouer** : un
contrôle qui ne sait pas échouer ne prouve rien. Ces dents ont déjà mordu — le selftest du
gate a rattrapé une inversion de logique qui faisait afficher « conforme » sur un poste
dégradé, le pire défaut possible pour un contrôle puisqu'il rassure.

## Portée

- Le gate est **en lecture seule**. Il constate et propose ; il ne modifie pas la
  configuration d'impression, qui appartient au propriétaire du poste.
- Les outils qui agissent visent une imprimante **nommée explicitement**, jamais « celle par
  défaut » — qui bouge toute seule sous Windows.
- Tout ce qui est automatisé ici est réalisable à la main. L'outillage apporte la mesure et
  la vérification, pas un pouvoir supplémentaire.

## État

Éprouvé sur **Canon PIXMA TS7450i** sous Windows 11. Le DSL est conçu pour accueillir
d'autres machines : ajouter une entrée `machines:` suffit, sans toucher au code. Les
invariants et la lecture des motifs ne dépendent d'aucun modèle particulier.

Le gate n'inspecte les files que sous Windows ; le DSL, l'analyse des motifs et les
selftests fonctionnent partout.

## Prérequis

Python 3.11+, `pyyaml`, `opencv-python`, `numpy`, `pillow`. Les scripts PowerShell utilisent
WIA et System.Drawing, fournis avec Windows.
