"""Gate de la chaîne d'impression — compare le réel au DSL `printers.dsl.yaml`.

POURQUOI CE GATE EXISTE
    Une imprimante en bon état peut imprimer mal pendant des mois sans qu'aucun message
    n'apparaisse nulle part : il suffit que Windows ait installé un pilote générique à la
    place de celui du constructeur. Les pages sortent, rien n'échoue, et le propriétaire
    finit par conclure que la machine est morte. Le défaut n'est pas dans le matériel, il
    est dans une configuration que personne ne regarde.

    Ce script regarde. Il ne répare rien de lui-même : il constate, il explique, et il
    propose la commande de correction. Modifier la configuration d'impression d'un poste
    est une décision de son propriétaire, pas d'un outil.

CE QU'IL VÉRIFIE
    Les invariants déclarés dans le DSL (PRN-DRV, PRN-DUP, PRN-DEF). Chacun cible un mode
    de panne SILENCIEUX observé, jamais une préférence de style.

    python printer_check.py --check       # constat, sort non-zero si dégradé
    python printer_check.py --list        # ce que le poste expose réellement
    python printer_check.py --selftest    # goldens + must-fail

PORTÉE (règle de moindre privilège du workspace)
    LECTURE SEULE sur le poste. Le script énumère des files d'impression et lit une clé de
    configuration. Il n'imprime pas, ne supprime aucune file, ne déclenche aucune
    maintenance et n'accède à aucun réseau.
"""
from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    print("PyYAML requis : pip install pyyaml", file=sys.stderr)
    raise

RACINE = Path(__file__).resolve().parent
DSL = RACINE / "printers.dsl.yaml"

# Sur Windows, tout subprocess doit être muet visuellement : ce script peut être appelé
# depuis un hook ou une tâche planifiée, et une fenêtre de console qui clignote à chaque
# invocation est un défaut que l'utilisateur subit sans pouvoir le nommer.
CREATE_NO_WINDOW = 0x08000000


def _powershell(commande: str) -> str:
    """Exécute une commande PowerShell en lecture seule et rend sa sortie brute."""
    if platform.system() != "Windows":
        return ""
    r = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", commande],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        creationflags=CREATE_NO_WINDOW,
    )
    return r.stdout or ""


def charger_dsl(chemin: Path = DSL) -> dict:
    with chemin.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def lire_files() -> list[dict]:
    """Files d'impression réellement installées : nom, pilote, port."""
    sortie = _powershell(
        "Get-Printer | Select-Object Name,DriverName,PortName | ConvertTo-Json -Compress")
    if not sortie.strip():
        return []
    data = json.loads(sortie)
    if isinstance(data, dict):
        data = [data]
    return [{"nom": d.get("Name", ""), "pilote": d.get("DriverName", ""),
             "port": d.get("PortName", "")} for d in data]


def interpreter_mode_defaut(valeur: str | None) -> bool | None:
    """Le défaut d'impression est-il maîtrisé par l'utilisateur ?

    `LegacyDefaultPrinterMode` vaut 1 quand l'utilisateur gère lui-même son imprimante
    par défaut, et 0 — ou rien du tout — quand Windows la rebascule vers la dernière
    utilisée. Absente, la clé signifie donc « Windows gère », pas « on ne sait pas ».

    Fonction séparée et pure PARCE QU'ELLE A ÉTÉ FAUSSE : la première version rendait
    `valeur != "1"`, exactement l'inverse. Le gate affichait alors « conforme » sur un
    poste où Windows reprenait la main — un faux négatif, le seul défaut vraiment grave
    pour un contrôle, puisqu'il rassure. Le selftest ne l'avait pas vu : il n'exerçait
    que `evaluer()`, à qui l'on passait déjà un booléen. L'interprétation n'était
    couverte par aucun cas ; elle l'est maintenant."""
    if valeur is None:
        return None
    val = valeur.strip()
    if val == "":
        return False          # clé absente = comportement par défaut = Windows gère
    return val == "1"


def lire_defaut_gere_par_windows() -> bool | None:
    """Lit la clé, puis délègue l'interprétation. Rend None si la lecture elle-même a
    échoué : un gate doit distinguer « c'est bon » de « je n'ai pas pu regarder »."""
    if platform.system() != "Windows":
        return None
    sortie = _powershell(
        "(Get-ItemProperty -Path 'HKCU:\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\Windows' "
        "-Name LegacyDefaultPrinterMode -ErrorAction SilentlyContinue).LegacyDefaultPrinterMode")
    return interpreter_mode_defaut(sortie)


def _machine_de_la_file(file: dict, machines: list[dict]) -> dict | None:
    """Rattache une file à une machine déclarée.

    Le rattachement se fait sur le MODÈLE, pas sur le nom exact de la file : Windows
    suffixe les doublons (« Copie 1 »), si bien qu'une comparaison stricte ne
    reconnaîtrait justement pas les files en trop, qui sont l'objet du contrôle."""
    for m in machines:
        if m["modele"].lower() in file["nom"].lower():
            return m
    return None


def evaluer(files: list[dict], defaut_maitrise: bool | None, dsl: dict) -> list[dict]:
    """Rend la liste des constats. Un constat porte son invariant, sa gravité et son
    remède : un diagnostic sans conduite à tenir laisse l'utilisateur exactement où il
    était."""
    machines = dsl.get("machines", [])
    constats: list[dict] = []

    # PRN-DRV — pilote conforme
    for f in files:
        m = _machine_de_la_file(f, machines)
        if not m:
            continue
        if f["pilote"] == m["pilote_attendu"]:
            continue
        degrade = f["pilote"] in m.get("pilotes_degrades", [])
        constats.append({
            "invariant": "PRN-DRV",
            "severite": "bloquant" if degrade else "avertissement",
            "objet": f["nom"],
            "constat": f"pilote '{f['pilote']}' au lieu de '{m['pilote_attendu']}'",
            "consequence": ("imprime sans la colorimétrie du constructeur ni le noir "
                            "pigment — couleurs délavées, noir gris-bleu, sans message"),
            "remede": f"installer le pilote constructeur de {m['marque']} {m['modele']}",
        })

    # PRN-DUP — une seule file par machine
    par_machine: dict[str, list[str]] = {}
    for f in files:
        m = _machine_de_la_file(f, machines)
        if m:
            par_machine.setdefault(m["id"], []).append(f["nom"])
    for mid, noms in par_machine.items():
        if len(noms) > 1:
            constats.append({
                "invariant": "PRN-DUP",
                "severite": "avertissement",
                "objet": mid,
                "constat": f"{len(noms)} files pour une seule machine : {', '.join(noms)}",
                "consequence": ("on règle une file et on imprime sur une autre ; "
                                "les corrections semblent alors sans effet"),
                "remede": "supprimer les files en trop, garder celle au pilote constructeur",
            })

    # PRN-DEF — le défaut ne doit pas être repris par Windows
    if defaut_maitrise is None:
        constats.append({
            "invariant": "PRN-DEF",
            "severite": "indetermine",
            "objet": "imprimante par défaut",
            "constat": "état de « Laisser Windows gérer mon imprimante par défaut » non lisible",
            "consequence": "impossible de conclure — ce n'est pas un feu vert",
            "remede": "vérifier dans Paramètres > Bluetooth et appareils > Imprimantes",
        })
    elif not defaut_maitrise:
        constats.append({
            "invariant": "PRN-DEF",
            "severite": "avertissement",
            "objet": "imprimante par défaut",
            "constat": "Windows gère l'imprimante par défaut",
            "consequence": ("le défaut rebascule vers la dernière file utilisée : une "
                            "correction manuelle est annulée sans prévenir"),
            "remede": "désactiver l'option dans Paramètres > Imprimantes et scanners",
        })

    return constats


def afficher(constats: list[dict]) -> None:
    if not constats:
        print("chaîne d'impression conforme au DSL")
        return
    ordre = {"bloquant": 0, "avertissement": 1, "indetermine": 2}
    for c in sorted(constats, key=lambda c: ordre.get(c["severite"], 9)):
        marque = {"bloquant": "[BLOQUANT]", "avertissement": "[AVERT]",
                  "indetermine": "[INDET]"}[c["severite"]]
        print(f"{marque} {c['invariant']} — {c['objet']}")
        print(f"    constat     : {c['constat']}")
        print(f"    conséquence : {c['consequence']}")
        print(f"    remède      : {c['remede']}")


def selftest() -> int:
    """Cas à réponse connue. Le contrôle POSITIF (une chaîne saine doit passer) ne suffit
    pas : il serait satisfait par un gate qui ne détecte jamais rien. Chaque invariant a
    donc son cas qui DOIT échouer."""
    dsl = charger_dsl()
    echecs: list[str] = []

    def inv(constats):
        return {c["invariant"] for c in constats}

    # Golden 1 — chaîne saine : aucun constat.
    sain = [{"nom": "Canon TS7450i series", "pilote": "Canon TS7450i series", "port": "WSD"}]
    r = evaluer(sain, True, dsl)
    if r:
        echecs.append(f"chaîne saine signalée à tort : {inv(r)}")

    # Must-fail 1 — pilote générique : PRN-DRV bloquant.
    degrade = [{"nom": "Canon TS7450i series", "pilote": "Microsoft IPP Class Driver", "port": "WSD"}]
    r = evaluer(degrade, True, dsl)
    if "PRN-DRV" not in inv(r):
        echecs.append("must-fail : pilote générique non détecté")
    elif not any(c["severite"] == "bloquant" for c in r if c["invariant"] == "PRN-DRV"):
        echecs.append("must-fail : pilote générique détecté mais non bloquant")

    # Must-fail 2 — doublons de files : PRN-DUP.
    doublons = [
        {"nom": "Canon TS7450i series", "pilote": "Canon TS7450i series", "port": "WSD"},
        {"nom": "Canon TS7450i series (Copie 1)", "pilote": "Canon TS7450i series", "port": "USB001"},
    ]
    r = evaluer(doublons, True, dsl)
    if "PRN-DUP" not in inv(r):
        echecs.append("must-fail : doublon de files non détecté")

    # Must-fail 3 — défaut géré par Windows : PRN-DEF.
    r = evaluer(sain, False, dsl)
    if "PRN-DEF" not in inv(r):
        echecs.append("must-fail : défaut géré par Windows non signalé")

    # Must-fail 4 — information illisible : ne doit PAS passer pour conforme.
    r = evaluer(sain, None, dsl)
    if "PRN-DEF" not in inv(r):
        echecs.append("must-fail : état illisible confondu avec un état conforme")

    # Golden 2 — une machine non déclarée n'est pas jugée (on ne sait rien d'elle).
    inconnue = [{"nom": "Brother HL-L3240CDW", "pilote": "Microsoft IPP Class Driver", "port": "WSD"}]
    r = evaluer(inconnue, True, dsl)
    if r:
        echecs.append(f"machine non déclarée jugée à tort : {inv(r)}")

    # Interprétation de la clé de registre. Ces cas manquaient, et c'est exactement
    # l'endroit où le gate a menti : il rendait « conforme » là où Windows reprenait la
    # main. Un contrôle qui rassure à tort est pire que pas de contrôle.
    cas_registre = [
        ("1", True, "1 = l'utilisateur maîtrise son défaut"),
        ("0", False, "0 = Windows gère le défaut"),
        ("", False, "clé absente = comportement par défaut = Windows gère"),
        (" 0 ", False, "la sortie PowerShell est entourée d'espaces"),
        (None, None, "lecture impossible : ni conforme, ni non conforme"),
    ]
    for entree, attendu, motif in cas_registre:
        obtenu = interpreter_mode_defaut(entree)
        if obtenu != attendu:
            echecs.append(f"registre {entree!r} -> {obtenu} au lieu de {attendu} ({motif})")

    # Must-fail 5 — la valeur "0" lue sur un vrai poste DOIT produire un constat PRN-DEF.
    r = evaluer(sain, interpreter_mode_defaut("0"), dsl)
    if "PRN-DEF" not in inv(r):
        echecs.append("must-fail : LegacyDefaultPrinterMode=0 ne declenche pas PRN-DEF")

    # Golden 3 — le DSL lui-même : tout invariant cité par le code doit y être déclaré.
    declares = {i["id"] for i in dsl.get("invariants", [])}
    utilises = {"PRN-DRV", "PRN-DUP", "PRN-DEF"}
    manquants = utilises - declares
    if manquants:
        echecs.append(f"invariants utilisés mais non déclarés au DSL : {manquants}")

    for e in echecs:
        print(f"ECHEC : {e}")
    print(f"selftest : {'OK' if not echecs else str(len(echecs)) + ' echec(s)'}")
    return 1 if echecs else 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--check", action="store_true", help="compare le réel au DSL")
    p.add_argument("--list", action="store_true", help="affiche ce que le poste expose")
    p.add_argument("--selftest", action="store_true")
    a = p.parse_args()

    if a.selftest:
        return selftest()

    if platform.system() != "Windows":
        print("l'inspection des files n'est implémentée que pour Windows ; "
              "le DSL et le selftest restent utilisables partout")
        return 0

    files = lire_files()

    if a.list or not a.check:
        print(f"{'file':<40}{'pilote':<32}port")
        for f in files:
            print(f"{f['nom']:<40}{f['pilote']:<32}{f['port']}")
        if not a.check:
            return 0
        print()

    constats = evaluer(files, lire_defaut_gere_par_windows(), charger_dsl())
    afficher(constats)
    return 1 if any(c["severite"] == "bloquant" for c in constats) else 0


if __name__ == "__main__":
    sys.exit(main())
