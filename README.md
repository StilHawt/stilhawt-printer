# stilhawt-printer

Diagnostiquer et régler une imprimante jet d'encre par la mesure, sans jugement visuel.

Trois outils indépendants, en Python et PowerShell, sans dépendance à un service en ligne.

## Lire les motifs d'alignement

Les imprimantes demandent de désigner, parmi une trentaine de cases, celle « qui a le moins de
rayures ». Le choix porte sur des écarts de densité faibles, il n'est pas reproductible d'une
personne à l'autre, et une erreur dérègle la tête au lieu de la corriger.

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

Le critère est calculé : un motif sans rayure a un profil de densité plat, un motif rayé a un
profil ondulé. On classe par l'amplitude de l'ondulation. Aucun modèle, aucun appel réseau —
la même image rend toujours les mêmes valeurs.

L'outil **refuse de répondre** dans trois cas plutôt que d'inventer : profil plat (le réglage
n'a pas d'effet mesurable), minimum atteint au bord de la plage (l'optimum est peut-être hors
de portée), feuille non reconnue.

Une [page web](https://stilhawt.github.io/stilhawt-printer/) fait le même calcul dans le
navigateur, sans rien envoyer.

## Vérifier le pilote

Symptômes : couleurs délavées, noir tirant au gris-bleu, texte dédoublé — alors que les motifs
de test internes de la machine sortent corrects. Cause fréquente : Windows a installé un
pilote générique à la place de celui du constructeur.

```bash
python printer_check.py --check
```

```
[BLOQUANT] PRN-DRV — Canon TS7450i series
    constat     : pilote 'Microsoft IPP Class Driver' au lieu de 'Canon TS7450i series'
    conséquence : imprime sans la colorimétrie du constructeur ni le noir pigment
    remède      : installer le pilote constructeur de Canon TS7450i series

[AVERT] PRN-DUP — 3 files pour une seule machine
[AVERT] PRN-DEF — Windows gère l'imprimante par défaut : la correction sera annulée
```

Lecture seule : le programme constate, il ne modifie rien.

## Imprimer à l'échelle exacte

Les visionneuses appliquent un « ajuster à la page » de quelques pourcents sans le signaler,
ce qui invalide toute mire destinée à être mesurée.

```bash
python tools/print_align_chart.py           # mire portant un étalon de 50 mm
tools/print_actual_size.ps1 -Path mire.png  # impression 1:1
```

L'étalon imprimé permet de vérifier au réglet qu'aucune mise à l'échelle n'a eu lieu. Utile
au-delà de l'impression : gabarits, patrons, mires de calibration.

## Installation

```bash
git clone https://github.com/StilHawt/stilhawt-printer
cd stilhawt-printer
pip install pyyaml opencv-python numpy pillow
python align.py --selftest
```

Les scripts PowerShell (scan WIA, impression 1:1) sont propres à Windows. Le reste est
portable.

## Ajouter une imprimante

Une machine se déclare dans `printers.dsl.yaml` : structure des feuilles d'alignement, pilote
attendu, coût en encre des opérations de maintenance. Aucun code à écrire.

```bash
python align.py --decouvrir scan.png   # propose la déclaration d'une feuille inconnue
```

Le catalogue ne contient qu'un modèle, celui sur lequel l'outil a été écrit. Les contributions
sont bienvenues : une déclaration se relit en quinze lignes.

## Origine

Une imprimante jugée bonne à remplacer imprimait mal depuis deux ordinateurs, alors que ses
propres motifs de test sortaient corrects. Deux causes se cumulaient, sans qu'aucun message ne
les signale :

- un pilote générique installé par Windows, qui imprime sans la colorimétrie du constructeur
  ni le noir pigment ;
- une tête désalignée, la tête étant intégrée à la cartouche sur cette gamme : chaque
  remplacement installe une tête neuve, qu'il faut réaligner.

Les motifs de test internes s'impriment en passage unidirectionnel, insensible à un défaut
d'alignement bidirectionnel — la machine se déclarait donc saine tout en ratant chaque
impression réelle.

Après réglage, mesuré sur huit repères : décalage couleur/noir de **0,001 mm en médiane**,
0,037 mm au maximum. Un point à 600 dpi mesure 0,042 mm. La machine n'a pas été remplacée.

## Licence

MIT. Sans garantie : vérifiez le résultat sur un tirage avant d'en tirer des conclusions.
