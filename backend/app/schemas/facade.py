from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.schemas.echafaudage import Chantier, Contact

# Bornes de saisie, alignées sur celles de la description côté site.
LARGEUR_MIN_M = 0.5
LARGEUR_MAX_M = 100.0
HAUTEUR_MIN_M = 0.5
HAUTEUR_MAX_M = 40.0
FACADES_MAX = 1
PORTES_MAX = 10
# Largeurs standard, en mètres : une porte double fait deux portes simples.
# La porte sur mesure est une porte double ; sa hauteur est saisie.
LARGEUR_PORTE_M = {"simple": 1.0, "double": 2.0, "surmesure": 2.0}
# Une palissade (habillage de rue) mesure 2 m au moins. Aucune porte ne la dépasse.
HAUTEUR_PALISSADE_MIN_M = 2.0
# Hauteur d'une porte simple ou double, en mètres.
HAUTEUR_PORTE_M = 2.0
# Écart minimal entre deux portes (bord à bord), en mètres.
ESPACE_PORTES_MIN_M = 1.0


class PorteIn(BaseModel):
    """Porte d'un habillage de rue, posée au sol."""

    type: Literal["simple", "double", "surmesure"]
    # Saisie pour une porte sur mesure seulement ; imposée (2 m) pour une porte simple ou double.
    hauteur: float | None = Field(default=None, gt=0, le=HAUTEUR_MAX_M, allow_inf_nan=False)
    # Distance entre le bord gauche de la façade et celui de la porte.
    position: float = Field(ge=0, le=LARGEUR_MAX_M, allow_inf_nan=False)

    @model_validator(mode="after")
    def _hauteur(self):
        if self.type == "surmesure":
            if self.hauteur is None:
                raise ValueError("La hauteur d'une porte sur mesure est à indiquer.")
        else:
            self.hauteur = HAUTEUR_PORTE_M
        return self

    @property
    def largeur(self) -> float:
        return LARGEUR_PORTE_M[self.type]


class FacadeIn(BaseModel):
    """Une façade : un rectangle de toile, sans profondeur."""

    # « rue » : châssis en bois ; « mur » : châssis en profilé aluminium.
    type: Literal["rue", "mur"]
    nom: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] = ""
    largeur: float = Field(ge=LARGEUR_MIN_M, le=LARGEUR_MAX_M, allow_inf_nan=False)
    hauteur: float = Field(ge=HAUTEUR_MIN_M, le=HAUTEUR_MAX_M, allow_inf_nan=False)
    # Départ : hauteur du bas de la toile par rapport au sol ; 0 pour un habillage de rue.
    bas: float = Field(default=0, ge=0, le=HAUTEUR_MAX_M, allow_inf_nan=False)
    # Habillage de rue seulement.
    portes: list[PorteIn] = Field(default_factory=list, max_length=PORTES_MAX)

    @model_validator(mode="after")
    def _dans_les_limites(self):
        if self.bas + self.hauteur > HAUTEUR_MAX_M + 1e-3:
            raise ValueError("Toile trop haute.")
        if self.type == "rue" and self.hauteur < HAUTEUR_PALISSADE_MIN_M - 1e-3:
            raise ValueError("La palissade d'un habillage de rue mesure au moins 2 m de haut.")
        if self.type == "rue" and self.bas > 1e-3:
            raise ValueError("La toile d'un habillage de rue part obligatoirement du RDC.")
        if self.portes and self.type != "rue":
            raise ValueError("Seul un habillage de rue peut comporter des portes.")
        for porte in self.portes:
            if porte.hauteur > self.hauteur + 1e-3:
                raise ValueError("Une porte ne peut pas dépasser la hauteur de la palissade.")
            if porte.position + porte.largeur > self.largeur + 1e-3:
                raise ValueError("Une porte doit tenir dans la largeur de la façade.")
        ordonnees = sorted(self.portes, key=lambda p: p.position)
        for a, b in zip(ordonnees, ordonnees[1:]):
            if b.position < a.position + a.largeur + ESPACE_PORTES_MIN_M - 1e-3:
                raise ValueError("Deux portes doivent être espacées d'au moins 1 m.")
        return self


class OptionsFacadeIn(BaseModel):
    # Habillage de rue seulement : toile imprimée tendue sur un châssis en bois, ou panneaux
    # imprimés (sans bois, ni toile).
    support: Literal["toile", "panneau"] = "toile"
    toile: Literal["pleine", "microperforee"] | None = None
    m1: bool = False
    demande_enseigne: bool = False
    graphisme: bool = False

    @model_validator(mode="after")
    def _support(self):
        if self.support == "toile" and self.toile is None:
            raise ValueError("Le type de toile est à indiquer.")
        if self.support == "panneau":
            self.toile = None
            self.m1 = False
        return self


class DemandeFacade(BaseModel):
    facades: list[FacadeIn] = Field(min_length=1, max_length=FACADES_MAX)
    options: OptionsFacadeIn
    contact: Contact
    chantier: Chantier
    description_projet: Annotated[str, StringConstraints(strip_whitespace=True, max_length=3000)] = ""
    description_graphique: Annotated[str, StringConstraints(strip_whitespace=True, max_length=3000)] = ""

    @model_validator(mode="after")
    def _panneaux_pour_la_rue(self):
        if self.options.support == "panneau" and any(f.type != "rue" for f in self.facades):
            raise ValueError("Les panneaux imprimés ne concernent que l'habillage de rue.")
        return self
