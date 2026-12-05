"""Chiffrage « habillage d'échafaudage ».

Portage du classeur « Chiffrage toile echafaudage - 261206.xlsx » (Drive,
INTERNE/CORPO/PRODUIT/ECHAFAUDAGE), en deux parties :

1. onglet « Chiffrage » : la fourchette du prix coûtant du dispositif
   (fournisseurs et prestataires), solution 1 (toile sur l'échafaudage, sans
   cadre) et solution 2 (cadre tubulaire déporté) ;
2. onglet « Conseil Urbanize » : le budget de conseil, d'après le coût de
   réalisation, sa répartition en journées, les prestations complémentaires, la
   prise en charge globale et l'acompte.

Ce module contient les prix d'achat et la règle du budget de conseil : rien de
tout cela ne doit sortir vers le navigateur. Seul `devis_public` est destiné au
site.

Après toute modification d'un prix, relancer
`.venv/bin/python scripts/check_echafaudage.py`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

SOLUTION_SANS_CADRE = "sans-cadre"
SOLUTION_CADRE = "cadre-deporte"

# Deux segments dont les directions diffèrent de moins que cet angle forment un
# même pan : un point posé au milieu d'une façade n'ajoute pas de jonction.
ANGLE_MEME_PAN_DEG = 30.0

LINEAIRE_MAX_M = 150.0


@dataclass(frozen=True)
class Parametres:
    """Feuille « Paramètres » du classeur, montants HT."""

    bache_m2: float = 13.0
    bache_m1_m2: float = 15.0
    sandow_ml: float = 0.5
    sandow_bobine_ml: float = 100.0
    sandow_livraison: float = 25.0
    sandow_coef: float = 2.0
    bande_seuil_m: float = 7.5
    bande_tolerance: float = 0.10
    bande_espacement_m: float = 5.0
    bande_ml: float = 0.0  # incluse dans le prix de la toile
    pose_m2: float = 8.0
    pose_minimum: float = 700.0
    livraison_toile: float = 225.0
    boisage_longueur_pan_max_m: float = 5.0
    boisage_coef: float = 2.0
    boisage_ml: float = 1.5
    bois_livraison_grande: float = 150.0
    bois_livraison_petite: float = 75.0
    bois_seuil_ml: float = 50.0
    cadre_mise_a_disposition_ml: float = 60.0
    cadre_pose_ml: float = 15.0
    cadre_livraison_seuil_ml: float = 50.0
    cadre_livraison_petite: float = 350.0
    cadre_livraison_grande: float = 600.0
    depose_cadre_ml: float = 15.0
    depose_toile_m2: float = 5.0
    depose_minimum: float = 700.0
    ecart_haut: float = 0.10


@dataclass(frozen=True)
class Conseil:
    """Onglet « Conseil Urbanize » et ses lignes de « Paramètres », montants HT."""

    # Coût de réalisation servant de base : « basse » ou « haute » (borne).
    base: str = "basse"
    # Budget cible : taux bas (avec minimum) jusqu'au coût bas, taux haut à partir
    # du coût haut, montant en ligne droite entre les deux.
    cout_bas: float = 2500.0
    taux_bas: float = 1.0
    minimum: float = 1500.0
    cout_haut: float = 30000.0
    taux_haut: float = 0.40
    journee_conseil: float = 880.0
    journee_terrain: float = 1320.0
    fraction_jour: float = 0.25
    # Compris dans le budget.
    deplacement: float = 200.0
    validation_graphisme: float = 150.0
    # Absent du classeur (un fichier = une toile) : tarif des chiffrages précédents.
    validation_graphisme_suivante: float = 75.0
    # Répartition du devis type, en journées.
    jours_reperage: float = 0.5
    jours_etude: float = 1.5
    jours_preparation: float = 1.0
    jours_suivi: float = 1.0
    # Prestations complémentaires, en plus du budget.
    pre_enseigne: float = 750.0
    pre_enseigne_offerte_sous: float = 10000.0
    # Prise en charge globale : frais de gestion sur la borne haute du dispositif.
    frais_gestion: float = 0.10
    tva: float = 0.20
    acompte: float = 0.50


PARAMETRES = Parametres()
CONSEIL = Conseil()


class ImplantationImpossible(ValueError):
    """Implantation hors du domaine du chiffrage."""


@dataclass(frozen=True)
class Travee:
    largeur_m: float
    hauteur_toile_m: float


@dataclass(frozen=True)
class Segment:
    x1: float
    y1: float
    x2: float
    y2: float
    travees: tuple[Travee, ...]

    @property
    def longueur_m(self) -> float:
        return sum(t.largeur_m for t in self.travees)

    @property
    def direction_deg(self) -> float:
        return math.degrees(math.atan2(self.y2 - self.y1, self.x2 - self.x1))


@dataclass(frozen=True)
class Pan:
    longueur_m: float
    surface_m2: float
    hauteur_max_m: float
    hauteur_debut_m: float
    hauteur_fin_m: float


@dataclass(frozen=True)
class Toile:
    """Une toile d'un seul tenant : une partie continue du linéaire."""

    pans: tuple[Pan, ...]
    surface_m2: float
    lineaire_m: float
    perimetre_ml: float
    bandes_ml: float
    nb_bandes: int
    fixation_ml: float  # périmètre + toutes les bandes : sandow
    cadre_ml: float  # périmètre + jonctions entre pans : cadre déporté
    boisage_ml: float


@dataclass(frozen=True)
class Geometrie:
    toiles: tuple[Toile, ...]

    @property
    def surface_m2(self) -> float:
        return sum(t.surface_m2 for t in self.toiles)

    @property
    def lineaire_m(self) -> float:
        return sum(t.lineaire_m for t in self.toiles)

    @property
    def fixation_ml(self) -> float:
        return sum(t.fixation_ml for t in self.toiles)

    @property
    def cadre_ml(self) -> float:
        return sum(t.cadre_ml for t in self.toiles)

    @property
    def boisage_ml(self) -> float:
        return sum(t.boisage_ml for t in self.toiles)

    @property
    def nb_pans(self) -> int:
        return sum(len(t.pans) for t in self.toiles)


def _pan(segments: list[Segment]) -> Pan:
    travees = [t for s in segments for t in s.travees]
    return Pan(
        longueur_m=sum(t.largeur_m for t in travees),
        surface_m2=sum(t.largeur_m * t.hauteur_toile_m for t in travees),
        hauteur_max_m=max(t.hauteur_toile_m for t in travees),
        hauteur_debut_m=travees[0].hauteur_toile_m,
        hauteur_fin_m=travees[-1].hauteur_toile_m,
    )


def _ecart_angle(a: float, b: float) -> float:
    return abs((b - a + 180.0) % 360.0 - 180.0)


def regrouper_pans(segments: list[Segment]) -> list[Pan]:
    """Réunit en un pan les segments qui se prolongent presque en ligne droite."""
    groupes: list[list[Segment]] = []
    for segment in segments:
        if groupes and _ecart_angle(groupes[-1][-1].direction_deg, segment.direction_deg) < ANGLE_MEME_PAN_DEG:
            groupes[-1].append(segment)
        else:
            groupes.append([segment])
    return [_pan(g) for g in groupes]


def toile_depuis_pans(pans: list[Pan], p: Parametres = PARAMETRES) -> Toile:
    """Grandeurs de calcul d'une toile (haut de la feuille « Chiffrage »)."""
    lineaire = sum(pan.longueur_m for pan in pans)
    perimetre = 2 * lineaire + pans[0].hauteur_debut_m + pans[-1].hauteur_fin_m

    nb_bandes = 0
    bandes_ml = 0.0
    for pan in pans:
        if pan.longueur_m > p.bande_seuil_m * (1 + p.bande_tolerance) + 1e-9:
            nombre = max(0, math.ceil(pan.longueur_m / p.bande_espacement_m - 1e-9) - 1)
            nb_bandes += nombre
            bandes_ml += nombre * pan.hauteur_max_m
    # Jonction entre deux pans jointifs : une bande, sur la hauteur du plus grand.
    jonctions_ml = 0.0
    for avant, apres in zip(pans, pans[1:]):
        nb_bandes += 1
        jonctions_ml += max(avant.hauteur_max_m, apres.hauteur_max_m)
    bandes_ml += jonctions_ml

    boisage_ml = sum(p.boisage_coef * 2 * (pan.longueur_m + pan.hauteur_max_m) for pan in pans)

    return Toile(
        pans=tuple(pans),
        surface_m2=sum(pan.surface_m2 for pan in pans),
        lineaire_m=lineaire,
        perimetre_ml=perimetre,
        bandes_ml=bandes_ml,
        nb_bandes=nb_bandes,
        fixation_ml=perimetre + bandes_ml,
        # Les bandes intermédiaires d'un pan long ne reçoivent pas de montant.
        cadre_ml=perimetre + jonctions_ml,
        boisage_ml=boisage_ml,
    )


def geometrie(toiles: list[list[Segment]], p: Parametres = PARAMETRES) -> Geometrie:
    resultat = Geometrie(
        toiles=tuple(toile_depuis_pans(regrouper_pans(segments), p) for segments in toiles if segments)
    )
    if not resultat.toiles:
        raise ImplantationImpossible("Aucun pan à chiffrer.")
    if resultat.lineaire_m > LINEAIRE_MAX_M + 0.5:
        raise ImplantationImpossible(f"Au-delà de {LINEAIRE_MAX_M:g} m de linéaire, une étude spécifique est nécessaire.")
    return resultat


def pans_trop_longs_pour_boisage(g: Geometrie, p: Parametres = PARAMETRES) -> int:
    # 5 mm de marge : les largeurs de travées arrivent arrondies du tracé.
    return sum(pan.longueur_m > p.boisage_longueur_pan_max_m + 0.005 for t in g.toiles for pan in t.pans)


def boisage_possible(g: Geometrie, p: Parametres = PARAMETRES) -> bool:
    """Un seul pan trop long rend l'option impossible pour toute la toile."""
    return pans_trop_longs_pour_boisage(g, p) == 0


def couts(
    g: Geometrie,
    solution: str,
    *,
    m1: bool = False,
    depose: bool = False,
    boisage: bool = False,
    p: Parametres = PARAMETRES,
) -> dict[str, float]:
    """Postes de la « Synthèse des coûts » du classeur, pour une solution."""
    surface = g.surface_m2
    fixation = g.fixation_ml
    bobines = math.ceil(p.sandow_coef * fixation / p.sandow_bobine_ml - 1e-9)
    postes = {
        "toile": surface * (p.bache_m1_m2 if m1 else p.bache_m2),
        "bandes": sum(t.bandes_ml for t in g.toiles) * p.bande_ml,
        "sandow": bobines * p.sandow_bobine_ml * p.sandow_ml,
        "sandow_livraison": p.sandow_livraison if bobines else 0.0,
        "toile_livraison": p.livraison_toile if surface > 0 else 0.0,
        "pose": max(surface * p.pose_m2, p.pose_minimum) if surface > 0 else 0.0,
    }
    if solution == SOLUTION_CADRE:
        cadre = g.cadre_ml
        postes["cadre_mise_a_disposition"] = cadre * p.cadre_mise_a_disposition_ml
        postes["cadre_pose"] = cadre * p.cadre_pose_ml
        postes["cadre_livraison"] = (
            p.cadre_livraison_petite if cadre <= p.cadre_livraison_seuil_ml + 1e-9 else p.cadre_livraison_grande
        )
        # La dépose du cadre, et de la toile avec lui, est toujours comprise.
        postes["depose"] = max(cadre * p.depose_cadre_ml + surface * p.depose_toile_m2, p.depose_minimum)
        return postes

    if boisage and boisage_possible(g, p):
        postes["boisage"] = g.boisage_ml * p.boisage_ml
        postes["boisage_livraison"] = (
            p.bois_livraison_petite if g.boisage_ml < p.bois_seuil_ml else p.bois_livraison_grande
        )
    if depose and surface > 0:
        postes["depose"] = max(surface * p.depose_toile_m2, p.depose_minimum)
    return postes


def _centaine_superieure(montant: float) -> float:
    """ARRONDI.SUP(montant ; -2) ; les résidus du calcul flottant sont ignorés."""
    return math.ceil(round(montant, 6) / 100 - 1e-9) * 100.0


def fourchette(total: float, p: Parametres = PARAMETRES) -> tuple[float, float]:
    """Borne basse : total arrondi à la centaine supérieure ; haute : basse + 10 %,
    arrondie elle aussi à la centaine supérieure."""
    basse = _centaine_superieure(total)
    return basse, _centaine_superieure(basse * (1 + p.ecart_haut))


def _arrondi_excel(valeur: float) -> float:
    """ARRONDI(valeur ; 0) du tableur : la demie s'éloigne de zéro."""
    return math.copysign(math.floor(abs(valeur) + 0.5 + 1e-9), valeur)


def budget_conseil(cout: float, c: Conseil = CONSEIL) -> float:
    """Budget de conseil cible pour un coût de réalisation."""
    if cout <= 0:
        return 0.0
    if cout <= c.cout_bas:
        return max(cout * c.taux_bas, c.minimum)
    if cout >= c.cout_haut:
        return cout * c.taux_haut
    bas = c.cout_bas * c.taux_bas
    haut = c.cout_haut * c.taux_haut
    return bas + (cout - c.cout_bas) * (haut - bas) / (c.cout_haut - c.cout_bas)


def repartition(budget: float, c: Conseil = CONSEIL) -> dict[str, float]:
    """Journées par poste, arrondies au quart (un quart au minimum).

    Déplacement et validation graphisme sont déduits du budget ; repérage,
    préparation et suivi sont au prorata du devis type ; l'étude reçoit le reste.
    """
    if budget <= 0:
        return {"reperage": 0.0, "etude": 0.0, "preparation": 0.0, "suivi": 0.0}
    forfaits = c.deplacement + c.validation_graphisme
    reste = max(0.0, budget - forfaits)
    poids_total = (
        c.jours_reperage + c.jours_etude + c.jours_preparation
    ) * c.journee_conseil + c.jours_suivi * c.journee_terrain

    def au_quart(montant: float, journee: float) -> float:
        return max(c.fraction_jour, _arrondi_excel(montant / journee / c.fraction_jour) * c.fraction_jour)

    def au_prorata(jours_type: float, journee: float) -> float:
        return au_quart(reste * jours_type * journee / poids_total, journee)

    jours = {
        "reperage": au_prorata(c.jours_reperage, c.journee_conseil),
        "preparation": au_prorata(c.jours_preparation, c.journee_conseil),
        "suivi": au_prorata(c.jours_suivi, c.journee_terrain),
    }
    autres = (jours["reperage"] + jours["preparation"]) * c.journee_conseil + jours["suivi"] * c.journee_terrain
    jours["etude"] = au_quart(budget - forfaits - autres, c.journee_conseil)
    return jours


# code : (groupe, titre, description), dans l'ordre du classeur.
_TEXTES_CONSEIL = {
    "reperage": ("conseil", "Repérage sur site", "Relevé de l'échafaudage et de son environnement."),
    "deplacement": ("conseil", "Déplacement", "Forfait."),
    "etude": (
        "conseil",
        "Étude",
        "Alternatives selon la configuration, simulation, plan d'exécution et calepinage des visuels. "
        "Livrable : bon pour fabrication.",
    ),
    "preparation": (
        "conseil",
        "Préparation du déploiement",
        "Cahier de pose : règles de sécurité, contraintes d'intervention et co-activité, protocole de prêt "
        "d'échafaudage, approvisionnements.",
    ),
    "validation_graphisme": (
        "conseil",
        "Validation graphisme",
        "Vérification de vos visuels et bon pour fabrication de la toile.",
    ),
    "validation_graphisme_suivante": (
        "conseil",
        "Validation graphisme, toiles supplémentaires",
        "La même vérification pour chaque toile en plus de la première.",
    ),
    "suivi": (
        "terrain",
        "Suivi de chantier",
        "Coordination des intervenants, présence sur site, bon de réception.",
    ),
    "enseigne": (
        "complement",
        "Demande d'enseigne temporaire",
        "Dossier préparé et déposé par Urbanize, relances comprises ; la ville délivre l'autorisation. "
        "Hors taxes et droits.",
    ),
    "remise_enseigne": ("complement", "Remise : demande d'enseigne temporaire offerte", ""),
    "frais_gestion": (
        "gestion",
        "Frais de gestion",
        "Urbanize règle les fournisseurs et prestataires : frais administratifs, bancaires et appel en "
        "trésorerie, sur le haut de la fourchette.",
    ),
}


def accompagnement(
    borne_basse: float,
    borne_haute: float,
    nb_toiles: int,
    options: "Options",
    c: Conseil = CONSEIL,
) -> dict:
    """Prestations Urbanize pour une solution, et ce qui est chiffré à part."""
    cout = borne_haute if c.base == "haute" else borne_basse
    jours = repartition(budget_conseil(cout, c), c)
    montants: dict[str, float] = {
        "reperage": jours["reperage"] * c.journee_conseil,
        "deplacement": c.deplacement,
        "etude": jours["etude"] * c.journee_conseil,
        "preparation": jours["preparation"] * c.journee_conseil,
        "validation_graphisme": c.validation_graphisme,
        "suivi": jours["suivi"] * c.journee_terrain,
    }
    if nb_toiles > 1:
        montants["validation_graphisme_suivante"] = c.validation_graphisme_suivante * (nb_toiles - 1)

    # Dit pour chaque solution, demandée ou non : le site affiche le résultat,
    # jamais la condition.
    enseigne_offerte = cout < c.pre_enseigne_offerte_sous
    if options.demande_enseigne:
        montants["enseigne"] = c.pre_enseigne
        if enseigne_offerte:
            montants["remise_enseigne"] = -c.pre_enseigne

    # Le graphisme n'a pas de tarif : défini avec le client et chiffré à part.
    a_chiffrer = ["Graphisme (conception, puis exécution)"] if options.graphisme else []

    if options.prise_en_charge_globale:
        montants["frais_gestion"] = borne_haute * c.frais_gestion

    lignes = [
        {
            "code": code,
            "groupe": groupe,
            "titre": titre,
            "description": description,
            "jours": jours.get(code),
            "montant": round(montants[code], 2),
        }
        for code, (groupe, titre, description) in _TEXTES_CONSEIL.items()
        if code in montants
    ]
    return {
        "lignes": lignes,
        "total": round(sum(l["montant"] for l in lignes), 2),
        "enseigne_offerte": enseigne_offerte,
        "a_chiffrer": a_chiffrer,
    }


def devis_urbanize(total_prestations: float, borne_haute: float, globale: bool, c: Conseil = CONSEIL) -> dict:
    """Devis émis par Urbanize et acompte ; le dispositif y entre en prise en charge globale."""
    ht = round(total_prestations + (borne_haute if globale else 0.0), 2)
    tva = round(ht * c.tva, 2)
    ttc = round(ht + tva, 2)
    return {
        "ht": ht,
        "tva": tva,
        "ttc": ttc,
        "acompte_ttc": round(ttc * c.acompte, 2),
        "comprend_dispositif": globale,
    }


def _comprend(solution: str, *, m1: bool, microperforee: bool, depose: bool, boisage: bool) -> list[str]:
    toile = "Toile " + ("microperforée" if microperforee else "pleine") + (", classée M1" if m1 else "")
    liste = [f"{toile}, confectionnée", "Fixations par sandow, livrées", "Livraison de la toile", "Pose de la toile"]
    if solution == SOLUTION_CADRE:
        liste += [
            "Cadre tubulaire déporté : mise à disposition, livraison et pose",
            "Dépose du cadre et de la toile",
        ]
        return liste
    if boisage:
        liste.append("Boisage (lambourdes 30 × 70) : fourniture et livraison, pose comprise avec la toile")
    if depose:
        liste.append("Dépose de la toile")
    return liste


@dataclass(frozen=True)
class Options:
    toile: str = "pleine"  # ou « microperforee » : même prix au mètre carré
    m1: bool = False
    demande_enseigne: bool = False
    graphisme: bool = False  # demandé par le client, chiffré à part
    prise_en_charge_globale: bool = False
    depose: bool = True  # solution 1 ; toujours comprise en solution 2
    boisage: bool = False  # solution 1


def devis_public(
    toiles: list[list[Segment]],
    options: Options,
    p: Parametres = PARAMETRES,
    c: Conseil = CONSEIL,
) -> dict:
    """Devis destiné au site : fourchettes et prix de vente, aucun prix d'achat."""
    g = geometrie(toiles, p)
    boisage_ok = boisage_possible(g, p)

    solutions = {}
    for solution in (SOLUTION_SANS_CADRE, SOLUTION_CADRE):
        sans_cadre = solution == SOLUTION_SANS_CADRE
        boisage = sans_cadre and options.boisage and boisage_ok
        depose = options.depose if sans_cadre else True
        total = sum(couts(g, solution, m1=options.m1, depose=depose, boisage=boisage, p=p).values())
        basse, haute = fourchette(total, p)
        prestations = accompagnement(basse, haute, len(g.toiles), options, c)
        # En prise en charge globale, le client ne s'engage plus sur une
        # fourchette : le montant est ferme, au haut de celle-ci.
        ferme = options.prise_en_charge_globale
        plancher = haute if ferme else basse
        # L'estimation reste lisible à côté de l'engagement : la fourchette, sans
        # les frais de gestion propres à la prise en charge.
        frais = sum(l["montant"] for l in prestations["lignes"] if l["code"] == "frais_gestion")
        estimation = round(prestations["total"] - frais, 2)
        solutions[solution] = {
            "dispositif": {
                "fourchette_basse": basse,
                "fourchette_haute": haute,
                "montant_ferme": haute if ferme else None,
                "comprend": _comprend(
                    solution,
                    m1=options.m1,
                    microperforee=options.toile == "microperforee",
                    depose=depose,
                    boisage=boisage,
                ),
                "depose": depose,
                "boisage": boisage,
            },
            "accompagnement": prestations,
            "devis_urbanize": devis_urbanize(prestations["total"], haute, options.prise_en_charge_globale, c),
            "total": {
                "bas": round(plancher + prestations["total"], 2),
                "haut": round(haute + prestations["total"], 2),
                "ferme": ferme,
            },
            "estimation": {
                "accompagnement": estimation,
                "bas": round(basse + estimation, 2),
                "haut": round(haute + estimation, 2),
            },
        }

    return {
        "geometrie": {
            "surface_m2": round(g.surface_m2, 1),
            "lineaire_m": round(g.lineaire_m, 2),
            "fixation_ml": round(g.fixation_ml, 1),
            "cadre_ml": round(g.cadre_ml, 1),
            "nb_pans": g.nb_pans,
            "nb_toiles": len(g.toiles),
        },
        "boisage": {
            "disponible": boisage_ok,
            "longueur_pan_max_m": p.boisage_longueur_pan_max_m,
            "pans_trop_longs": pans_trop_longs_pour_boisage(g, p),
        },
        "tarifs_options": {
            "demande_enseigne": c.pre_enseigne,
        },
        "frais_gestion": c.frais_gestion,
        "taux_acompte": c.acompte,
        "solutions": solutions,
    }
