"""The live server must not publish its API reference."""

import os
import subprocess
import sys

import pytest

_CHECK = "from app.main import app; print(app.openapi_url, app.docs_url, app.redoc_url)"


@pytest.mark.parametrize(
    ("env", "hidden"),
    [({"APP_ENV": "production"}, True), ({"RENDER": "true"}, True), ({}, False)],
)
def test_api_reference_only_while_developing(env: dict, hidden: bool) -> None:
    base = {k: v for k, v in os.environ.items() if k != "RENDER"} | {"APP_ENV": "development", "SECRET_KEY": "x" * 48}
    out = subprocess.run([sys.executable, "-c", _CHECK], env=base | env, capture_output=True, text=True, check=True)
    assert (out.stdout.split() == ["None"] * 3) is hidden
