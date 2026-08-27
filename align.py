"""Alignement de tête d'impression : de la feuille scannée aux valeurs à saisir.

CE QUE CE SCRIPT REMPLACE
    Le constructeur demande à l'humain de désigner, sur une dizaine de colonnes de onze
    motifs, « celui qui a le moins de rayures ». Trois feuilles, une trentaine de choix, des
    écarts de densité faibles, et pas de seconde chance : une erreur de choix DÉGRADE la
    tête au lieu de la corriger. C'est long, c'est fatigant, et ce n'est pas reproductible —
    deux personnes devant la même feuille ne donnent pas les mêmes valeurs.

    Ici, le critère est CALCULÉ : un motif sans rayure a un profil de densité plat, un motif
    rayé a un profil ondulé. On classe par l'amplitude de cette ondulation.

DÉTERMINISTE, ET C'EST LE POINT
    Aucun modèle, aucun réseau, aucun appel externe : de l'arithmétique sur les pixels d'un
    scan. Deux exécutions sur la même image rendent exactement les mêmes valeurs, et
    n'importe qui peut rejouer le calcul. La structure des feuilles est lue dans
    `printers.dsl.yaml`, pas devinée : ajouter une imprimante, c'est ajouter une entrée au
    DSL, pas modifier ce fichier.

    La feuille est RECONNUE d'après sa signature (nombre de colonnes, nombre de motifs), pas
    d'après ce que l'utilisateur affirme. Se tromper de feuille est l'erreur la plus facile à
    commettre quand trois papiers presque identiques traînent sur le bureau, et la plus
    coûteuse : elle produit des valeurs plausibles pour la mauvaise passe.

    python align.py --scanner                 # scanne la feuille posée, puis conclut
    python align.py --image feuille.png       # à partir d'un scan déjà fait
    python align.py --image f.png --passe 2   # impose la passe au lieu de la reconnaître
    python align.py --selftest
"""
from __future__ import annotations

import argparse
import platform
import subprocess
import sys
from pathlib import Path

import numpy as np

RACINE = Path(__file__).resolve().parent
sys.path.insert(0, str(RACINE / "tools"))

# La console Windows sort en cp1252 par défaut : les accents des messages deviennent
# illisibles, et ces messages sont précisément ce qui explique une valeur à l'utilisateur.
for flux in (sys.stdout, sys.stderr):
    try:
        flux.reconfigure(encoding="utf-8")
    except (AttributeError, OSError):
        pass

from analyse_alignement import analyser  # noqa: E402  (dépend du sys.path ci-dessus)

try:
    import yaml
except ImportError:
    print("PyYAML requis : pip install pyyaml", file=sys.stderr)
    raise

DSL = RACINE / "printers.dsl.yaml"
CREATE_NO_WINDOW = 0x08000000

# Les deux seuils ci-dessous sont RELATIFS, et ils ont d'abord été absolus — c'était faux.
# Mesuré : une même feuille scannée à 600 dpi puis à 193 dpi changeait de verdict sur une
# colonne, parce que l'amplitude d'un profil dépend de la résolution. Un verdict qui bouge
# avec la taille de l'image n'est pas un verdict. Rapportés au niveau des scores, ces
# critères sont sans dimension et donnent la même réponse quelle que soit la définition.

# Écart au second, rapporté au meilleur score. En dessous, les deux motifs se valent :
# ce n'est pas une erreur, mais l'utilisateur doit savoir que le voisin aurait fait pareil.
ECART_NET_RELATIF = 0.15

# Amplitude totale du profil rapportée à son niveau moyen. En deçà, le réglage n'a aucun
# effet mesurable ; rendre le minimum reviendrait à saisir du bruit, on rend le neutre.
AMPLITUDE_SANS_SIGNAL_RELATIVE = 0.25

# Zone où le relief avoise le seuil : le classement d'une telle colonne peut basculer d'un
# cran selon la résolution du scan. On ne peut pas l'éviter en déplaçant le seuil — le
# remonter ferait basculer des colonnes qui, elles, ont un vrai creux. On le SIGNALE donc,
# parce qu'une valeur qui dépend du fichier doit être annoncée comme telle. La conséquence
# pratique est nulle : sur une colonne à si faible relief, le réglage ne change presque rien.
RELIEF_FRONTIERE = 0.35

# Résolution minimale exploitable. MESURÉ : la même feuille lue à 194 et 290 dpi rend des
# valeurs identiques ; à 145 dpi, deux colonnes basculent. En dessous, le bruit
# d'échantillonnage dépasse le relief mesuré, et aucun réglage de seuil ne rattrape ça —
# le signal n'est plus dans l'image. On refuse de répondre plutôt que de rendre un verdict
# qui dépendrait de la taille du fichier.
DPI_MINIMAL = 200


def charger_passes(dsl: dict, machine_id: str | None = None) -> list[dict]:
    """Extrait les passes d'alignement manuel déclarées pour une machine."""
    for m in dsl.get("machines", []):
        if machine_id and m["id"] != machine_id:
            continue
        for op in m.get("maintenance", []):
            if op.get("operation") == "alignement_manuel":
                return op.get("passes", [])
    return []


def reconnaitre_passe(formes: dict[str, int], passes: list[dict]) -> dict | None:
    """Identifie la feuille par sa signature.

    `formes` associe chaque colonne détectée à SON NOMBRE de motifs — un entier, pas la
    liste des motifs. La première version acceptait des listes, et le selftest la nourrissait
    ainsi : il validait donc une forme d'appel que l'usage réel n'emploie jamais, et le vrai
    chemin plantait au premier scan. Les deux sont alignés désormais.

    On compare le nombre de colonnes ET l'ensemble des nombres de motifs. Deux feuilles de
    la même imprimante ne partagent pas cette combinaison — et si une feuille inconnue se
    présente, la fonction rend None : mieux vaut ne rien conclure que d'appliquer la
    structure d'une autre passe, ce qui donnerait des valeurs crédibles et fausses."""
    n_cols = len(formes)
    comptes = sorted(set(formes.values()))
    for p in passes:
        sig = p.get("signature", {})
        if sig.get("colonnes") == n_cols and sorted(sig.get("motifs", [])) == comptes:
            return p
    return None


def decouvrir(image: Path, dpi: int = 600) -> str:
    """Propose la déclaration DSL d'une feuille de motifs INCONNUE.

    POURQUOI
        Ce projet ne peut pas grandir si seul son auteur, qui possède une imprimante, peut
        y ajouter des machines. Ce mode inverse la charge : l'utilisateur scanne sa feuille,
        l'outil lit la structure et rend le YAML à coller. Une contribution devient un
        fichier de déclaration relu à l'œil, jamais du code à faire confiance.

    CE QU'IL SAIT ET CE QU'IL NE SAIT PAS
        La structure — combien de colonnes, combien de motifs, comment elles sont réparties
        en bandes — se LIT dans l'image, et c'est ce qui casse quand on change de modèle.
        L'AXE de lecture, lui, n'est pas dans l'image : « le moins de rayures verticales »
        ou « le moins de bandes horizontales » est écrit dans le dialogue du constructeur.
        On le suggère d'après la forme des profils, en le marquant à confirmer — proposer
        une valeur en la donnant pour certaine serait le seul vrai risque de ce mode.
    """
    brut = analyser(image, dpi=dpi)
    if not brut:
        return "# aucune colonne détectée : vérifier le scan (feuille bien à plat, 600 dpi)"

    lignes = ["# Proposition générée par `align.py --decouvrir` — À RELIRE.",
              "# La structure est mesurée sur l'image ; l'axe et la plage sont à confirmer",
              "# d'après le texte affiché par l'outil du constructeur.",
              "- id: <numero-de-la-passe>",
              "  feuille: <numero-de-la-feuille>",
              f"  signature: {{ colonnes: {len(brut)}, "
              f"motifs: {sorted({r['n_motifs'] for r in brut.values()})} }}",
              "  colonnes:"]

    for lettre in sorted(brut):
        r = brut[lettre]
        n = r["n_motifs"]
        # Suggestion d'axe : on compare la netteté du minimum selon les deux axes. Un vrai
        # critère produit un creux marqué ; le mauvais axe donne un profil mou.
        nettetes = {}
        for axe in ("x", "y"):
            rr = analyser(image, dpi=dpi, tailles=[brut[l]["n_motifs"] for l in sorted(brut)],
                          axe_force=axe).get(lettre, {})
            sc = rr.get("scores") or {}
            if len(sc) > 1:
                vals = sorted(sc.values())
                nettetes[axe] = (max(sc.values()) - min(sc.values())) / max(1e-6, vals[0])
        axe_suggere = max(nettetes, key=nettetes.get) if nettetes else "x"
        demi = (n - 1) // 2
        lignes.append(f"    - {{ nom: {lettre}, motifs: {n}, plage: [{-demi}, {demi}], "
                      f"axe: {axe_suggere} }}   # axe suggéré, à confirmer")

    lignes += ["",
               "# Rappel : la plage proposée suppose des motifs numérotés symétriquement",
               "# autour de 0. Si la feuille numérote autrement (1..9 par exemple), corriger."]
    return "\n".join(lignes)


def scanner(dest: Path, dpi: int = 600) -> bool:
    """Déclenche un scan via l'outil PowerShell du projet. Rend False si le scan a échoué."""
    if platform.system() != "Windows":
        print("le scan intégré n'est disponible que sous Windows ; "
              "utilisez --image avec un scan fait par ailleurs", file=sys.stderr)
        return False
    outil = RACINE / "tools" / "scan_wia.ps1"
    r = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-File", str(outil),
         "-Out", str(dest), "-Dpi", str(dpi)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        creationflags=CREATE_NO_WINDOW,
    )
    if not dest.exists():
        print(r.stdout or "", file=sys.stderr)
        print(r.stderr or "", file=sys.stderr)
        return False
    return True


def qualifier(scores: dict[int, float]) -> tuple[int, str, str]:
    """Rend (valeur retenue, qualité, remarque) pour une colonne.

    Trois formes de profil, trois conduites différentes. Les distinguer est le cœur du
    métier : rendre systématiquement le minimum donnerait une valeur même quand la mesure
    ne dit rien, et personne ne pourrait faire la différence a posteriori."""
    par_score = sorted(scores.items(), key=lambda kv: kv[1])
    meilleur, s1 = par_score[0]
    _, s2 = par_score[1] if len(par_score) > 1 else (meilleur, s1)
    amplitude = max(scores.values()) - min(scores.values())
    niveau = sum(scores.values()) / len(scores)
    bornes = (min(scores), max(scores))
    relief = amplitude / niveau if niveau > 0 else 0.0

    if relief < AMPLITUDE_SANS_SIGNAL_RELATIVE:
        return 0, "sans_signal", (
            f"profil plat (relief {relief:.0%}) : le réglage n'a pas d'effet "
            f"mesurable, on saisit le neutre plutôt que le minimum du bruit")

    if meilleur in bornes:
        return meilleur, "bord_de_plage", (
            "minimum atteint à l'extrémité de la plage : l'optimum est peut-être HORS de "
            "ce que le réglage permet, signe d'un défaut mécanique")

    if relief < RELIEF_FRONTIERE:
        return meilleur, "faible", (
            f"relief faible ({relief:.0%}) : ce réglage est proche de la limite du mesurable, "
            f"et le choix pourrait basculer d'un cran avec un autre scan — sans conséquence "
            f"notable, précisément parce que l'effet y est ténu")

    ecart = (s2 - s1) / s1 if s1 > 0 else 0.0
    if ecart < ECART_NET_RELATIF:
        return meilleur, "serre", (
            f"le voisin se vaut presque (écart {ecart:.0%}) : les deux réglages sont "
            f"équivalents, le choix a peu d'incidence")

    return meilleur, "net", ""


def traiter(image: Path, dsl: dict, dpi: int = 600,
            passe_imposee: int | None = None) -> dict:
    """Chaîne complète : image -> valeurs à saisir. Rend un rapport structuré."""
    passes = charger_passes(dsl)
    if not passes:
        return {"erreur": "aucune passe d'alignement déclarée dans le DSL"}
    if dpi < DPI_MINIMAL:
        return {"erreur": (f"résolution {dpi} dpi sous le minimum de {DPI_MINIMAL} : à cette "
                           f"définition le résultat dépendrait de la taille du fichier")}

    # Première lecture, sans contrainte : elle sert uniquement à reconnaître la feuille.
    brut = analyser(image, dpi=dpi)
    detectees = {k: v for k, v in brut.items()}
    if not detectees:
        return {"erreur": "aucune colonne de motifs détectée dans cette image"}

    # `analyser` rend des comptes ; on reconstruit la forme attendue par la signature.
    formes = {k: r["n_motifs"] for k, r in detectees.items()}
    if passe_imposee is not None:
        passe = next((p for p in passes if p["id"] == passe_imposee), None)
        if passe is None:
            return {"erreur": f"passe {passe_imposee} non déclarée"}
    else:
        passe = reconnaitre_passe(formes, passes)
        if passe is None:
            return {"erreur": (
                f"feuille non reconnue : {len(formes)} colonnes de "
                f"{sorted(set(formes.values()))} motifs ne correspond à aucune passe "
                f"déclarée — vérifier que la bonne feuille est sur la vitre")}

    cols = passe["colonnes"]
    if len(cols) != len(formes):
        return {"erreur": (f"passe {passe['id']} attend {len(cols)} colonnes, "
                           f"{len(formes)} détectées")}

    # Seconde lecture, cette fois CONTRAINTE par le DSL : tailles attendues et axe par
    # colonne. C'est elle qui fait foi.
    ordre = sorted(detectees)
    tailles = [c["motifs"] for c in cols]
    axes = {ordre[i]: cols[i]["axe"] for i in range(len(cols))}

    rapport = {"passe": passe["id"], "colonnes": [], "avertissements": []}
    for axe in ("x", "y"):
        lettres = [l for l in ordre if axes[l] == axe]
        if not lettres:
            continue
        r = analyser(image, dpi=dpi, tailles=tailles, axe_force=axe)
        for lettre in lettres:
            i = ordre.index(lettre)
            nom = cols[i]["nom"]
            res = r.get(lettre, {})
            if res.get("refus"):
                rapport["avertissements"].append(f"{nom} : {res['refus']} — ne pas saisir")
                rapport["colonnes"].append({"nom": nom, "valeur": None,
                                            "qualite": "refus", "remarque": res["refus"]})
                continue
            valeur, qualite, remarque = qualifier(res["scores"])
            bas, haut = cols[i]["plage"]
            if not (bas <= valeur <= haut):
                rapport["avertissements"].append(
                    f"{nom} : valeur {valeur:+d} hors de la plage {bas}..{haut} — ignorée")
                valeur, qualite = 0, "hors_plage"
            rapport["colonnes"].append({"nom": nom, "valeur": valeur,
                                        "qualite": qualite, "remarque": remarque})
            if remarque:
                rapport["avertissements"].append(f"{nom} : {remarque}")

    rapport["colonnes"].sort(key=lambda c: [x["nom"] for x in cols].index(c["nom"]))
    return rapport


def afficher(rapport: dict) -> int:
    if "erreur" in rapport:
        print(f"ECHEC : {rapport['erreur']}")
        return 1

    print(f"passe reconnue : {rapport['passe']}\n")
    symbole = {"net": "net", "serre": "serré", "bord_de_plage": "BORD",
               "sans_signal": "PLAT", "faible": "faible", "refus": "REFUS",
               "hors_plage": "HORS PLAGE"}
    for c in rapport["colonnes"]:
        v = "—" if c["valeur"] is None else f"{c['valeur']:+d}"
        print(f"  {c['nom']:<3} {v:>4}   {symbole.get(c['qualite'], c['qualite'])}")

    valides = [c for c in rapport["colonnes"] if c["valeur"] is not None]
    if valides:
        print("\nà saisir :")
        print("  " + "  ".join(f"{c['nom']}={c['valeur']:+d}" for c in valides))
        print("\ncommande de saisie :")
        print("  " + ",".join(f"{c['nom']}={c['valeur']}" for c in valides))

    if rapport["avertissements"]:
        print("\nà savoir :")
        for a in rapport["avertissements"]:
            print(f"  - {a}")

    return 1 if any(c["valeur"] is None for c in rapport["colonnes"]) else 0


def selftest() -> int:
    """Cas à réponse connue sur les deux décisions propres à ce script : reconnaître la
    feuille, et qualifier un profil. L'analyse d'image, elle, a ses propres dents dans
    `analyse_alignement.py`."""
    echecs: list[str] = []
    with DSL.open(encoding="utf-8") as f:
        dsl = yaml.safe_load(f)
    passes = charger_passes(dsl)

    if len(passes) != 3:
        echecs.append(f"{len(passes)} passes déclarées au lieu de 3")

    # Reconnaissance : chaque signature déclarée doit désigner SA passe, et une seule.
    # Les formes sont construites EXACTEMENT comme `traiter` les fabrique — un dict
    # lettre -> nombre de motifs. C'est la divergence entre les deux qui avait laissé
    # passer un plantage sur le premier scan réel.
    for p in passes:
        formes = {chr(65 + i): c["motifs"] for i, c in enumerate(p["colonnes"])}
        trouve = reconnaitre_passe(formes, passes)
        if trouve is None or trouve["id"] != p["id"]:
            echecs.append(f"passe {p['id']} non reconnue depuis sa propre signature")

    # Must-fail : une feuille inconnue ne doit ressembler à AUCUNE passe.
    if reconnaitre_passe({"A": 7, "B": 7}, passes) is not None:
        echecs.append("must-fail : une feuille inconnue a été rattachée à une passe")

    # Must-fail : le bon nombre de colonnes avec le mauvais nombre de motifs ne doit pas
    # passer — c'est le cas d'une feuille partiellement détectée, le plus trompeur.
    if reconnaitre_passe({chr(65 + i): 9 for i in range(3)}, passes) is not None:
        echecs.append("must-fail : 3 colonnes de 9 motifs rattachées à la passe 2 (11 motifs)")

    # Qualification des profils.
    net = {v: 10.0 for v in range(-5, 6)}
    net[2] = 1.0
    v, q, _ = qualifier(net)
    if (v, q) != (2, "net"):
        echecs.append(f"profil en V : ({v}, {q}) au lieu de (2, 'net')")

    plat = {v: 5.0 + 0.1 * (v % 2) for v in range(-5, 6)}
    v, q, _ = qualifier(plat)
    if (v, q) != (0, "sans_signal"):
        echecs.append(f"profil plat : ({v}, {q}) au lieu de (0, 'sans_signal')")

    bord = {v: float(10 + v) for v in range(-5, 6)}   # minimum en -5
    v, q, _ = qualifier(bord)
    if q != "bord_de_plage":
        echecs.append(f"minimum au bord non signalé : {q}")

    serre = {v: 10.0 for v in range(-5, 6)}
    serre[1], serre[2] = 3.0, 3.2
    v, q, _ = qualifier(serre)
    if (v, q) != (1, "serre"):
        echecs.append(f"minimum serré : ({v}, {q}) au lieu de (1, 'serre')")

    # Must-fail : un profil plat ne doit JAMAIS rendre son minimum bruité.
    plat_bruite = {v: 5.0 for v in range(-5, 6)}
    plat_bruite[-4] = 4.6
    v, q, _ = qualifier(plat_bruite)
    if v == -4:
        echecs.append("must-fail : le bruit d'un profil plat a été retenu comme réglage")

    for e in echecs:
        print(f"ECHEC : {e}")
    print(f"selftest : {'OK' if not echecs else str(len(echecs)) + ' echec(s)'}")
    return 1 if echecs else 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--image", help="scan de la feuille de motifs")
    p.add_argument("--scanner", action="store_true", help="scanner la feuille posée sur la vitre")
    p.add_argument("--passe", type=int, default=None, help="impose la passe au lieu de la reconnaître")
    p.add_argument("--decouvrir", action="store_true",
                   help="feuille d'une machine inconnue : propose sa déclaration DSL")
    p.add_argument("--dpi", type=int, default=600)
    p.add_argument("--selftest", action="store_true")
    a = p.parse_args()

    if a.selftest:
        return selftest()

    if a.scanner:
        dest = RACINE / "data" / "align_scan.png"
        dest.parent.mkdir(parents=True, exist_ok=True)
        print(f"scan en cours ({a.dpi} dpi)...")
        if not scanner(dest, a.dpi):
            print("ECHEC : scan impossible (feuille absente ? capot ouvert ?)")
            return 1
        image = dest
    elif a.image:
        image = Path(a.image)
        if not image.exists():
            print(f"ECHEC : introuvable — {image}")
            return 1
    else:
        p.error("fournir --image ou --scanner")

    if a.decouvrir:
        print(decouvrir(image, dpi=a.dpi))
        return 0

    with DSL.open(encoding="utf-8") as f:
        dsl = yaml.safe_load(f)
    return afficher(traiter(image, dsl, dpi=a.dpi, passe_imposee=a.passe))


if __name__ == "__main__":
    sys.exit(main())
