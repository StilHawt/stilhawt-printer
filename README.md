# zara-printer

**Votre imprimante n'est peut-être pas en panne.**

Ce projet est né d'un dépannage : une imprimante jet d'encre imprimait « tout pourri »
depuis deux ordinateurs différents, alors que ses propres motifs de test internes sortaient
impeccables. Son propriétaire s'apprêtait à en racheter une.

Elle n'avait rien. Deux causes se cumulaient, toutes deux **silencieuses** :

- **Windows avait installé un pilote générique** à la place de celui du constructeur. Les
  pages sortent, rien n'échoue — mais sans la colorimétrie du fabricant ni le noir pigment.
  Résultat : couleurs délavées, noir qui tire au gris-bleu. Aucun message nulle part.
- **La tête d'impression était désalignée**, parce que sur beaucoup d'imprimantes la tête
  est *intégrée à la cartouche*. Changer une cartouche, c'est installer une tête neuve.
  Le constructeur demande un alignement après chaque remplacement ; presque personne ne le
  fait.

Et le détail qui faisait durer le mystère : les motifs de test internes s'impriment en
**passage unidirectionnel**, insensible à un défaut d'alignement bidirectionnel. La machine
se déclarait saine à ses propres tests tout en ratant chaque impression réelle.

## Ce que fait ce projet

Il rend ces dégradations **visibles** et **mesurables**.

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

Le gate compare l'état réel du poste à un **DSL** qui décrit l'état attendu. Chaque règle
porte son mode de panne : une règle dont on a oublié le motif finit désactivée au premier
faux positif.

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
