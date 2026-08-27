# stilhawt-printer — impression papier : chaîne de sortie, maintenance, métrologie

> Créé le 2026-08-27.
>
> Ce fichier décrit les règles de travail du projet. Il est destiné autant aux contributeurs
> humains qu'aux assistants de code. Le « pourquoi » de chaque règle est un incident réel,
> pas une préférence de style : c'est ce qui empêche de la désactiver au premier faux positif.

## Ce que ce projet a compris, et qui vaut d'être retenu

Une imprimante jugée morte fonctionnait parfaitement. Le propriétaire s'apprêtait à en
racheter une. Trois faits, découverts dans cet ordre, ont retourné le diagnostic :

1. **Les motifs de test internes de la machine étaient impeccables** — buses saines, encre
   pleine — pendant que chaque impression réelle sortait dédoublée et délavée.
2. **Les files d'impression Windows servaient un pilote générique** (`Microsoft IPP Class
   Driver`), qui imprime sans la colorimétrie du constructeur ni le noir pigment. Aucun
   message, nulle part, ne le signalait. Windows l'avait installé tout seul.
3. **La tête d'impression était désalignée** — et elle avait toutes les raisons de l'être :
   sur cette gamme, la tête est **intégrée à la cartouche**. Changer une cartouche, c'est
   installer une tête neuve. Le constructeur demande un alignement après chaque
   remplacement ; personne ne le fait jamais.

Le fil commun : **une dégradation silencieuse**. Pas d'erreur, pas de log, pas de crash.
Juste un résultat médiocre et une cause invisible. C'est ce mode de panne que ce projet
outille — et c'est pourquoi il tient en un DSL et un gate plutôt qu'en une collection de
scripts.

Détail supplémentaire qui explique la durée du mystère : les motifs internes s'impriment en
**passage unidirectionnel**, insensible à un défaut d'alignement bidirectionnel. La machine
se déclarait donc saine à ses propres tests tout en ratant chaque vraie impression, depuis
n'importe quel poste — d'où le même symptôme sur un second ordinateur.

## Structure

```
stilhawt-printer/
├── printers.dsl.yaml   ← état attendu : machines, pilotes, coûts d'encre, invariants
├── printer_check.py    ← le gate : --check (réel vs déclaré), --list, --selftest
├── tools/
│   ├── print_align_chart.py     mire de contrôle avec étalon 50 mm (--selftest)
│   ├── print_actual_size.ps1    impression 1:1 stricte, sans « ajuster à la page »
│   ├── scan_wia.ps1             scan sans interface (WIA), résolution imposée
│   ├── analyse_alignement.py    lit un motif scanné, désigne le meilleur (--selftest)
│   ├── saisir_alignement.ps1    saisit les valeurs dans l'outil constructeur, avec relecture
│   └── composer_page_photo.py   page A4 photo + bande de contrôle mesurable
└── data/               ← gitignoré (scans ~100 Mo, tirages, images de test)
```

## Règles de travail sur ce projet

### 1. Le DSL décrit un état attendu, jamais un réglage mesuré

`printers.dsl.yaml` déclare quel pilote doit servir quelle machine, ce qu'une opération
coûte en encre, et la structure des passes d'alignement. Il ne contient **aucune valeur de
réglage de tête** : celles-ci se mesurent sur un motif, elles vieillissent avec la mécanique
et elles changent à chaque cartouche. Les figer dans le DSL serait mentir.

### 2. Rien ne consomme d'encre sans constat mesuré (`PRN-CST`)

Un nettoyage coûte de l'encre. Il a été déclenché une fois, dans la session fondatrice, sur
un diagnostic erroné : des motifs d'**alignement** pris pour des motifs de **buses**. Le
constat doit venir du motif prévu pour ça, jamais d'une ressemblance.

### 3. Toute saisie dans une interface constructeur est RELUE (`PRN-SAI`)

Ces formulaires sont dessinés par l'application et n'exposent aucun pattern UIA : impossible
d'écrire une valeur, on ne peut qu'incrémenter au clavier. Un cran manqué passe inaperçu et
dérègle la tête. `saisir_alignement.ps1` relit chaque champ après saisie et **échoue
bruyamment** plutôt que de laisser valider un formulaire douteux.

### 4. Le clic ne fait pas foi, le dialogue résultant fait foi

Les cartes de l'outil Canon sont dessinées maison : `AutomationElement.FromPoint` les
localise correctement, et pourtant un clic à cette position a ouvert autre chose. Protocole :
**cliquer, LIRE le dialogue obtenu, n'agir que s'il correspond**. C'est ce qui a évité
d'imprimer deux feuilles pour rien.

### 5. Une photo ne remplace pas un scan pour mesurer

Une photo ajoute perspective, flou de bougé et ombre portée — trois défauts étrangers au
document qui se confondent avec ce qu'on mesure. Pour tout jugement métrologique, on scanne.
Pour juger une **couleur**, en revanche, c'est l'œil humain qui tranche : le scanner a son
propre profil colorimétrique.

### 6. Une impression métrologique porte son étalon (`PRN-ETA`, `PRN-SCL`)

Les visionneuses appliquent un « ajuster à la page » de quelques pourcents sans rien
demander. Sans étalon imprimé sur la feuille, une réduction reste indétectable et toutes les
mesures qu'on en tire sont fausses en silence. Précédent maison : une mire ChArUco imprimée
à 22 mm pour 25 nominaux, soit 12 % d'erreur, découverte bien plus tard au réglet.

### 7. Un profil plat n'a pas de gagnant

`analyse_alignement.py` classe les motifs par la platitude de leur profil de densité. Un vrai
optimum se présente en **V**. Un **plateau** ou un **double creux** signifie que la mesure
n'a pas de signal : il faut le DIRE et saisir le neutre, pas rendre le minimum du bruit.
De même, un minimum atteint **au bord de la plage** signale que l'optimum est peut-être hors
de portée du réglage — donc un défaut mécanique que le logiciel ne rattrapera pas.

## Portée et sécurité (règle N°1 du workspace)

- `printer_check.py` est **en lecture seule** : il énumère des files et lit une clé de
  configuration. Il ne supprime aucune file, ne change aucun défaut, ne déclenche aucune
  maintenance. Constater et proposer ; décider appartient au propriétaire du poste.
- Les outils qui agissent (impression, saisie) le font sur une cible **nommée
  explicitement**, jamais sur « l'imprimante par défaut » — qui, justement, bouge toute
  seule (`PRN-DEF`).
- Aucun accès réseau hors le Remote UI de la machine déclarée, en lecture.

## Équivalent manuel

Tout ce que fait ce projet est réalisable à la main : imprimer un motif de vérification des
buses, l'examiner, lancer un alignement manuel, choisir les motifs à l'œil, saisir les
valeurs. L'outillage apporte la **mesure** (au lieu d'un jugement visuel non reproductible)
et la **relecture** (au lieu d'une saisie non vérifiée) — pas un pouvoir que l'humain
n'aurait pas.

## Dépendances externes au dépôt

`tools/saisir_alignement.ps1` appelle deux utilitaires de clic et de mise au premier plan
(`os_click.py`, `os_focus.py`) qui ne sont pas fournis ici : la saisie automatique dans
l'outil du constructeur est un confort, pas le cœur. **Sans eux, tout le reste fonctionne** —
`align.py` rend les valeurs, il ne reste qu'à les saisir à la main, ce qui prend trente
secondes et reste l'usage recommandé pour une première fois.
