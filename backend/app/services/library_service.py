from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.library import PaperFolderItem, PaperUserState
from app.models.paper import Paper
from app.schemas.paper import PaperRead


def serialize_papers_with_library_state(
    db: Session,
    papers: list[Paper],
    tenant_id: int,
    user_id: int,
) -> list[dict]:
    if not papers:
        return []
    paper_ids = [paper.id for paper in papers]
    states = db.scalars(
        select(PaperUserState).where(
            PaperUserState.tenant_id == tenant_id,
            PaperUserState.user_id == user_id,
            PaperUserState.paper_id.in_(paper_ids),
        )
    ).all()
    states_by_paper = {state.paper_id: state for state in states}
    folder_rows = db.execute(
        select(PaperFolderItem.paper_id, PaperFolderItem.folder_id).where(
            PaperFolderItem.tenant_id == tenant_id,
            PaperFolderItem.user_id == user_id,
            PaperFolderItem.paper_id.in_(paper_ids),
        )
    ).all()
    folders_by_paper: dict[int, list[int]] = {}
    for paper_id, folder_id in folder_rows:
        folders_by_paper.setdefault(paper_id, []).append(folder_id)

    payloads = []
    for paper in papers:
        state = states_by_paper.get(paper.id)
        payload = PaperRead.model_validate(paper).model_dump()
        payload.update({
            "is_read": bool(state and state.read_at),
            "is_saved": bool(state and state.saved_at),
            "feedback": state.feedback if state else None,
            "folder_ids": folders_by_paper.get(paper.id, []),
        })
        payloads.append(payload)
    return payloads
