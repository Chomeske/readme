from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import models, schemas
from app.crud_helpers import get_or_create_user
from app.database import get_db

router = APIRouter(prefix="/reports", tags=["reports"])


@router.post("")
def create_report(payload: schemas.ReportIn, db: Session = Depends(get_db)):
    reporter = get_or_create_user(db, payload.reporter_telegram_id)
    target_profile = db.query(models.Profile).get(payload.target_profile_id)
    if target_profile is None:
        raise HTTPException(404, "Анкета не найдена")

    db.add(models.Report(
        reporter_user_id=reporter.id,
        target_profile_id=payload.target_profile_id,
        reason=payload.reason,
    ))
    db.commit()
    return {"ok": True}


@router.get("/pending")
def list_pending_reports(db: Session = Depends(get_db)):
    """Очередь для модератора — тебя. Без пагинации-изысков, это MVP."""
    reports = db.query(models.Report).filter_by(status="pending").all()
    return [
        {
            "id": r.id,
            "target_profile_id": r.target_profile_id,
            "reason": r.reason,
            "created_at": r.created_at,
        }
        for r in reports
    ]


@router.post("/{report_id}/hide-profile")
def hide_profile(report_id: int, db: Session = Depends(get_db)):
    """Скрыть анкету из ленты (не бан!) до тех пор, пока автор её не поправит."""
    report = db.query(models.Report).get(report_id)
    if report is None:
        raise HTTPException(404, "Жалоба не найдена")

    profile = db.query(models.Profile).get(report.target_profile_id)
    profile.is_hidden = True
    report.status = "resolved"
    db.commit()
    return {"ok": True}


@router.post("/{report_id}/dismiss")
def dismiss_report(report_id: int, db: Session = Depends(get_db)):
    report = db.query(models.Report).get(report_id)
    if report is None:
        raise HTTPException(404, "Жалоба не найдена")
    report.status = "dismissed"
    db.commit()
    return {"ok": True}
