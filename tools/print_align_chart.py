"""Mire de contrôle d'alignement / buses pour imprimante jet d'encre — poste local.

Pourquoi ce script plutôt que la mire du constructeur : la mire Canon demande à l'humain de
choisir « le motif le moins strié », jugement subjectif et non mesurable. Celle-ci porte un
ÉTALON DIMENSIONNEL (carré 50 mm) et une réglette graduée : une simple photo suffit alors à
MESURER le décalage en millimètres au lieu de l'estimer, y compris par un tiers qui n'a pas
la feuille sous les yeux.

Ce que chaque bloc décide :
  A. étalon + réglette ......... calibre la photo (px/mm) — sans lui aucune mesure n'est valide
  B. croix de repérage ......... décalage noir vs couleur, offsets connus de -0.4 à +0.4 mm
  C. peigne de buses ........... buse morte ou déviée : une ligne manquante = un canal bouché
  D. noir pigment vs composite . distingue un vrai désalignement d'un noir composite mal dosé
  E. traits fins bidirectionnels dédoublement = tête désalignée en X

Périmètre : LOCAL, génère un fichier image. N'imprime rien, ne pilote aucun périphérique.

  python print_align_chart.py                      # -> data/mire_alignement.png (A4 300 dpi)
  python print_align_chart.py --dpi 600 --out x.png
  python print_align_chart.py --selftest
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

A4_MM = (210.0, 297.0)
MARGE_MM = 10.0

NOIR = (0, 0, 0)
CYAN = (0, 174, 239)
MAGENTA = (236, 0, 140)
JAUNE = (255, 241, 0)
GRIS = (128, 128, 128)

# Décalages testés par les croix couleur, en mm. Celui qui coïncide avec le noir donne
# directement l'erreur d'alignement (signe inclus).
OFFSETS_MM = [-0.4, -0.3, -0.2, -0.1, 0.0, 0.1, 0.2, 0.3, 0.4]


def mm2px(mm: float, dpi: int) -> int:
    """Millimètres -> pixels. Unique conversion du script : tout le reste raisonne en mm."""
    return int(round(mm * dpi / 25.4))


def _police(dpi: int, taille_mm: float) -> ImageFont.ImageFont:
    px = max(8, mm2px(taille_mm, dpi))
    for nom in ("arial.ttf", "segoeui.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(nom, px)
        except OSError:
            continue
    return ImageFont.load_default()


def _bloc_etalon(d: ImageDraw.ImageDraw, dpi: int, x: float, y: float) -> float:
    """Carré de 50 mm + réglette au mm. C'est la référence qui rend la photo mesurable."""
    f = _police(dpi, 3.0)
    d.text((mm2px(x, dpi), mm2px(y, dpi)), "A - ETALON : ce carre fait EXACTEMENT 50 mm de cote",
           font=f, fill=NOIR)
    y += 5.0
    cote = 50.0
    d.rectangle([mm2px(x, dpi), mm2px(y, dpi), mm2px(x + cote, dpi), mm2px(y + cote, dpi)],
                outline=NOIR, width=max(1, mm2px(0.3, dpi)))
    # Réglette au mm sur le bord bas du carré, graduée tous les 5 mm.
    for i in range(0, 51):
        h = 3.0 if i % 10 == 0 else (2.0 if i % 5 == 0 else 1.0)
        gx = x + i
        d.line([mm2px(gx, dpi), mm2px(y + cote, dpi),
                mm2px(gx, dpi), mm2px(y + cote + h, dpi)], fill=NOIR, width=1)
        if i % 10 == 0:
            d.text((mm2px(gx, dpi), mm2px(y + cote + h + 0.5, dpi)), str(i), font=f, fill=NOIR)
    return y + cote + 10.0


def _croix(d: ImageDraw.ImageDraw, dpi: int, cx: float, cy: float, bras: float,
           couleur, epaisseur_mm: float) -> None:
    w = max(1, mm2px(epaisseur_mm, dpi))
    d.line([mm2px(cx - bras, dpi), mm2px(cy, dpi), mm2px(cx + bras, dpi), mm2px(cy, dpi)],
           fill=couleur, width=w)
    d.line([mm2px(cx, dpi), mm2px(cy - bras, dpi), mm2px(cx, dpi), mm2px(cy + bras, dpi)],
           fill=couleur, width=w)


def _bloc_croix(d: ImageDraw.ImageDraw, dpi: int, x: float, y: float) -> float:
    """Croix noires fixes, croix couleur décalées d'une valeur connue. La colonne où les deux
    coincident EST la mesure du désalignement — pas une appréciation."""
    f = _police(dpi, 3.0)
    ft = _police(dpi, 2.2)
    d.text((mm2px(x, dpi), mm2px(y, dpi)),
           "B - REPERAGE : colonne ou la croix couleur coincide avec la noire = decalage reel",
           font=f, fill=NOIR)
    # Les etiquettes d'offset ont leur propre bande : collees au titre elles devenaient
    # illisibles, et une etiquette mal lue fausse la mesure qu'elle est censee porter.
    y += 6.0
    for col, off in enumerate(OFFSETS_MM):
        d.text((mm2px(x + 8.0 + col * 20.0 + 2.0, dpi), mm2px(y, dpi)),
               f"{off:+.1f}", font=ft, fill=GRIS)
    y += 4.0
    pas = 20.0
    bras = 5.0
    for ligne, (couleur, nom) in enumerate(((CYAN, "C"), (MAGENTA, "M"), (JAUNE, "J"))):
        cy = y + ligne * (pas - 2.0) + bras
        d.text((mm2px(x, dpi), mm2px(cy - 2.0, dpi)), nom, font=f, fill=NOIR)
        for col, off in enumerate(OFFSETS_MM):
            cx = x + 8.0 + col * pas + bras
            _croix(d, dpi, cx, cy, bras, NOIR, 0.15)
            _croix(d, dpi, cx + off, cy, bras * 0.75, couleur, 0.15)
    return y + 3 * (pas - 2.0) + 4.0


def _bloc_buses(d: ImageDraw.ImageDraw, dpi: int, x: float, y: float) -> float:
    """Peigne fin par canal : une ligne absente ou pâle = buse bouchée, pas un désalignement."""
    f = _police(dpi, 3.0)
    d.text((mm2px(x, dpi), mm2px(y, dpi)),
           "C - BUSES : ligne manquante ou palie = buse bouchee (nettoyage, pas alignement)",
           font=f, fill=NOIR)
    y += 5.0
    # Espacement 1 mm, pas 0,5 : trop serre, les lignes fusionnent en aplat gris a l'impression
    # et une buse morte n'y laisse aucune trace visible — le test ne teste plus rien.
    for couleur, nom in ((NOIR, "K"), (CYAN, "C"), (MAGENTA, "M"), (JAUNE, "J")):
        d.text((mm2px(x, dpi), mm2px(y, dpi)), nom, font=f, fill=NOIR)
        for i in range(15):
            gy = y + i * 1.0
            d.line([mm2px(x + 8.0, dpi), mm2px(gy, dpi), mm2px(x + 120.0, dpi), mm2px(gy, dpi)],
                   fill=couleur, width=max(1, mm2px(0.12, dpi)))
        y += 16.5
    return y + 2.0


def _bloc_noirs(d: ImageDraw.ImageDraw, dpi: int, x: float, y: float) -> float:
    """Le noir d'une PIXMA a deux origines : pigment (texte) et composite CMY (photo). Un
    'noir decale' n'a pas la meme cause selon celui qui derape — d'ou ces deux aplats cote a cote."""
    f = _police(dpi, 3.0)
    ft = _police(dpi, 2.5)
    d.text((mm2px(x, dpi), mm2px(y, dpi)),
           "D - NOIRS : pigment (gauche) vs composite CMY (droite) - comparer densite et teinte",
           font=f, fill=NOIR)
    y += 5.0
    cote = 25.0
    d.rectangle([mm2px(x, dpi), mm2px(y, dpi), mm2px(x + cote, dpi), mm2px(y + cote, dpi)],
                fill=NOIR)
    d.text((mm2px(x, dpi), mm2px(y + cote + 1.0, dpi)), "K pur", font=ft, fill=NOIR)
    # Composite : superposition des trois primaires en aplat.
    x2 = x + cote + 10.0
    d.rectangle([mm2px(x2, dpi), mm2px(y, dpi), mm2px(x2 + cote, dpi), mm2px(y + cote, dpi)],
                fill=(35, 31, 32))
    d.text((mm2px(x2, dpi), mm2px(y + cote + 1.0, dpi)), "composite", font=ft, fill=NOIR)
    # Texte fin : c'est là que le desalignement se voit à l'oeil nu.
    x3 = x2 + cote + 12.0
    for i, taille in enumerate((1.8, 2.4, 3.2)):
        d.text((mm2px(x3, dpi), mm2px(y + i * 7.0, dpi)),
               "Texte fin 0123456789",
               font=_police(dpi, taille), fill=NOIR)
    return y + cote + 7.0


def _bloc_traits(d: ImageDraw.ImageDraw, dpi: int, x: float, y: float) -> float:
    """Traits verticaux fins : un dedoublement trahit un decalage aller/retour de la tete."""
    f = _police(dpi, 3.0)
    d.text((mm2px(x, dpi), mm2px(y, dpi)),
           "E - TRAITS FINS : un dedoublement = tete desalignee en X",
           font=f, fill=NOIR)
    y += 5.0
    for i in range(60):
        gx = x + i * 3.0
        if gx > A4_MM[0] - MARGE_MM - 2.0:
            break
        d.line([mm2px(gx, dpi), mm2px(y, dpi), mm2px(gx, dpi), mm2px(y + 15.0, dpi)],
               fill=NOIR, width=1)
    return y + 18.0


def _composer(d: ImageDraw.ImageDraw, dpi: int) -> float:
    """Empile les blocs et renvoie l'ordonnee atteinte (mm). Separee de `generer` pour que le
    selftest puisse verifier le debordement sans avoir a inspecter des pixels."""
    x = MARGE_MM
    y = MARGE_MM
    titre = _police(dpi, 4.5)
    d.text((mm2px(x, dpi), mm2px(y, dpi)),
           "MIRE DE CONTROLE - imprimer a 100%, SANS mise a l'echelle", font=titre, fill=NOIR)
    y += 8.0
    y = _bloc_etalon(d, dpi, x, y)
    y = _bloc_croix(d, dpi, x, y)
    y = _bloc_buses(d, dpi, x, y)
    y = _bloc_noirs(d, dpi, x, y)
    y = _bloc_traits(d, dpi, x, y)
    return y


def generer(dpi: int = 300) -> Image.Image:
    """Construit la mire complète. Retourne l'image, ne l'écrit pas : l'appelant décide."""
    img = Image.new("RGB", (mm2px(A4_MM[0], dpi), mm2px(A4_MM[1], dpi)), "white")
    _composer(ImageDraw.Draw(img), dpi)
    return img


def selftest() -> int:
    """Garde-fous minimaux : la geometrie doit etre exacte, sinon l'etalon ment et toute
    mesure faite sur la photo est fausse — c'est le seul risque reel de ce script."""
    echecs = []
    if mm2px(25.4, 300) != 300:
        echecs.append("mm2px : 25.4 mm a 300 dpi doit faire 300 px")
    if mm2px(50.0, 600) != 1181:
        echecs.append("mm2px : 50 mm a 600 dpi doit faire 1181 px")
    img = generer(dpi=150)
    if img.size != (mm2px(210.0, 150), mm2px(297.0, 150)):
        echecs.append(f"format A4 non respecte : {img.size}")
    # Un bloc qui deborde de la feuille est tronque a l'impression, donc absent du diagnostic
    # sans que rien ne le signale. C'est le defaut le plus couteux : il passe inapercu.
    fin = _composer(ImageDraw.Draw(Image.new("RGB", (10, 10))), 150)
    if fin > A4_MM[1] - MARGE_MM:
        echecs.append(f"debordement : dernier bloc a {fin:.1f} mm, limite {A4_MM[1] - MARGE_MM:.1f} mm")
    # must-fail : une conversion naive en pouces entiers doit etre rejetee.
    if mm2px(1.0, 300) == 300:
        echecs.append("must-fail : 1 mm ne peut pas valoir 300 px")
    for e in echecs:
        print(f"ECHEC : {e}")
    print(f"selftest : {'OK' if not echecs else str(len(echecs)) + ' echec(s)'}")
    return 1 if echecs else 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--dpi", type=int, default=300)
    p.add_argument("--out", default=None, help="chemin de sortie (defaut : data/mire_alignement.png)")
    p.add_argument("--selftest", action="store_true")
    a = p.parse_args()

    if a.selftest:
        return selftest()

    dest = Path(a.out) if a.out else Path(__file__).resolve().parents[1] / "data" / "mire_alignement.png"
    dest.parent.mkdir(parents=True, exist_ok=True)
    img = generer(dpi=a.dpi)
    img.save(dest, dpi=(a.dpi, a.dpi))
    print(f"mire ecrite : {dest} ({img.size[0]}x{img.size[1]} px a {a.dpi} dpi)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
