# À faire

## README — resserrer et désincarner (demandé le 28/08/2026)

Le README actuel est **trop long pour GitHub** et **sonne « écrit par une IA »**.

Ce qu'il faut corriger :

- **Longueur** : un README de dépôt se lit en trente secondes. Le nôtre déroule trois sections
  d'usage, un historique, un tableau avant/après et une installation. La moitié doit partir
  ailleurs (`CLAUDE.md` ou une page de doc), et le reste tenir en un écran.
- **Registre** : supprimer les tournures qui trahissent la génération automatique — antithèses
  « ce n'est pas X, c'est Y », énumérations de trois, emphase permanente, transitions
  explicatives. Écrire directement l'affirmation.
- **Vocabulaire** : bannir le familier. « tout pourri » (repris d'une conversation) n'a rien à
  faire dans un dépôt public. Décrire le symptôme : *texte dédoublé, couleurs délavées*.
- **Garder** : les trois usages avec leur commande et leur sortie réelle, la mesure finale
  (0,001 mm de décalage médian), l'installation. Ce sont les faits.

## Mesure — portage JavaScript : RÉSOLU le 28/08/2026

Les deux lectures concordent désormais à l'identique sur la même image :

```
Python  A=+0 B=+2 C=+1 D=-5 E=-4 F=+3 G=+4 H=+3 I=-2 J=+5
JS      A=+0 B=+2 C=+1 D=-5 E=-4 F=+3 G=+4 H=+3 I=-2 J=+5   (146 ms)
```

**Ce qui a réellement coûté du temps n'était pas le code mais le cache.** `python -m
http.server` répond 304, le navigateur conserve l'ancien script, et l'instrumentation mesurait
une version périmée à chaque itération — donnant l'illusion d'un bug déjà corrigé. Les
fichiers sont maintenant versionnés dans la page (`align.js?v=…`), ce qui protège aussi les
visiteurs après une mise à jour.

Leçon à garder : **avant de diagnostiquer un écart entre deux implémentations, prouver qu'on
exécute bien le code qu'on vient d'écrire.**

## Alignement de la machine de référence

La valeur saisie pour la colonne **E** lors de la session fondatrice (**+5**) est probablement
fausse : deux de ses motifs étaient alors tronqués par la fragmentation, et son score est passé
de 0,69 à 27,2 après correction. La mesure corrigée donne **−4**. Refaire la première passe
d'alignement sur la machine de référence.
