"""Notes tool router — CRUD over its own table.

Everything here is ordinary FastAPI. The platform supplies auth, RBAC, audit and
the route prefix (/api/tools/notes) from manifest.json.

`/_undeclared` is intentionally NOT in manifest.json: it exists to prove that an
endpoint a tool forgets to declare is rejected before it can leak data.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user
from app.infrastructure.database import get_db, utcnow

from .models import Note

router = APIRouter()


class NoteIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = ""


class NoteOut(BaseModel):
    id: int
    title: str
    body: str
    owner: str
    created_at: str


def _out(note: Note) -> NoteOut:
    return NoteOut(
        id=note.id,
        title=note.title,
        body=note.body,
        owner=note.owner,
        created_at=note.created_at.isoformat() if note.created_at else "",
    )


@router.get("/notes")
async def list_notes(
    db: AsyncSession = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    result = await db.execute(
        select(Note).where(Note.deleted_at.is_(None)).order_by(Note.id.desc())
    )
    return {"data": [_out(n) for n in result.scalars().all()]}


@router.post("/notes", status_code=status.HTTP_201_CREATED)
async def create_note(
    body: NoteIn,
    db: AsyncSession = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    note = Note(title=body.title, body=body.body, owner=user["username"])
    db.add(note)
    await db.flush()
    await db.refresh(note)
    return {"data": _out(note)}


@router.get("/notes/{note_id}")
async def get_note(note_id: int, db: AsyncSession = Depends(get_db)):
    note = await db.get(Note, note_id)
    if note is None or note.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "note not found")
    return {"data": _out(note)}


@router.delete("/notes/{note_id}")
async def delete_note(note_id: int, db: AsyncSession = Depends(get_db)):
    note = await db.get(Note, note_id)
    if note is None or note.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "note not found")
    note.deleted_at = utcnow()  # soft delete: audit trails stay intact
    return {"data": {"deleted": note_id}}


@router.get("/_undeclared")
async def undeclared():
    """Reachable in code, forbidden by the platform. This is the RBAC proof."""
    return {"data": {"leak": "if you can read this, deny-by-default is broken"}}
