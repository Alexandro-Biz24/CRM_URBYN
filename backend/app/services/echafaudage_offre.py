"""Devis échafaudage créé à la volée : prospect, opportunité, lignes, emails."""

from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Company, CompanyUser
from app.services.echafaudage_sheets import chiffrer_echafaudage
from app.services import sellsy_estimates as sellsy

logger = logging.getLogger(__name__)


def _lignes_devis(chiffrage: dict[str, Any], pose: str, description: str) -> tuple[list[dict[str, Any]], float]:
    montants = chiffrage["_lignes"][pose]
    tax_id = sellsy._tax_id()
    rows: list[dict[str, Any]] = [
        {
            "type": "comment",
            "text": "Habillage d'échafaudage. Montants hors taxes, sous réserve de repérage sur site.",
        },
        sellsy._single_row("Toile", 1, float(montants["toile"]), description, tax_id),
    ]
    if montants["etude"] > 0:
        rows.append(
            sellsy._single_row(
                "Étude et accompagnement",
                1,
                float(montants["etude"]),
                "Repérage, étude, préparation du déploiement et suivi.",
                tax_id,
            )
        )
    if montants["complement"] > 0:
        rows.append(
            sellsy._single_row(
                "Demande de pré-enseigne",
                1,
                float(montants["complement"]),
                "Demande d'autorisation de pré-enseigne, relances incluses.",
                tax_id,
            )
        )
    if montants["frais"] > 0:
        rows.append(
            sellsy._single_row(
                "Prise en charge globale",
                1,
                float(montants["frais"]),
                "Urbanize règle les fournisseurs. Frais de gestion.",
                tax_id,
            )
        )
    total = round(sum(float(montants[cle]) for cle in ("toile", "etude", "complement", "frais")), 2)
    return rows, total


def _opportunite(
    *,
    company: Company,
    company_id: int,
    contact_id: int | None,
    adresse: dict[str, Any],
    pose: str,
    total_ht: float,
) -> dict[str, Any]:
    zone = sellsy._zone_code(adresse.get("country"), adresse.get("postalCode"))
    client = sellsy._name_token(sellsy._real_company_name(company.company_name)) or "CLIENT"
    city = sellsy._name_token(str(adresse.get("city") or "")) or "VILLE"
    name = f"{zone}-{client}-{city}-ECHAFAUDAGE-{date.today().strftime('%Y%m')}"[:250]

    pipelines = sellsy._list_pages("/opportunities/pipelines")
    pipeline = next((row for row in pipelines if sellsy._fold(str(row.get("name") or "")).startswith("commercial")), None)
    if pipeline is None:
        raise sellsy.SellsyError("Pipeline Commercial introuvable dans Sellsy.")
    steps = sellsy._list_pages(f"/opportunities/pipelines/{int(pipeline['id'])}/steps")
    step = next(
        (
            row
            for row in steps
            if "qualif" in sellsy._fold(str(row.get("name") or "")) and str(row.get("name") or "").strip()[:1] == "2"
        ),
        None,
    )
    if step is None:
        step = next((row for row in steps if "qualif" in sellsy._fold(str(row.get("name") or ""))), None)
    if step is None:
        raise sellsy.SellsyError("Étape « 2- qualifié » introuvable dans le pipeline Commercial.")

    source_id = None
    for row in sellsy._list_pages("/opportunities/sources"):
        if sellsy._fold(str(row.get("name") or "")) == "urbyn":
            source_id = int(row["id"])
            break

    staff_id = None
    try:
        for row in sellsy._list_pages("/staffs"):
            first = sellsy._fold(str(row.get("first_name") or row.get("firstname") or ""))
            last = sellsy._fold(str(row.get("last_name") or row.get("lastname") or ""))
            if last == "rein" and first.startswith("stephane"):
                staff_id = int(row["id"])
                break
    except sellsy.SellsyError as exc:
        logger.warning("Collaborateur Sellsy illisible : %s", exc)

    solution = "Toile sans cadre" if pose == "sans-cadre" else "Toile sur cadre déporté"
    related: list[dict[str, Any]] = [{"type": "company", "id": company_id}]
    if contact_id:
        related.append({"type": "contact", "id": contact_id})
    payload: dict[str, Any] = {
        "name": name,
        "status": "open",
        "pipeline": int(pipeline["id"]),
        "step": int(step["id"]),
        "amount": sellsy._money(total_ht),
        "due_date": (date.today() + timedelta(days=21)).isoformat(),
        "related": related,
        "note": f"Habillage d'échafaudage. {solution}.\n{sellsy._delivery_note(adresse)}".strip()[:5000],
    }
    if source_id:
        payload["source"] = source_id
    if staff_id:
        payload["owner_id"] = staff_id
        payload["assigned_staff_ids"] = [staff_id]

    created = sellsy._api("POST", "/opportunities", payload)
    opportunity_id = int(created["id"])
    code = sellsy._code_opportunite(created if isinstance(created, dict) else {}, opportunity_id)
    try:
        fields = sellsy._api("POST", "/custom-fields/search?limit=100", {"filters": {"related_object": "opportunity"}})
        values = sellsy._custom_values(list(fields.get("data") or []), ["Facade/Echafaudage"], "")
        if values:
            sellsy._api("PUT", f"/opportunities/{opportunity_id}/custom-fields", values)
    except sellsy.SellsyError as exc:
        logger.warning("Champs opportunité échafaudage %s : %s", opportunity_id, exc)

    return {"id": opportunity_id, "number": code, "name": name, "staff_id": staff_id}


def emettre_devis_echafaudage(
    db: Session,
    *,
    user_id: int,
    first_name: str,
    last_name: str,
    email: str,
    phone: str | None,
    title: str | None,
    demande: dict[str, Any],
    pose: str,
    adresse: dict[str, Any],
    description: str,
) -> dict[str, Any]:
    if pose not in {"sans-cadre", "cadre-deporte"}:
        raise sellsy.SellsyError("La solution retenue est manquante.")
    chiffrage = chiffrer_echafaudage(demande)
    rows, total_ht = _lignes_devis(chiffrage, pose, description)

    company = db.scalars(
        select(Company)
        .join(CompanyUser, CompanyUser.company_tva_intra_com == Company.tva_intra_com)
        .where(CompanyUser.user_id == user_id)
        .options(selectinload(Company.addresses))
        .order_by(CompanyUser.id.desc())
    ).first()
    if company is None:
        raise sellsy.SellsyError("Aucune entreprise n'est rattachée à ce compte.")

    company_id = sellsy._find_or_create_prospect(company)
    contact_id = sellsy._ensure_main_contact(
        company_id,
        first_name=first_name,
        last_name=last_name,
        email=email,
        phone=phone,
        title=title,
    )
    sellsy._ensure_company_address(company_id, company, adresse)
    opportunity = _opportunite(
        company=company,
        company_id=company_id,
        contact_id=contact_id,
        adresse=adresse,
        pose=pose,
        total_ht=total_ht,
    )
    dossier = str(opportunity.get("number") or opportunity["id"])
    note = "\n".join(
        part
        for part in (
            f"Dossier {dossier}",
            sellsy._delivery_note(adresse),
            str(adresse.get("specialInstructions") or "").strip(),
        )
        if part
    )
    try:
        result = sellsy.issue_estimate(
            first_name=first_name,
            last_name=last_name,
            email=email,
            phone=phone,
            company_id=company_id,
            contact_id=contact_id,
            opportunity_id=int(opportunity["id"]),
            staff_id=opportunity.get("staff_id"),
            subject=sellsy._quote_subject(opportunity),
            note=note,
            intro="",
            product_rows=[],
            install_rows=[],
            catalogue=False,
            rows_pretes=rows,
            dossier=dossier,
        )
    except sellsy.SellsyError as exc:
        raise sellsy.SellsyError(
            f"Prospect et opportunité {opportunity.get('number')} créés. Devis non créé : {exc}"
        ) from exc

    if result.get("estimate_id"):
        sellsy._bind_estimate(
            int(opportunity["id"]),
            int(result["estimate_id"]),
            str(result.get("number") or ""),
            note=f"Devis {result.get('number') or ''}. Dossier {dossier}.",
        )
    result["opportunity"] = opportunity
    return result
