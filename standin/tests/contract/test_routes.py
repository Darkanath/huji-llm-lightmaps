"""The requests the stand-in answers are exactly those of ``openapi.json``.

The one contract test that looks at the application instead of calling it: which requests a
service answers cannot be listed through the contract. It is skipped for another backend.
"""

import pytest
from fastapi.routing import APIRoute

from tests.contract.conftest import OPENAPI, Backend

METHODS = {"get", "put", "post", "delete", "options", "head", "patch", "trace"}
"""The keys of a path of an OpenAPI document that are requests."""


def contract_requests() -> set[tuple[str, str]]:
    return {
        (method.upper(), path)
        for path, item in OPENAPI["paths"].items()
        for method in item
        if method in METHODS
    }


def test_the_contract_has_requests() -> None:
    assert ("GET", "/api/v1/settings") in contract_requests()


@pytest.mark.xfail(
    strict=True,
    reason="routes are added task by task; the last one, cancel, arrives in T095",
)
def test_the_routes_are_exactly_those_of_the_contract(backend: Backend) -> None:
    if backend.application is None:
        pytest.skip("the routes of another backend cannot be listed")
    served = set[tuple[str, str]]()
    for route in backend.application.routes:
        # Every route must be one FastAPI describes, so that nothing is served unseen.
        assert isinstance(route, APIRoute), route
        served |= {(method, route.path) for method in route.methods or ()}

    assert served == contract_requests()


def test_no_route_is_outside_the_contract(backend: Backend) -> None:
    """Passes from the first route on, so a route the contract lacks is caught at once."""
    if backend.application is None:
        pytest.skip("the routes of another backend cannot be listed")
    served = {
        (method, route.path)
        for route in backend.application.routes
        if isinstance(route, APIRoute)
        for method in route.methods or ()
    }

    assert served
    assert served <= contract_requests()
    assert len(served) == len(backend.application.routes)
