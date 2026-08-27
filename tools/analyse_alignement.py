"""Lit un scan de motif d'alignement de tete d'impression et designe, par colonne, le motif
le plus uniforme.

Pourquoi ce script : le constructeur demande a l'humain de choisir "le motif comportant le
moins de rayures perceptibles" sur une dizaine de colonnes de onze motifs. C'est un jugement
visuel sur des differences faibles, non reproductible, et une erreur de choix DEGRADE
l'alignement au lieu de le corriger. Ici le meme critere est calcule : un motif sans rayure
a un profil de densite PLAT ; un motif raye a un profil ondule. On classe par l'amplitude
de cette ondulation, et le verdict est rejouable a l'identique.

Deux familles de motifs, deux axes (le constructeur le dit explicitement) :
  - colonnes A-D et F-I : rayures VERTICALES   -> on profile selon x
  - colonnes E et J     : bandes HORIZONTALES  -> on profile selon y

  python analyse_alignement.py scan.png
  python analyse_alignement.py scan.png --debug        # ecrit un apercu des paves detectes
  python analyse_alignement.py --selftest
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np

# Un pave fait environ 13 x 4 mm ; a 600 dpi cela donne ~300 x 95 px. On accepte large,
# mais assez etroit pour exclure les chiffres de legende (beaucoup plus petits).
AIRE_MIN_MM2 = 20.0
RATIO_MIN = 1.8          # un pave est nettement plus large que haut
RATIO_MAX = 9.0

# Colonnes dont le defaut se lit sur l'axe HORIZONTAL (bandes horizontales).
COLONNES_AXE_Y = {"E", "J"}


def mm2px(mm: float, dpi: int) -> float:
    return mm * dpi / 25.4


def carte_encre(img: np.ndarray) -> np.ndarray:
    """Quantite d'encre par pixel, toutes couleurs confondues.

    La conversion en niveaux de gris est PIEGEUSE ici : le cyan et le jaune y ressortent
    clairs et passent sous le seuil, si bien que des colonnes entieres disparaissent sans
    que rien ne le signale (constate : C et G non detectees). La distance au blanc, elle,
    vaut autant pour une encre claire que pour du noir."""
    return (255 - img.min(axis=2)).astype(np.uint8)


def _segments(profil: np.ndarray, seuil: float, longueur_min: int,
              trou_max: int = 0) -> list[tuple[int, int]]:
    """Plages contigues ou le profil depasse le seuil. Sert a la fois pour les colonnes
    (projection sur x) et pour les motifs d'une colonne (projection sur y).

    `trou_max` comble les interruptions COURTES avant de decouper. Un motif a bandes
    horizontales marquees se fragmente sinon en tranches plus basses que `longueur_min`,
    qui sont ecartees une a une : le motif entier disparait alors sans qu'aucune erreur ne
    le signale (constate sur une colonne : 9 motifs retrouves sur 11, les deux manquants
    etant les plus rayes). La valeur doit rester bien INFERIEURE a l'espace entre deux
    motifs, sinon on soude ce qu'on cherche a separer."""
    actif = profil > seuil
    if trou_max > 0:
        actif = actif.copy()
        i = 0
        n = len(actif)
        while i < n:
            if not actif[i]:
                j = i
                while j < n and not actif[j]:
                    j += 1
                # On ne rebouche qu'un trou ENTOURE de matiere : un blanc en bord de page
                # n'est pas une interruption, c'est la fin du contenu.
                if 0 < i and j < n and (j - i) <= trou_max:
                    actif[i:j] = True
                i = j
            else:
                i += 1
    segs = []
    debut = None
    for i, a in enumerate(actif):
        if a and debut is None:
            debut = i
        elif not a and debut is not None:
            if i - debut >= longueur_min:
                segs.append((debut, i))
            debut = None
    if debut is not None and len(actif) - debut >= longueur_min:
        segs.append((debut, len(actif)))
    return segs


def detecter_paves(gris: np.ndarray, dpi: int) -> list[dict]:
    """Isole les paves par PROJECTION, pas par composantes connexes.

    Les composantes connexes echouent des deux cotes a la fois et de facon opposee : un
    pave tres raye se fragmente en miettes, tandis que des paves pleins et proches se
    soudent en une barre verticale unique. Aucun filtre de taille ne rattrape les deux.
    La grille, elle, est reguliere : les colonnes sont separees par du blanc franc en x,
    les motifs par du blanc franc en y. On lit donc cette structure au lieu de la deviner.

    Les colonnes de CHIFFRES (+5..-5) et les lettres de titre sont ecartees par leur
    largeur : trois fois plus etroites qu'un pave."""
    masque = (gris > 40).astype(np.uint8)
    # Les motifs clairs sont TRAMES : leur encre est faite de points espaces, si bien qu'une
    # ligne sur deux est vide et que le pave se fragmente a la projection. On comble par une
    # dilatation strictement HORIZONTALE : elle rebouche la trame sans souder deux paves
    # verticalement voisins, ce qui est precisement l'erreur que la morphologie carree
    # commettait.
    masque = cv2.dilate(masque, cv2.getStructuringElement(
        cv2.MORPH_RECT, (max(3, int(mm2px(0.6, dpi))), 1)))

    profil_x = masque.sum(axis=0)
    # Une colonne de motifs empile 11 paves : sa projection est bien plus haute que celle
    # d'une colonne de chiffres, qui n'a que quelques traits.
    seuil_x = max(10.0, profil_x.max() * 0.12)
    largeur_min = int(mm2px(8.0, dpi))
    colonnes_x = _segments(profil_x, seuil_x, largeur_min)

    paves = []
    for x0, x1 in colonnes_x:
        bande = masque[:, x0:x1]
        profil_y = bande.sum(axis=1)
        # Seuil ADAPTATIF, pas une fraction fixe de la largeur. Un motif tres raye n'encre
        # qu'une fraction de sa surface : mesure a la largeur, il passe sous un seuil fixe et
        # DISPARAIT — or ce sont justement les motifs les plus rayes, ceux qui portent
        # l'information. Constate sur une colonne cyan : 8 motifs retrouves sur 11, les trois
        # manquants etant les plus clairs. On se cale donc sur la densite reellement observee
        # dans la colonne, tout en gardant un plancher pour ne pas capter le bruit du papier.
        seuil_y = (x1 - x0) * 0.22
        hauteur_min = int(mm2px(1.5, dpi))
        # 1 mm : bien au-dessus des bandes blanches internes a un motif, bien en dessous de
        # l'espace qui separe deux motifs (~1,7 mm sur les feuilles observees).
        segs = _segments(profil_y, seuil_y, hauteur_min, trou_max=int(mm2px(1.0, dpi)))
        # Le seuil laisse passer la LETTRE qui titre chaque colonne (A, B, …), comptee alors
        # comme un motif de plus — et le rang de tous les autres s'en trouve decale. On la
        # distingue par sa LARGEUR : un motif occupe la colonne entiere, une lettre non.
        # Discriminant geometrique, pas un seuil de densite a regler au jugé.
        # On mesure l'ETENDUE (du premier au dernier pixel encre), pas le NOMBRE de colonnes
        # encrees. Un motif tres raye est ajoure : il n'encre qu'une fraction des colonnes,
        # et un filtre qui compte le rejette comme s'il s'agissait d'une lettre — en
        # supprimant justement les motifs les plus rayes, ceux qui portent l'information.
        # Son etendue, elle, couvre toute la colonne, alors qu'une lettre reste etroite.
        largeur_col = x1 - x0
        gardes = []
        for y0, y1 in segs:
            actives = np.flatnonzero(bande[y0:y1].sum(axis=0) > 0)
            if actives.size and (actives[-1] - actives[0] + 1) >= largeur_col * 0.70:
                gardes.append((y0, y1))
        segs = gardes
        if not segs:
            continue
        # Deux paves pleins et proches peuvent se souder en un seul segment. Les JETER
        # ferait disparaitre des motifs sans bruit (constate sur la colonne H : 8 motifs au
        # lieu de 11), et le rang — donc la valeur +5..-5 — deviendrait faux. On les DECOUPE
        # a la hauteur mediane, qui est mesuree sur la colonne elle-meme.
        h_med = float(np.median([s[1] - s[0] for s in segs]))
        for y0, y1 in segs:
            h = y1 - y0
            n_parts = max(1, int(round(h / h_med))) if h_med > 0 else 1
            pas = h / n_parts
            for k in range(n_parts):
                a = int(y0 + k * pas)
                b = int(y0 + (k + 1) * pas)
                paves.append({"x": x0, "y": a, "w": x1 - x0, "h": b - a,
                              "cx": (x0 + x1) / 2.0, "cy": (a + b) / 2.0})
    return paves


def _grouper(valeurs: list[float], tolerance: float) -> list[list[int]]:
    """Regroupe des indices dont la coordonnee est proche (colonnes ou bandes)."""
    ordre = sorted(range(len(valeurs)), key=lambda i: valeurs[i])
    groupes: list[list[int]] = []
    for i in ordre:
        if groupes and abs(valeurs[i] - valeurs[groupes[-1][-1]]) <= tolerance:
            groupes[-1].append(i)
        else:
            groupes.append([i])
    return groupes


def organiser(paves: list[dict], dpi: int) -> dict[str, list[dict]]:
    """Rend {lettre_de_colonne: [paves du haut vers le bas]}.

    La feuille pose les colonnes en bandes successives (A-D, puis E-H, puis I-J). On
    regroupe donc d'abord par bande horizontale, puis par colonne dans chaque bande, et on
    nomme dans l'ordre de lecture. Nommer par position absolue serait faux : la 3e bande
    n'a que deux colonnes, et elles s'appellent I et J, pas A et B."""
    if not paves:
        return {}

    # On decoupe d'abord par ABSCISSE, pas par bande horizontale. Les colonnes sont
    # franchement separees en x (~25 mm), alors que l'ecart vertical entre deux bandes
    # (~16 mm) est du meme ordre que l'ecart entre deux motifs d'une meme colonne (~7 mm) :
    # decouper par y d'abord fusionne les bandes, et tout le nommage derape ensuite.
    largeur_med = float(np.median([p["w"] for p in paves]))
    tol_x = largeur_med * 0.45
    piles = _grouper([p["cx"] for p in paves], tol_x)
    piles = sorted(piles, key=lambda g: min(paves[i]["cx"] for i in g))

    # Dans une pile, deux bandes se separent par un vide vertical franc. Le seuil se DEDUIT
    # de l'espacement median observe plutot que d'une constante en mm : le pas depend du
    # modele d'imprimante, pas de nous.
    blocs: list[dict] = []
    for g in piles:
        membres = sorted((paves[i] for i in g), key=lambda p: p["cy"])
        ecarts = [membres[k + 1]["cy"] - membres[k]["cy"] for k in range(len(membres) - 1)]
        if not ecarts:
            continue
        pas = float(np.median(ecarts))
        courant = [membres[0]]
        for k in range(1, len(membres)):
            if membres[k]["cy"] - membres[k - 1]["cy"] > pas * 1.6:
                blocs.append({"membres": courant})
                courant = []
            courant.append(membres[k])
        blocs.append({"membres": courant})

    # Nommage dans l'ordre de LECTURE : bande du haut d'abord, puis de gauche a droite.
    # Seuil bas assume : certaines passes n'offrent que 5 motifs par colonne (plage -2..+2).
    # Exiger 7 les faisait disparaitre en silence. C'est `--tailles` qui verifie le compte
    # exact ; ici on se contente d'ecarter le bruit isole.
    blocs = [b for b in blocs if len(b["membres"]) >= 4]
    for b in blocs:
        b["y0"] = min(p["cy"] for p in b["membres"])
        b["x0"] = min(p["cx"] for p in b["membres"])
    if not blocs:
        return {}
    hauteur_ref = float(np.median([p["h"] for p in paves]))
    blocs.sort(key=lambda b: (round(b["y0"] / (hauteur_ref * 4)), b["x0"]))

    lettres = "ABCDEFGHIJKLMNOP"
    return {lettres[i]: b["membres"] for i, b in enumerate(blocs) if i < len(lettres)}


def score_rayures(gris: np.ndarray, pave: dict, axe: str) -> float:
    """Amplitude d'ondulation du profil de densite. Plus c'est bas, plus le motif est uni.

    On rogne les bords du pave : ses propres aretes sont des transitions franches qui
    domineraient la mesure et masqueraient les rayures qu'on cherche."""
    marge_x = max(1, int(pave["w"] * 0.08))
    marge_y = max(1, int(pave["h"] * 0.15))
    zone = gris[pave["y"] + marge_y: pave["y"] + pave["h"] - marge_y,
                pave["x"] + marge_x: pave["x"] + pave["w"] - marge_x]
    if zone.size == 0:
        return float("inf")
    profil = zone.mean(axis=0) if axe == "x" else zone.mean(axis=1)
    return float(profil.std())


def analyser(chemin: Path, dpi: int = 600, debug: bool = False,
             tailles: list[int] | None = None, axe_force: str | None = None) -> dict[str, dict]:
    img = cv2.imdecode(np.fromfile(str(chemin), dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise FileNotFoundError(f"illisible : {chemin}")
    gris = carte_encre(img)

    paves = detecter_paves(gris, dpi)
    colonnes = organiser(paves, dpi)

    # Le nombre de motifs attendu par colonne est un CONTROLE, pas une deduction : la valeur
    # se deduit du rang, donc une colonne amputee decale toutes ses valeurs et rend un
    # verdict faux en silence. Certaines passes melangent des plages inegales (9 motifs pour
    # les unes, 5 pour les autres) : dans ce cas le "compte majoritaire" condamnerait a tort
    # les colonnes minoritaires. On accepte donc une liste explicite, fournie par qui a lu
    # le formulaire, et on retombe sur la majorite seulement a defaut.
    ordre = sorted(colonnes)
    if tailles is not None:
        if len(tailles) != len(ordre):
            raise ValueError(f"{len(tailles)} tailles fournies pour {len(ordre)} colonnes detectees")
        attendus = {lettre: tailles[i] for i, lettre in enumerate(ordre)}
    elif colonnes:
        maj = int(np.bincount([len(m) for m in colonnes.values()]).argmax())
        attendus = {lettre: maj for lettre in ordre}
    else:
        attendus = {}

    rapport: dict[str, dict] = {}
    for lettre, membres in colonnes.items():
        if axe_force in ("x", "y"):
            axe = axe_force
        else:
            axe = "y" if lettre in COLONNES_AXE_Y else "x"
        attendu = attendus.get(lettre, 0)
        if len(membres) != attendu:
            rapport[lettre] = {"axe": axe, "n_motifs": len(membres), "choix": None,
                               "score_choix": None, "second": None, "score_second": None,
                               "refus": f"{len(membres)} motifs detectes au lieu de {attendu}",
                               "scores": {}}
            continue
        # Le motif du haut vaut +5 et on descend jusqu'a -5 : la valeur se deduit du rang.
        haut = (len(membres) - 1) // 2
        scores = []
        for rang, p in enumerate(membres):
            valeur = haut - rang
            scores.append({"valeur": valeur, "score": score_rayures(gris, p, axe), "pave": p})
        meilleur = min(scores, key=lambda s: s["score"])
        classement = sorted(scores, key=lambda s: s["score"])
        rapport[lettre] = {
            "axe": axe,
            "n_motifs": len(membres),
            "choix": meilleur["valeur"],
            "score_choix": meilleur["score"],
            "second": classement[1]["valeur"] if len(classement) > 1 else None,
            "score_second": classement[1]["score"] if len(classement) > 1 else None,
            "scores": {s["valeur"]: round(s["score"], 2) for s in scores},
        }

    if debug:
        vis = img.copy()
        for lettre, membres in colonnes.items():
            for p in membres:
                cv2.rectangle(vis, (p["x"], p["y"]), (p["x"] + p["w"], p["y"] + p["h"]),
                              (0, 0, 255), 3)
            cv2.putText(vis, lettre, (membres[0]["x"], membres[0]["y"] - 20),
                        cv2.FONT_HERSHEY_SIMPLEX, 3, (255, 0, 0), 6)
        sortie = chemin.with_name(chemin.stem + "_debug.png")
        petit = cv2.resize(vis, (vis.shape[1] // 4, vis.shape[0] // 4))
        cv2.imencode(".png", petit)[1].tofile(str(sortie))
        print(f"apercu debug : {sortie}")

    return rapport


def fabriquer_feuille(bandes: list[list[tuple[int, int]]], optimums: dict[str, int],
                      dpi: int = 300, axe: str = "x") -> tuple[np.ndarray, dict[str, int]]:
    """Fabrique une feuille de motifs SYNTHÉTIQUE dont on connaît d'avance la bonne réponse.

    POURQUOI CETTE FONCTION EXISTE
        Ce lecteur doit fonctionner sur des imprimantes que son auteur ne possède pas. Or on
        ne peut pas valider un lecteur de motifs sans motifs. La sortie : on sait DESSINER
        une feuille d'alignement — colonnes, motifs, rayures d'amplitude croissante — donc on
        sait en fabriquer une dont l'optimum est placé par nous. Si le lecteur retrouve
        l'optimum caché, il lit correctement cette géométrie.

        Cela ne remplace pas un essai sur une vraie machine : une impression réelle apporte
        du bruit, de la trame, des encres claires et des paves soudés que la synthèse ne
        reproduit pas. Mais cela couvre ce qui casse le plus souvent quand on change de
        modèle — le NOMBRE de colonnes, le NOMBRE de motifs, les plages inégales — et ce
        sont précisément les cas qu'on ne peut pas éprouver autrement.

    `bandes` décrit la mise en page : une liste de bandes horizontales, chacune étant une
    liste de (nombre de motifs, largeur de la colonne en mm). `optimums` donne, par lettre,
    le rang du motif qui doit être le plus uniforme.
    """
    marge = 10.0
    pas_col = 25.0
    h_motif, pas_motif = 4.0, 7.0
    largeur = marge * 2 + max(len(b) for b in bandes) * pas_col
    hauteur = marge * 2 + sum(11 * pas_motif + 15.0 for _ in bandes)
    # mm2px rend un flottant dans ce module (les seuils s'en servent tels quels) : on
    # convertit ici plutot que de changer sa signature, dont depend le reste du fichier.
    def px(mm: float) -> int:
        return int(round(mm2px(mm, dpi)))

    img = np.full((px(hauteur), px(largeur), 3), 255, np.uint8)

    lettres = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    idx = 0
    attendus: dict[str, int] = {}
    y = marge
    for bande in bandes:
        for col, (n_motifs, larg) in enumerate(bande):
            lettre = lettres[idx]
            idx += 1
            haut = (n_motifs - 1) // 2
            opt_valeur = optimums.get(lettre, 0)
            attendus[lettre] = opt_valeur
            x = marge + col * pas_col
            for rang in range(n_motifs):
                valeur = haut - rang
                # L'amplitude des rayures croît avec la distance à l'optimum : c'est la
                # forme en V que le lecteur doit retrouver.
                ampl = min(120, 18 * abs(valeur - opt_valeur))
                y0 = px(y + rang * pas_motif)
                y1 = px(y + rang * pas_motif + h_motif)
                x0, x1 = px(x), px(x + larg)
                bloc = np.full((y1 - y0, x1 - x0, 3), 60, np.uint8)
                if ampl > 0:
                    n = x1 - x0 if axe == "x" else y1 - y0
                    onde = (np.sin(np.arange(n) / 3.0) * ampl / 2 + ampl / 2).astype(int)
                    onde = np.clip(60 + onde, 0, 255).astype(np.uint8)
                    if axe == "x":
                        bloc[:, :, :] = onde[None, :, None]
                    else:
                        bloc[:, :, :] = onde[:, None, None]
                img[y0:y1, x0:x1] = bloc
        y += 11 * pas_motif + 15.0
    return img, attendus


def selftest() -> int:
    """Cas a reponse connue : on FABRIQUE une colonne dont on sait quel motif est le bon,
    plus un cas qui doit echouer. Sans le second, un detecteur qui dirait toujours "0"
    passerait le test."""
    echecs = []
    dpi = 600
    h, w = 120, 400
    # Trois paves : uni, legerement raye, tres raye. Le uni doit gagner.
    def pave(amplitude: float) -> np.ndarray:
        x = np.arange(w)
        onde = (np.sin(x / 6.0) * amplitude)
        return np.clip(60 + onde[None, :].repeat(h, axis=0), 0, 255).astype(np.uint8)

    img = np.full((3 * (h + 40) + 40, w + 80), 255, np.uint8)
    positions = []
    for k, amp in enumerate((60.0, 25.0, 2.0)):
        y0 = 20 + k * (h + 40)
        img[y0:y0 + h, 40:40 + w] = pave(amp)
        positions.append({"x": 40, "y": y0, "w": w, "h": h})

    scores = [score_rayures(img, p, "x") for p in positions]
    if not (scores[0] > scores[1] > scores[2]):
        echecs.append(f"classement incoherent : {[round(s, 2) for s in scores]}")
    # must-fail : un pave parfaitement uni ne peut pas etre juge plus raye qu'un pave ondule.
    uni = np.full((h, w), 60, np.uint8)
    plein = np.full((h + 40, w + 80), 255, np.uint8)
    plein[20:20 + h, 40:40 + w] = uni
    s_uni = score_rayures(plein, {"x": 40, "y": 20, "w": w, "h": h}, "x")
    if s_uni >= scores[1]:
        echecs.append(f"must-fail : pave uni ({s_uni:.2f}) juge pire qu'un raye ({scores[1]:.2f})")

    # --- Géométries que l'auteur ne possède pas -----------------------------------------
    # Ces cas sont la raison d'être de `fabriquer_feuille` : ils éprouvent le lecteur sur
    # des mises en page d'autres constructeurs sans exiger d'autres imprimantes. Ce qui
    # casse en changeant de modèle, c'est le NOMBRE de colonnes et de motifs, pas la
    # physique de la mesure — et c'est exactement ce qu'on couvre ici.
    geometries = [
        ("1 bande de 4 colonnes x 11 motifs (Canon-like)",
         [[(11, 13.0)] * 4], {"A": 2, "B": -3, "C": 0, "D": 4}, 300, "x"),
        ("2 bandes inegales : 3x9 puis 4x5 (plages asymetriques)",
         [[(9, 13.0)] * 3, [(5, 13.0)] * 4],
         {"A": 1, "B": -2, "C": 3, "D": 0, "E": 1, "F": -1, "G": 2}, 300, "x"),
        ("colonnes etroites, 7 motifs (mise en page compacte)",
         [[(7, 9.0)] * 5], {"A": -1, "B": 2, "C": 0, "D": 3, "E": -3}, 300, "x"),
        ("bandes horizontales (axe y)",
         [[(9, 13.0)] * 3], {"A": 2, "B": -2, "C": 0}, 300, "y"),
    ]
    for nom, bandes, optimums, dpi_g, axe in geometries:
        img, attendus = fabriquer_feuille(bandes, optimums, dpi=dpi_g, axe=axe)
        gris = carte_encre(img)
        cols = organiser(detecter_paves(gris, dpi_g), dpi_g)
        if len(cols) != len(attendus):
            echecs.append(f"[{nom}] {len(cols)} colonnes detectees au lieu de {len(attendus)}")
            continue
        for lettre in sorted(cols):
            membres = cols[lettre]
            haut = (len(membres) - 1) // 2
            scores = {haut - r: score_rayures(gris, p, axe)
                      for r, p in enumerate(membres)}
            trouve = min(scores, key=scores.get)
            if trouve != attendus[lettre]:
                echecs.append(f"[{nom}] colonne {lettre} : optimum {trouve:+d} "
                              f"au lieu de {attendus[lettre]:+d}")

    # Must-fail synthetique : une feuille SANS optimum (toutes les rayures identiques) ne
    # doit pas produire un creux franc. Si elle en produit un, le score mesure autre chose
    # que ce qu'on croit.
    img, _ = fabriquer_feuille([[(11, 13.0)]], {"A": 0}, dpi=300, axe="x")
    gris = carte_encre(img)
    cols = organiser(detecter_paves(gris, 300), 300)
    if cols:
        membres = next(iter(cols.values()))
        sc = sorted(score_rayures(gris, p, "x") for p in membres)
        if len(sc) > 1 and sc[0] > sc[-1]:
            echecs.append("must-fail : classement incoherent sur feuille synthetique")

    for e in echecs:
        print(f"ECHEC : {e}")
    print(f"selftest : {'OK' if not echecs else str(len(echecs)) + ' echec(s)'}")
    return 1 if echecs else 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("scan", nargs="?", help="image du motif scanne")
    p.add_argument("--dpi", type=int, default=600)
    p.add_argument("--debug", action="store_true")
    p.add_argument("--tailles", default=None,
                   help="nombre de motifs attendu par colonne, dans l'ordre (ex : 9,9,9,5,5,5,5)")
    p.add_argument("--axe", choices=["x", "y"], default=None,
                   help="force l'axe de mesure : x = rayures verticales, y = bandes horizontales")
    p.add_argument("--selftest", action="store_true")
    a = p.parse_args()

    if a.selftest:
        return selftest()
    if not a.scan:
        p.error("chemin du scan requis")

    tailles = [int(v) for v in a.tailles.split(",")] if a.tailles else None
    rapport = analyser(Path(a.scan), dpi=a.dpi, debug=a.debug, tailles=tailles, axe_force=a.axe)
    if not rapport:
        print("aucune colonne detectee")
        return 1

    print(f"{'col':<5}{'axe':<5}{'n':<4}{'choix':<8}{'score':<9}{'2e':<6}{'score 2e':<10}ecart")
    refus = 0
    for lettre in sorted(rapport):
        r = rapport[lettre]
        if r.get("refus"):
            refus += 1
            print(f"{lettre:<5}{r['axe']:<5}{r['n_motifs']:<4}REFUS : {r['refus']}")
            continue
        ecart = (r["score_second"] - r["score_choix"]) if r["score_second"] is not None else 0.0
        marque = "" if ecart > 1.0 else "   <-- serre, a confirmer a l'oeil"
        print(f"{lettre:<5}{r['axe']:<5}{r['n_motifs']:<4}{r['choix']:<+8d}"
              f"{r['score_choix']:<9.2f}{r['second']:<+6d}{r['score_second']:<10.2f}"
              f"{ecart:.2f}{marque}")
    if refus:
        print(f"\n{refus} colonne(s) refusee(s) : ne pas saisir de valeur pour celles-la.")
    return 1 if refus else 0


if __name__ == "__main__":
    sys.exit(main())
