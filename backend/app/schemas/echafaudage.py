from typing import Annotated, Literal

from pydantic import BaseModel, EmailStr, Field, StringConstraints, model_validator

from app.services.echafaudage_chiffrage import LINEAIRE_MAX_M

# Bornes de saisie, alignées sur celles du tracé côté site.
HAUTEUR_MIN_M = 2.0
HAUTEUR_MAX_M = 40.0
TOILE_MIN_M = 0.5
SEGMENTS_MAX = 60

Coordonnee = Annotated[float, Field(ge=-2000, le=2000, allow_inf_nan=False)]


class TraveeIn(BaseModel):
    largeur: float = Field(gt=0, le=6, allow_inf_nan=False)
    # Mesures prises depuis le sol.
    hauteur: float = Field(ge=HAUTEUR_MIN_M, le=HAUTEUR_MAX_M, allow_inf_nan=False)
    bas: float = Field(ge=0, le=HAUTEUR_MAX_M, allow_inf_nan=False)
    sommet: float = Field(gt=0, le=HAUTEUR_MAX_M, allow_inf_nan=False)

    @model_validator(mode="after")
    def _toile_coherente(self):
        if self.sommet - self.bas < TOILE_MIN_M - 1e-3 or self.sommet > self.hauteur + 1e-3:
            raise ValueError("Toile incohérente avec la hauteur de l'échafaudage.")
        return self


class SegmentIn(BaseModel):
    x1: Coordonnee
    y1: Coordonnee
    x2: Coordonnee
    y2: Coordonnee
    travees: list[TraveeIn] = Field(min_length=1, max_length=320)


class OptionsIn(BaseModel):
    toile: Literal["pleine", "microperforee"]
    m1: bool = False
    demande_enseigne: bool = False
    graphisme: bool = False
    prise_en_charge_globale: bool = False
    depose: bool = True
    boisage: bool = False


class DevisRequest(BaseModel):
    # Chaque élément est une partie continue du linéaire, donc une toile.
    toiles: list[Annotated[list[SegmentIn], Field(min_length=1, max_length=SEGMENTS_MAX)]] = Field(
        min_length=1, max_length=SEGMENTS_MAX
    )
    options: OptionsIn

    @model_validator(mode="after")
    def _taille_raisonnable(self):
        segments = [s for toile in self.toiles for s in toile]
        if len(segments) > SEGMENTS_MAX:
            raise ValueError("Trop de pans.")
        if sum(t.largeur for s in segments for t in s.travees) > LINEAIRE_MAX_M + 0.5:
            raise ValueError("Linéaire trop long.")
        return self


class Contact(BaseModel):
    prenom: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    nom: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    email: EmailStr
    telephone: Annotated[str, StringConstraints(strip_whitespace=True, min_length=6, max_length=30)]
    societe: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] = ""
    message: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] = ""


class Chantier(BaseModel):
    """Adresse de l'échafaudage à habiller."""

    adresse: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]
    complement: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""
    code_postal: Annotated[str, StringConstraints(strip_whitespace=True, min_length=4, max_length=12)]
    ville: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    pays: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=60)] = "France"


class Demande(DevisRequest):
    solution: Literal["sans-cadre", "cadre-deporte"]
    contact: Contact
    chantier: Chantier
    # Description libre du projet.
    description_projet: Annotated[str, StringConstraints(strip_whitespace=True, max_length=3000)] = ""
    # Projet graphique, utile seulement avec l'option Graphisme.
    description_graphique: Annotated[str, StringConstraints(strip_whitespace=True, max_length=3000)] = ""
