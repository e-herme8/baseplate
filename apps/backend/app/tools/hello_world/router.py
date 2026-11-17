"""Hello World tool.

Note what is NOT here: no auth code, no audit code, no route registration.
The platform mounts this router and enforces manifest.api_endpoints for you.
"""

from fastapi import APIRouter

router = APIRouter()


@router.get("/greet")
async def greet(name: str = "world"):
    return {"data": {"message": f"Hello, {name}!"}}


@router.get("/secret")
async def secret():
    return {"data": {"message": "You hold hello-world:admin"}}
