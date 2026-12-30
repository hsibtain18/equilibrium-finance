from fastapi import APIRouter

from app.api.v1 import (
    accounts,
    admin_config,
    admin_data,
    ai,
    auth,
    budgets,
    categories,
    friends,
    groups,
    health,
    home,
    imports,
    ious,
    merchants,
    manage,
    my_data,
    onboarding,
    people,
    plan,
    platform,
    receipts,
    recurring,
    reports,
    savings,
    settings,
    social,
    transactions,
    transfers,
)

api_router = APIRouter()
api_router.include_router(health.router, tags=["health"])
api_router.include_router(auth.router)
api_router.include_router(my_data.router)
api_router.include_router(manage.router)
api_router.include_router(social.router)
api_router.include_router(admin_config.router)
api_router.include_router(admin_data.router)
api_router.include_router(accounts.router)
api_router.include_router(categories.router)
api_router.include_router(transactions.router)
api_router.include_router(imports.router)
api_router.include_router(transfers.router)
api_router.include_router(people.router)
api_router.include_router(friends.router)
api_router.include_router(ious.router)
api_router.include_router(groups.router)
api_router.include_router(budgets.router)
api_router.include_router(savings.router)
api_router.include_router(platform.router)
api_router.include_router(settings.router)
api_router.include_router(onboarding.router)
api_router.include_router(receipts.router)
api_router.include_router(recurring.router)
api_router.include_router(ai.router)
api_router.include_router(merchants.router)
api_router.include_router(home.router)
api_router.include_router(reports.router)
api_router.include_router(plan.router)
