"""Exporte le catalogue des machines du DSL vers le JSON que consomme la page web.

POURQUOI UN EXPORT PLUTÔT QU'UNE SECONDE DÉCLARATION
    La page web a besoin de connaître la structure des feuilles pour reconnaître celle qu'on
    lui présente. La tentation serait de la redéclarer en JavaScript — et ce jour-là il y
    aurait DEUX vérités sur la même chose, qui divergeraient à la première contribution.
    Le DSL reste le foyer unique ; ce script n'en est que la projection.

    Conséquence pratique : ajouter une imprimante ne touche jamais au code de la page. On
    édite le YAML, on relance cet export, et la page connaît la machine.

    python exporter_catalogue.py            # -> docs/catalogue.json
    python exporter_catalogue.py --verifier # échoue si le JSON n'est plus à jour
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    print("PyYAML requis : pip install pyyaml", file=sys.stderr)
    raise

RACINE = Path(__file__).resolve().parents[1]
DSL = RACINE / "printers.dsl.yaml"
SORTIE = RACINE / "docs" / "catalogue.json"


def construire(dsl: dict) -> dict:
    """Ne retient que ce dont la page a besoin. Le DSL porte aussi des coûts d'encre, des
    invariants de gate et des chemins de maintenance : rien de tout cela n'a de sens dans
    un navigateur, et l'exporter donnerait l'illusion que la page peut agir sur la machine."""
    machines = []
    for m in dsl.get("machines", []):
        passes = []
        for op in m.get("maintenance", []):
            if op.get("operation") != "alignement_manuel":
                continue
            for p in op.get("passes", []):
                passes.append({
                    "id": p["id"],
                    "feuille": p.get("feuille"),
                    "signature": p["signature"],
                    "colonnes": [{"nom": c["nom"], "motifs": c["motifs"],
                                  "plage": c["plage"], "axe": c["axe"]}
                                 for c in p["colonnes"]],
                })
        if passes:
            machines.append({
                "id": m["id"],
                "marque": m.get("marque", ""),
                "modele": m.get("modele", ""),
                "passes": passes,
            })
    return {"version": dsl.get("version", 1), "machines": machines}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--verifier", action="store_true",
                   help="ne réécrit rien ; échoue si le JSON diverge du DSL")
    a = p.parse_args()

    with DSL.open(encoding="utf-8") as f:
        dsl = yaml.safe_load(f)
    catalogue = construire(dsl)
    texte = json.dumps(catalogue, ensure_ascii=False, indent=2) + "\n"

    if a.verifier:
        if not SORTIE.exists():
            print(f"ECHEC : {SORTIE.name} absent — lancer l'export")
            return 1
        if SORTIE.read_text(encoding="utf-8") != texte:
            print(f"ECHEC : {SORTIE.name} ne correspond plus au DSL — relancer l'export")
            return 1
        print("catalogue à jour")
        return 0

    SORTIE.parent.mkdir(parents=True, exist_ok=True)
    SORTIE.write_text(texte, encoding="utf-8")
    n_p = sum(len(m["passes"]) for m in catalogue["machines"])
    print(f"{SORTIE} — {len(catalogue['machines'])} machine(s), {n_p} passe(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
