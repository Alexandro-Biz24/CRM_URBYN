from fastapi import APIRouter

from app.api.v1.endpoints import (
    account_orders,
    admin,
    auth,
    client_orders_v2,
    client_portal,
    clients,
    clients_v2,
    documents,
    echafaudage,
    facade,
    metrics,
    ombrage,
    pricing,
    supplier_portal,
    supplier_shipping_payment,
    suppliers,
    suppliers_offers_v2,
    suppliers_v2,
)


api_router = APIRouter()

api_router.include_router(auth.router, prefix="/auth", tags=["auth"])

api_router.include_router(admin.router, prefix="/admin", tags=["admin"])
api_router.include_router(pricing.router, prefix="/pricing", tags=["pricing"])
# Solutions d'ombrage : hypothèses, chiffrage patio et demandes avec photos
api_router.include_router(ombrage.router, prefix="/ombrage", tags=["ombrage"])
# Habillage d'échafaudage : chiffrage et demandes de devis
api_router.include_router(echafaudage.router, prefix="/echafaudage", tags=["echafaudage"])

# Habillage de façade : demandes de devis (rue et mur)
api_router.include_router(facade.router, prefix="/facade", tags=["facade"])

# Métriques internes & fournisseur (dashboards)
api_router.include_router(metrics.router, prefix="/metrics", tags=["metrics"])

# Gestion des comptes fournisseurs (inscription, futur CRUD, etc.)
api_router.include_router(
    suppliers.router,
    prefix="/suppliers",
    tags=["suppliers"],
)

# V2 fournisseurs (split company existante / nouvelle company)
api_router.include_router(
    suppliers_v2.router,
    prefix="/suppliers/v2",
    tags=["suppliers-v2"],
)
api_router.include_router(
    suppliers_offers_v2.router,
    prefix="/suppliers/v2",
    tags=["suppliers-v2"],
)

# Gestion des comptes client (inscription, futur CRUD, etc.)
api_router.include_router(
    clients.router,
    prefix="/clients",
    tags=["clients"],
)

# V2 client entreprise (split company existante / nouvelle company)
api_router.include_router(
    clients_v2.router,
    prefix="/clients/v2",
    tags=["clients-v2"],
)

api_router.include_router(
    client_orders_v2.router,
    prefix="/clients/v2",
    tags=["clients-orders-v2"],
)

api_router.include_router(
    client_portal.router,
    prefix="/client-portal",
    tags=["client-portal"],
)

api_router.include_router(
    documents.router,
    prefix="/documents",
    tags=["documents"],
)

api_router.include_router(
    supplier_portal.router,
    prefix="/supplier-portal",
    tags=["supplier-portal"],
)

api_router.include_router(
    supplier_shipping_payment.router,
    prefix="/supplier-portal",
    tags=["supplier-portal"],
)

api_router.include_router(
    account_orders.router,
    prefix="",
    tags=["account-orders"],
)

