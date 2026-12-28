from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import and_, distinct, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import Principal, get_current_principal
from app.db.session import get_db
from app.models.graph import GraphEdge, GraphEvidence, GraphNode
from app.models.library import (
    FollowedResearcher,
    PaperFolder,
    PaperFolderItem,
    PaperNote,
    PaperUserState,
)
from app.models.paper import Paper
from app.schemas.library import (
    FollowedResearcherRead,
    PaperFolderCreate,
    PaperFolderRead,
    PaperFolderUpdate,
    PaperNoteCreate,
    PaperNoteRead,
    PaperNoteUpdate,
    PaperStateRead,
    PaperStateUpdate,
    ResearcherEvidenceRead,
    ResearchFeedItem,
)
from app.services.library_service import serialize_papers_with_library_state

router = APIRouter(prefix="/library", tags=["private library"])


def _get_paper(db: Session, paper_id: int, principal: Principal) -> Paper:
    paper = db.scalar(
        select(Paper).where(
            Paper.id == paper_id,
            Paper.tenant_id == principal.tenant_id,
        )
    )
    if paper is None:
        raise HTTPException(status_code=404, detail="Paper not found.")
    return paper


def _owned_folder(db: Session, folder_id: int, principal: Principal) -> PaperFolder:
    folder = db.scalar(
        select(PaperFolder).where(
            PaperFolder.id == folder_id,
            PaperFolder.tenant_id == principal.tenant_id,
            PaperFolder.user_id == principal.user_id,
        )
    )
    if folder is None:
        raise HTTPException(status_code=404, detail="Folder not found.")
    return folder


def _folder_payloads(db: Session, folders: list[PaperFolder]) -> list[dict]:
    if not folders:
        return []

    folder_ids = [folder.id for folder in folders]
    paper_rows = db.execute(
        select(PaperFolderItem.folder_id, PaperFolderItem.paper_id)
        .where(PaperFolderItem.folder_id.in_(folder_ids))
        .order_by(
            PaperFolderItem.folder_id,
            PaperFolderItem.created_at,
            PaperFolderItem.paper_id,
        )
    ).all()
    paper_ids_by_folder: dict[int, list[int]] = {folder_id: [] for folder_id in folder_ids}
    for folder_id, paper_id in paper_rows:
        paper_ids_by_folder[folder_id].append(paper_id)

    return [
        {
            "id": folder.id,
            "name": folder.name,
            "color": folder.color,
            "parent_id": folder.parent_id,
            "paper_count": len(paper_ids_by_folder[folder.id]),
            "paper_ids": paper_ids_by_folder[folder.id],
            "created_at": folder.created_at,
        }
        for folder in folders
    ]


def _folder_payload(db: Session, folder: PaperFolder) -> dict:
    return _folder_payloads(db, [folder])[0]


def _researcher_rows(db: Session, principal: Principal):
    return db.execute(
        select(
            GraphNode.id,
            GraphNode.canonical_name,
            func.count(distinct(GraphEvidence.paper_id)).label("paper_count"),
        )
        .join(
            GraphEdge,
            and_(
                GraphEdge.source_id == GraphNode.id,
                GraphEdge.relation_type == "AUTHORS",
            ),
        )
        .join(GraphEvidence, GraphEvidence.edge_id == GraphEdge.id)
        .join(Paper, Paper.id == GraphEvidence.paper_id)
        .where(
            GraphNode.tenant_id == principal.tenant_id,
            GraphNode.entity_type == "Author",
            Paper.tenant_id == principal.tenant_id,
        )
        .group_by(GraphNode.id, GraphNode.canonical_name)
        .order_by(func.count(distinct(GraphEvidence.paper_id)).desc(), GraphNode.canonical_name)
        .limit(500)
    ).all()


def _researcher_payload(
    researcher_id: int,
    name: str,
    paper_count: int,
    followed_at: datetime | None,
) -> dict:
    return {
        "id": researcher_id,
        "name": name,
        "paper_count": paper_count,
        "followed": followed_at is not None,
        "followed_at": followed_at,
    }


@router.patch("/papers/{paper_id}/state", response_model=PaperStateRead)
def update_paper_state(
    paper_id: int,
    request: PaperStateUpdate,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    _get_paper(db, paper_id, principal)
    fields = request.model_fields_set
    if not fields:
        raise HTTPException(status_code=422, detail="At least one paper state field is required.")
    if any(request.model_dump().get(field) is None for field in fields if field != "feedback"):
        raise HTTPException(status_code=422, detail="Read and saved states must be true or false.")

    state = db.scalar(
        select(PaperUserState).where(
            PaperUserState.tenant_id == principal.tenant_id,
            PaperUserState.user_id == principal.user_id,
            PaperUserState.paper_id == paper_id,
        )
    )
    if state is None:
        state = PaperUserState(
            tenant_id=principal.tenant_id,
            user_id=principal.user_id,
            paper_id=paper_id,
        )
        db.add(state)
    now = datetime.now(timezone.utc)
    if "is_read" in fields:
        state.read_at = now if request.is_read else None
    if "is_saved" in fields:
        state.saved_at = now if request.is_saved else None
    if "feedback" in fields:
        state.feedback = request.feedback
    db.commit()
    return {
        "paper_id": paper_id,
        "is_read": state.read_at is not None,
        "is_saved": state.saved_at is not None,
        "feedback": state.feedback,
    }


@router.get("/papers/{paper_id}/notes", response_model=list[PaperNoteRead])
def list_paper_notes(
    paper_id: int,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    _get_paper(db, paper_id, principal)
    return list(db.scalars(
        select(PaperNote)
        .where(
            PaperNote.tenant_id == principal.tenant_id,
            PaperNote.user_id == principal.user_id,
            PaperNote.paper_id == paper_id,
        )
        .order_by(PaperNote.updated_at.desc(), PaperNote.id.desc())
    ).all())


@router.post(
    "/papers/{paper_id}/notes",
    response_model=PaperNoteRead,
    status_code=status.HTTP_201_CREATED,
)
def create_paper_note(
    paper_id: int,
    request: PaperNoteCreate,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    _get_paper(db, paper_id, principal)
    note = PaperNote(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        paper_id=paper_id,
        text=request.text.strip(),
    )
    if not note.text:
        raise HTTPException(status_code=422, detail="Note text cannot be blank.")
    db.add(note)
    db.commit()
    db.refresh(note)
    return note


@router.patch("/notes/{note_id}", response_model=PaperNoteRead)
def update_paper_note(
    note_id: int,
    request: PaperNoteUpdate,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    note = db.scalar(
        select(PaperNote).where(
            PaperNote.id == note_id,
            PaperNote.tenant_id == principal.tenant_id,
            PaperNote.user_id == principal.user_id,
        )
    )
    if note is None:
        raise HTTPException(status_code=404, detail="Note not found.")
    text = request.text.strip()
    if not text:
        raise HTTPException(status_code=422, detail="Note text cannot be blank.")
    note.text = text
    note.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(note)
    return note


@router.delete("/notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_paper_note(
    note_id: int,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    note = db.scalar(
        select(PaperNote).where(
            PaperNote.id == note_id,
            PaperNote.tenant_id == principal.tenant_id,
            PaperNote.user_id == principal.user_id,
        )
    )
    if note is None:
        raise HTTPException(status_code=404, detail="Note not found.")
    db.delete(note)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/folders", response_model=list[PaperFolderRead])
def list_folders(
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    folders = db.scalars(
        select(PaperFolder)
        .where(
            PaperFolder.tenant_id == principal.tenant_id,
            PaperFolder.user_id == principal.user_id,
        )
        .order_by(PaperFolder.name, PaperFolder.id)
    ).all()
    return _folder_payloads(db, folders)


@router.post(
    "/folders",
    response_model=PaperFolderRead,
    status_code=status.HTTP_201_CREATED,
)
def create_folder(
    request: PaperFolderCreate,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    name = request.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Folder name cannot be blank.")
    folder = PaperFolder(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        name=name,
        color=request.color.strip(),
        parent_id=request.parent_id,
    )
    if not folder.color:
        raise HTTPException(status_code=422, detail="Folder color cannot be blank.")
    if request.parent_id is not None:
        _owned_folder(db, request.parent_id, principal)
    db.add(folder)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="A folder with this name already exists.") from None
    db.refresh(folder)
    return _folder_payload(db, folder)


@router.patch("/folders/{folder_id}", response_model=PaperFolderRead)
def update_folder(
    folder_id: int,
    request: PaperFolderUpdate,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    folder = _owned_folder(db, folder_id, principal)
    if not request.model_fields_set:
        raise HTTPException(status_code=422, detail="At least one folder field is required.")
    if "name" in request.model_fields_set:
        name = (request.name or "").strip()
        if not name:
            raise HTTPException(status_code=422, detail="Folder name cannot be blank.")
        folder.name = name
    if "color" in request.model_fields_set:
        color = (request.color or "").strip()
        if not color:
            raise HTTPException(status_code=422, detail="Folder color cannot be blank.")
        folder.color = color
    if "parent_id" in request.model_fields_set:
        if request.parent_id == folder.id:
            raise HTTPException(status_code=422, detail="A folder cannot contain itself.")
        parent_id = request.parent_id
        visited: set[int] = set()
        while parent_id is not None:
            if parent_id == folder.id:
                raise HTTPException(status_code=422, detail="A folder cannot be moved into its descendant.")
            if parent_id in visited:
                raise HTTPException(status_code=409, detail="The folder hierarchy contains a cycle.")
            visited.add(parent_id)
            parent = _owned_folder(db, parent_id, principal)
            parent_id = parent.parent_id
        folder.parent_id = request.parent_id
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="A folder with this name already exists.") from None
    db.refresh(folder)
    return _folder_payload(db, folder)


@router.delete("/folders/{folder_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_folder(
    folder_id: int,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    folder = _owned_folder(db, folder_id, principal)
    db.delete(folder)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put(
    "/folders/{folder_id}/papers/{paper_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def add_paper_to_folder(
    folder_id: int,
    paper_id: int,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    folder = _owned_folder(db, folder_id, principal)
    _get_paper(db, paper_id, principal)
    item = db.scalar(
        select(PaperFolderItem).where(
            PaperFolderItem.folder_id == folder.id,
            PaperFolderItem.paper_id == paper_id,
        )
    )
    if item is None:
        db.add(PaperFolderItem(
            tenant_id=principal.tenant_id,
            user_id=principal.user_id,
            folder_id=folder.id,
            paper_id=paper_id,
        ))
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "/folders/{folder_id}/papers/{paper_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_paper_from_folder(
    folder_id: int,
    paper_id: int,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    folder = _owned_folder(db, folder_id, principal)
    item = db.scalar(
        select(PaperFolderItem).where(
            PaperFolderItem.tenant_id == principal.tenant_id,
            PaperFolderItem.user_id == principal.user_id,
            PaperFolderItem.folder_id == folder.id,
            PaperFolderItem.paper_id == paper_id,
        )
    )
    if item is not None:
        db.delete(item)
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/researchers", response_model=list[FollowedResearcherRead])
def list_researchers(
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    follows = {
        item.researcher_id: item.created_at
        for item in db.scalars(
            select(FollowedResearcher).where(
                FollowedResearcher.tenant_id == principal.tenant_id,
                FollowedResearcher.user_id == principal.user_id,
            )
        ).all()
    }
    return [
        _researcher_payload(researcher_id, name, paper_count, follows.get(researcher_id))
        for researcher_id, name, paper_count in _researcher_rows(db, principal)
    ]


@router.put(
    "/researchers/{researcher_id}/follow",
    response_model=FollowedResearcherRead,
)
def follow_researcher(
    researcher_id: int,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    researcher = next(
        (
            item for item in _researcher_rows(db, principal)
            if item.id == researcher_id
        ),
        None,
    )
    if researcher is None:
        raise HTTPException(status_code=404, detail="Researcher not found in this workspace.")
    follow = db.scalar(
        select(FollowedResearcher).where(
            FollowedResearcher.tenant_id == principal.tenant_id,
            FollowedResearcher.user_id == principal.user_id,
            FollowedResearcher.researcher_id == researcher_id,
        )
    )
    if follow is None:
        follow = FollowedResearcher(
            tenant_id=principal.tenant_id,
            user_id=principal.user_id,
            researcher_id=researcher_id,
        )
        db.add(follow)
        db.commit()
        db.refresh(follow)
    return _researcher_payload(
        researcher.id,
        researcher.canonical_name,
        researcher.paper_count,
        follow.created_at,
    )


@router.delete(
    "/researchers/{researcher_id}/follow",
    status_code=status.HTTP_204_NO_CONTENT,
)
def unfollow_researcher(
    researcher_id: int,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    follow = db.scalar(
        select(FollowedResearcher).where(
            FollowedResearcher.tenant_id == principal.tenant_id,
            FollowedResearcher.user_id == principal.user_id,
            FollowedResearcher.researcher_id == researcher_id,
        )
    )
    if follow is not None:
        db.delete(follow)
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/feed", response_model=list[ResearchFeedItem])
def followed_researcher_feed(
    limit: int = 20,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    if not 1 <= limit <= 100:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 100.")
    followed_ids = db.scalars(
        select(FollowedResearcher.researcher_id).where(
            FollowedResearcher.tenant_id == principal.tenant_id,
            FollowedResearcher.user_id == principal.user_id,
        )
    ).all()
    if not followed_ids:
        return []
    paper_rows = db.execute(
        select(Paper.id, Paper.created_at)
        .join(GraphEvidence, GraphEvidence.paper_id == Paper.id)
        .join(GraphEdge, GraphEdge.id == GraphEvidence.edge_id)
        .where(
            Paper.tenant_id == principal.tenant_id,
            GraphEdge.relation_type == "AUTHORS",
            GraphEdge.source_id.in_(followed_ids),
        )
        .distinct()
        .order_by(Paper.created_at.desc(), Paper.id.desc())
        .limit(limit)
    ).all()
    paper_ids = [row.id for row in paper_rows]
    if not paper_ids:
        return []
    papers = db.scalars(
        select(Paper)
        .where(Paper.id.in_(paper_ids), Paper.tenant_id == principal.tenant_id)
        .order_by(Paper.created_at.desc(), Paper.id.desc())
    ).all()
    author_rows = db.execute(
        select(
            GraphEvidence.paper_id,
            GraphNode.canonical_name,
            GraphEvidence.page,
            GraphEvidence.text,
        )
        .join(GraphEdge, GraphEdge.id == GraphEvidence.edge_id)
        .join(GraphNode, GraphNode.id == GraphEdge.source_id)
        .where(
            GraphEvidence.paper_id.in_(paper_ids),
            GraphEdge.relation_type == "AUTHORS",
            GraphEdge.source_id.in_(followed_ids),
            GraphNode.tenant_id == principal.tenant_id,
            GraphNode.entity_type == "Author",
        )
    ).all()
    authors_by_paper: dict[int, set[str]] = {}
    provenance_by_paper: dict[int, list[ResearcherEvidenceRead]] = {}
    for paper_id, name, page, text in author_rows:
        authors_by_paper.setdefault(paper_id, set()).add(name)
        provenance_by_paper.setdefault(paper_id, []).append(
            ResearcherEvidenceRead(author=name, page=page, text=text)
        )
    paper_payloads = serialize_papers_with_library_state(
        db,
        list(papers),
        principal.tenant_id,
        principal.user_id,
    )
    return [
        {
            **payload,
            "recommended_by": sorted(authors_by_paper.get(paper.id, set())),
            "provenance": provenance_by_paper.get(paper.id, []),
        }
        for paper, payload in zip(papers, paper_payloads)
    ]


