"""Links in emails land here, then the phone opens the matching screen in the app."""

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

from app.api.v1.social import APP_SCHEME

router = APIRouter(include_in_schema=False)

_SCREENS = ("auth/register", "auth/login", "auth/setup", "friends/add", "home")


@router.get("/join/{path:path}")
def open_app(path: str, request: Request) -> RedirectResponse:
    screen = path.split("?", 1)[0].strip("/")
    allowed = any(screen == name or screen.startswith(name + "/") for name in _SCREENS)
    target = path.lstrip("/") if allowed else "auth/login"
    query = request.url.query
    if query and "?" not in target:
        target = f"{target}?{query}"
    return RedirectResponse(f"{APP_SCHEME}://{target}", status_code=302)
