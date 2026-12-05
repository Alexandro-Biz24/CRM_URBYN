"""Compare le moteur de chiffrage échafaudage aux valeurs des classeurs.

À relancer après toute modification des prix ou de la pondération de
app/services/echafaudage_chiffrage.py :

    .venv/bin/python scripts/check_echafaudage.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.echafaudage_chiffrage import (  # noqa: E402
    SOLUTION_CADRE,
    SOLUTION_SANS_CADRE,
    Options,
    Segment,
    Travee,
    boisage_possible,
    budget_conseil,
    couts,
    devis_public,
    fourchette,
    geometrie,
    repartition,
)

ECHECS: list[str] = []


def verifier(libelle: str, obtenu, attendu) -> None:
    ok = abs(obtenu - attendu) < 0.005 if isinstance(attendu, float | int) else obtenu == attendu
    print(f"{'ok ' if ok else 'NON'} {libelle} : {obtenu} (attendu {attendu})")
    if not ok:
        ECHECS.append(libelle)


def segment(x1, y1, x2, y2, *travees) -> Segment:
    return Segment(x1, y1, x2, y2, tuple(Travee(l, h) for l, h in travees))


# Ancien exemple du classeur « Chiffrage toile echafaudage » : trois pans en angle.
EXEMPLE = [
    [
        segment(0, 0, 8, 0, (8.0, 6.0)),
        segment(8, 0, 8, 1.5, (1.5, 6.0)),
        segment(8, 1.5, 12, 1.5, (4.0, 4.5)),
    ]
]

g = geometrie(EXEMPLE)
verifier("surface (m²)", g.surface_m2, 75)
verifier("périmètre (ml)", g.toiles[0].perimetre_ml, 37.5)
verifier("bandes (ml)", g.toiles[0].bandes_ml, 12)
verifier("fixation (ml)", g.fixation_ml, 49.5)
verifier("cadre déporté (ml) : périmètre + jonctions", g.cadre_ml, 49.5)
verifier("boisage (ml) : pan de 8 m, option impossible", g.boisage_ml if boisage_possible(g) else 0, 0)

for solution, depose, total, bas, haut in (
    (SOLUTION_SANS_CADRE, True, 2675, 2700, 3000),
    (SOLUTION_CADRE, True, 7155, 7200, 8000),
):
    calcul = sum(couts(g, solution, depose=depose).values())
    verifier(f"total {solution}", calcul, total)
    verifier(f"fourchette basse {solution}", fourchette(calcul)[0], bas)
    verifier(f"fourchette haute {solution}", fourchette(calcul)[1], haut)

verifier("total inchangé si boisage impossible", sum(couts(g, SOLUTION_SANS_CADRE, depose=True, boisage=True).values()), 2675)
verifier("total sans cadre, sans dépose", sum(couts(g, SOLUTION_SANS_CADRE).values()), 1975)
verifier("total sans cadre, M1", sum(couts(g, SOLUTION_SANS_CADRE, m1=True, depose=True).values()), 2825)

# Pan long : bandes de tirage au-delà de 7,50 m + 10 %.
verifier("8,25 m : sans bande", geometrie([[segment(0, 0, 8.25, 0, (8.25, 5.0))]]).toiles[0].nb_bandes, 0)
verifier("12 m : deux bandes", geometrie([[segment(0, 0, 12, 0, (12.0, 5.0))]]).toiles[0].nb_bandes, 2)

# Cadre déporté : les bandes intermédiaires d'un pan long ne comptent pas.
long12 = geometrie([[segment(0, 0, 12, 0, (12.0, 5.0))]])
verifier("12 m : fixation avec bandes", long12.fixation_ml, 44)
verifier("12 m : cadre sans bandes", long12.cadre_ml, 34)
c12 = couts(long12, SOLUTION_CADRE)
verifier("12 m : mise à disposition du cadre", c12["cadre_mise_a_disposition"], 2040)
verifier("12 m : pose du cadre", c12["cadre_pose"], 510)
verifier("12 m : dépose cadre + toile", c12["depose"], 810)
verifier("12 m : total solution 2", sum(c12.values()), 5490)
c20 = couts(geometrie([[segment(0, 0, 20, 0, (20.0, 5.0))]]), SOLUTION_CADRE)
verifier("20 m : cadre de 50 ml (fixation 65), petite livraison", c20["cadre_livraison"], 350)

# Deux segments alignés forment un seul pan, sans jonction.
aligne = geometrie([[segment(0, 0, 3, 0, (3.0, 5.0)), segment(3, 0, 6, 0, (3.0, 5.0))]])
verifier("segments alignés : un pan", aligne.nb_pans, 1)
verifier("segments alignés : fixation", aligne.fixation_ml, 22)

# Boisage : chaque pan doit mesurer 5 m au plus.
courts = geometrie(
    [[segment(0, 0, 4, 0, (4.0, 6.0)), segment(4, 0, 4, 1.5, (1.5, 6.0)), segment(4, 1.5, 8, 1.5, (4.0, 4.5))]]
)
verifier("pans courts : boisage possible", boisage_possible(courts), True)
verifier("pans courts : lambourdes (ml)", courts.boisage_ml, 104)
verifier("pans courts, sans boisage", sum(couts(courts, SOLUTION_SANS_CADRE, depose=True).values()), 2363)
verifier("pans courts, avec boisage (156 + 150)", sum(couts(courts, SOLUTION_SANS_CADRE, depose=True, boisage=True).values()), 2669)
petit = couts(geometrie([[segment(0, 0, 2, 0, (2.0, 4.0))]]), SOLUTION_SANS_CADRE, boisage=True)
verifier("moins de 50 ml : livraison bois", petit["boisage_livraison"], 75)
verifier("pan de 5 m : possible", boisage_possible(geometrie([[segment(0, 0, 5, 0, (5.0, 6.0))]])), True)
verifier("pan de 5,1 m : impossible", boisage_possible(geometrie([[segment(0, 0, 5.1, 0, (5.1, 6.0))]])), False)
aligne6 = geometrie([[segment(0, 0, 3, 0, (3.0, 5.0)), segment(3, 0, 6, 0, (3.0, 5.0))]])
verifier("deux segments alignés de 3 m : un pan de 6 m, impossible", boisage_possible(aligne6), False)
haut = geometrie([[segment(0, 0, 5, 0, (5.0, 30.0))]])
verifier("150 m² mais pan de 5 m : possible", boisage_possible(haut), True)
devis = devis_public(EXEMPLE, Options(boisage=True))
verifier("pans trop longs dans l'exemple", devis["boisage"]["pans_trop_longs"], 1)
verifier("boisage non retenu", devis["solutions"][SOLUTION_SANS_CADRE]["dispositif"]["boisage"], False)

# Onglet « Conseil Urbanize » : budget cible.
for cout, attendu in ((1000, 1500), (2500, 2500), (2700, 2569.09), (7200, 4123.64), (16250, 7250), (30000, 12000), (50000, 20000)):
    verifier(f"budget conseil pour {cout}", round(budget_conseil(cout), 2), attendu)
verifier("répartition au minimum", sum(repartition(1500).values()), 1.25)


def montants(devis: dict, solution: str) -> dict:
    return {l["code"]: l["montant"] for l in devis["solutions"][solution]["accompagnement"]["lignes"]}


# Exemple du classeur : base borne basse, pré-enseigne demandée, sans prise en charge.
exemple = devis_public(EXEMPLE, Options(demande_enseigne=True))
for solution, lignes, total, ttc, acompte, bas, haut in (
    (SOLUTION_SANS_CADRE, (220, 200, 880, 440, 150, 660), 2550, 3060, 1530, 5250, 5550),
    (SOLUTION_CADRE, (440, 200, 1100, 880, 150, 1320), 4090, 4908, 2454, 11290, 12090),
):
    obtenu = montants(exemple, solution)
    codes = ("reperage", "deplacement", "etude", "preparation", "validation_graphisme", "suivi")
    for code, montant in zip(codes, lignes):
        verifier(f"{solution}, {code}", obtenu[code], montant)
    s = exemple["solutions"][solution]
    verifier(f"{solution}, pré-enseigne offerte", obtenu["enseigne"] + obtenu["remise_enseigne"], 0)
    verifier(f"{solution}, prestations", s["accompagnement"]["total"], total)
    verifier(f"{solution}, devis TTC", s["devis_urbanize"]["ttc"], ttc)
    verifier(f"{solution}, acompte", s["devis_urbanize"]["acompte_ttc"], acompte)
    verifier(f"{solution}, budget bas", s["total"]["bas"], bas)
    verifier(f"{solution}, budget haut", s["total"]["haut"], haut)

globale = devis_public(EXEMPLE, Options(prise_en_charge_globale=True))["solutions"]
verifier("frais de gestion sans cadre", montants({"solutions": globale}, SOLUTION_SANS_CADRE)["frais_gestion"], 300)
verifier("frais de gestion cadre", montants({"solutions": globale}, SOLUTION_CADRE)["frais_gestion"], 800)
verifier("devis HT en prise en charge", globale[SOLUTION_SANS_CADRE]["devis_urbanize"]["ht"], 5850)
verifier("acompte en prise en charge", globale[SOLUTION_SANS_CADRE]["devis_urbanize"]["acompte_ttc"], 3510)
verifier("budget haut en prise en charge", globale[SOLUTION_SANS_CADRE]["total"]["haut"], 5850)
for solution in (SOLUTION_SANS_CADRE, SOLUTION_CADRE):
    s = globale[solution]
    verifier(f"{solution}, prise en charge : montant ferme", s["total"]["ferme"], True)
    verifier(f"{solution}, prise en charge : plus de fourchette", s["total"]["bas"], s["total"]["haut"])
    verifier(f"{solution}, montant ferme égal au devis HT", s["total"]["haut"], s["devis_urbanize"]["ht"])
    verifier(f"{solution}, dispositif ferme au haut", s["dispositif"]["montant_ferme"], s["dispositif"]["fourchette_haute"])
libre = devis_public(EXEMPLE, Options())["solutions"][SOLUTION_SANS_CADRE]
verifier("l'estimation ne bouge pas avec la prise en charge", globale[SOLUTION_SANS_CADRE]["estimation"], libre["estimation"])
verifier("estimation sans prise en charge égale au total", (libre["estimation"]["bas"], libre["estimation"]["haut"]), (libre["total"]["bas"], libre["total"]["haut"]))
verifier("sans prise en charge : fourchette", (libre["total"]["ferme"], libre["dispositif"]["montant_ferme"]), (False, None))

# Pré-enseigne facturée à partir de 10 000 € de coût de réalisation.
gros = devis_public([[segment(0, 0, 25, 0, (25.0, 6.0))]], Options(demande_enseigne=True))
verifier("cadre ≥ 10 000 €", gros["solutions"][SOLUTION_CADRE]["dispositif"]["fourchette_basse"] >= 10000, True)
verifier("enseigne facturée", "remise_enseigne" in montants(gros, SOLUTION_CADRE), False)
sans_demande = devis_public(EXEMPLE, Options())
verifier("offre annoncée même sans demande", sans_demande["solutions"][SOLUTION_SANS_CADRE]["accompagnement"]["enseigne_offerte"], True)
verifier("seuil non transmis au site", "enseigne_offerte_sous" in sans_demande["tarifs_options"], False)
verifier("enseigne offerte sans cadre", "remise_enseigne" in montants(gros, SOLUTION_SANS_CADRE), True)

graphisme = devis_public(EXEMPLE, Options(graphisme=True))["solutions"][SOLUTION_SANS_CADRE]
verifier("graphisme : chiffré à part", graphisme["accompagnement"]["a_chiffrer"], ["Graphisme (conception, puis exécution)"])
verifier("graphisme : total inchangé", graphisme["accompagnement"]["total"], 2550)

deux = devis_public(EXEMPLE + [[segment(20, 0, 24, 0, (4.0, 5.0))]], Options())
verifier("validation graphisme, deuxième toile", montants(deux, SOLUTION_SANS_CADRE)["validation_graphisme_suivante"], 75)

# Grand pan de 32 m sur 13 m (exemple d'une version intermédiaire du classeur) :
# la borne haute s'arrondit (12 430 → 12 500) ou tombe juste (22 000).
grand = [[segment(0, 0, 32, 0, (32.0, 13.0))]]
g32 = geometrie(grand)
verifier("32 × 13 : surface", g32.surface_m2, 416)
verifier("32 × 13 : bandes (ml)", g32.toiles[0].bandes_ml, 78)
verifier("32 × 13 : fixation (ml)", g32.fixation_ml, 168)
verifier("32 × 13 : cadre (ml)", g32.cadre_ml, 90)
devis32 = devis_public(grand, Options(demande_enseigne=True))["solutions"]
for solution, total, dispositif, lignes, prestations, ttc, acompte, budget in (
    (SOLUTION_SANS_CADRE, 11266, (11300, 12500), (660, 200, 1760, 1100, 150, 1650), 6270, 7524, 3762, (17570, 18770)),
    (SOLUTION_CADRE, 19966, (20000, 22000), (880, 200, 2860, 1760, 150, 2640), 9240, 11088, 5544, (29240, 31240)),
):
    s32 = devis32[solution]
    verifier(f"32 × 13, total {solution}", sum(couts(g32, solution, depose=True).values()), total)
    verifier(f"32 × 13, fourchette {solution}", (s32["dispositif"]["fourchette_basse"], s32["dispositif"]["fourchette_haute"]), dispositif)
    obtenu = {l["code"]: l["montant"] for l in s32["accompagnement"]["lignes"]}
    codes = ("reperage", "deplacement", "etude", "preparation", "validation_graphisme", "suivi")
    verifier(f"32 × 13, répartition {solution}", tuple(obtenu[c] for c in codes), lignes)
    verifier(f"32 × 13, enseigne facturée {solution}", (obtenu["enseigne"], "remise_enseigne" in obtenu), (750, False))
    verifier(f"32 × 13, prestations {solution}", s32["accompagnement"]["total"], prestations)
    verifier(f"32 × 13, devis TTC {solution}", s32["devis_urbanize"]["ttc"], ttc)
    verifier(f"32 × 13, acompte {solution}", s32["devis_urbanize"]["acompte_ttc"], acompte)
    verifier(f"32 × 13, budget {solution}", (s32["estimation"]["bas"], s32["estimation"]["haut"]), budget)

if ECHECS:
    print(f"\n{len(ECHECS)} écart(s).")
    sys.exit(1)
print("\nTout concorde.")
