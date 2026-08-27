"""Compose une page A4 de test d'impression : une photo réelle + une bande de contrôle.

POURQUOI PAS LA PHOTO SEULE
    Une photo dit si le rendu PLAÎT, elle ne dit pas POURQUOI il déplaît. Devant une image
    terne, on ne peut pas distinguer une encre faible d'un mauvais profil colorimétrique ou
    d'un mode brouillon — les trois donnent le même « bof ». La bande de contrôle ajoute des
    références dont la valeur est connue AVANT l'impression : des aplats purs, des dégradés
    réguliers, et surtout les deux noirs côte à côte.

    Le couple noir pigment / noir composite est le plus instructif : sur une imprimante à
    cartouches FINE, un noir qui tire au gris-bleu signe un pilote qui n'utilise pas le
    pigment. C'est invisible sur une photo, évident sur deux carrés adjacents.

    python composer_page_photo.py photo.jpg -o page.png [--dpi 300] [--paysage]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

A4_MM = (210.0, 297.0)
MARGE_MM = 8.0
BANDE_MM = 46.0          # hauteur réservée à la bande de contrôle


def mm2px(mm: float, dpi: int) -> int:
    return int(round(mm * dpi / 25.4))


def _police(dpi: int, taille_mm: float):
    px = max(8, mm2px(taille_mm, dpi))
    for nom in ("arial.ttf", "segoeui.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(nom, px)
        except OSError:
            continue
    return ImageFont.load_default()


def bande_controle(d: ImageDraw.ImageDraw, dpi: int, x: float, y: float, largeur: float) -> None:
    """Références à valeur connue, imprimées sur la même page que la photo — donc dans
    exactement les mêmes conditions (même passe, même papier, mêmes réglages)."""
    f = _police(dpi, 2.6)
    ft = _police(dpi, 2.0)

    # 1. Aplats purs : chaque encre seule, pour voir laquelle faiblit.
    d.text((mm2px(x, dpi), mm2px(y, dpi)), "APLATS PURS", font=f, fill=(0, 0, 0))
    y += 4.0
    cote = 14.0
    aplats = [((0, 174, 239), "C"), ((236, 0, 140), "M"), ((255, 241, 0), "J"),
              ((0, 0, 0), "K pigment"), ((35, 31, 32), "K composite")]
    for i, (couleur, nom) in enumerate(aplats):
        gx = x + i * (cote + 3.0)
        d.rectangle([mm2px(gx, dpi), mm2px(y, dpi),
                     mm2px(gx + cote, dpi), mm2px(y + cote, dpi)], fill=couleur)
        d.text((mm2px(gx, dpi), mm2px(y + cote + 0.8, dpi)), nom, font=ft, fill=(0, 0, 0))

    # 2. Dégradés : révèlent le banding, invisible sur un aplat.
    x2 = x + 5 * (cote + 3.0) + 6.0
    dispo = largeur - (x2 - x)
    if dispo > 20.0:
        d.text((mm2px(x2, dpi), mm2px(y - 4.0, dpi)), "DEGRADES (banding)", font=f, fill=(0, 0, 0))
        h = 4.5
        for j, base in enumerate([(0, 0, 0), (0, 174, 239), (236, 0, 140), (255, 241, 0)]):
            gy = y + j * (h + 1.0)
            n = mm2px(dispo, dpi)
            for k in range(n):
                t = k / max(1, n - 1)
                # Du blanc vers la couleur : c'est dans les tons clairs que le banding
                # et les buses paresseuses se voient en premier.
                c = tuple(int(255 + (base[i] - 255) * t) for i in range(3))
                gx = mm2px(x2, dpi) + k
                d.line([gx, mm2px(gy, dpi), gx, mm2px(gy + h, dpi)], fill=c)

    # 3. Texte fin en noir : le test le plus sévère pour l'alignement.
    y2 = y + cote + 5.0
    for i, taille in enumerate((1.6, 2.2, 3.0)):
        d.text((mm2px(x, dpi), mm2px(y2 + i * 4.5, dpi)),
               "Texte fin 0123456789 - bords nets, pas de dedoublement",
               font=_police(dpi, taille), fill=(0, 0, 0))


def composer(photo: Path, dpi: int = 300, paysage: bool = False) -> Image.Image:
    larg_mm, haut_mm = (A4_MM[1], A4_MM[0]) if paysage else A4_MM
    page = Image.new("RGB", (mm2px(larg_mm, dpi), mm2px(haut_mm, dpi)), "white")
    d = ImageDraw.Draw(page)

    zone_l = larg_mm - 2 * MARGE_MM
    zone_h = haut_mm - 2 * MARGE_MM - BANDE_MM

    img = Image.open(photo).convert("RGB")
    # On respecte le rapport d'origine : déformer une photo fausserait le jugement porté
    # sur elle, et c'est elle qu'on est venu regarder.
    ratio = min(mm2px(zone_l, dpi) / img.width, mm2px(zone_h, dpi) / img.height)
    taille = (max(1, int(img.width * ratio)), max(1, int(img.height * ratio)))
    img = img.resize(taille, Image.LANCZOS)
    ox = mm2px(MARGE_MM, dpi) + (mm2px(zone_l, dpi) - taille[0]) // 2
    oy = mm2px(MARGE_MM, dpi)
    page.paste(img, (ox, oy))

    y_bande = MARGE_MM + (oy + taille[1] - mm2px(MARGE_MM, dpi)) / (dpi / 25.4) + 5.0
    bande_controle(d, dpi, MARGE_MM, y_bande, zone_l)
    return page


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("photo")
    p.add_argument("-o", "--out", required=True)
    p.add_argument("--dpi", type=int, default=300)
    p.add_argument("--paysage", action="store_true")
    a = p.parse_args()

    src = Path(a.photo)
    if not src.exists():
        print(f"introuvable : {src}", file=sys.stderr)
        return 1
    page = composer(src, dpi=a.dpi, paysage=a.paysage)
    dest = Path(a.out)
    dest.parent.mkdir(parents=True, exist_ok=True)
    page.save(dest, dpi=(a.dpi, a.dpi))
    print(f"page ecrite : {dest} ({page.size[0]}x{page.size[1]} px a {a.dpi} dpi)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
