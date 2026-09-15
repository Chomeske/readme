from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models, rate_limit, schemas
from app.auth import get_current_admin, get_current_user
from app.database import get_db
from app.routers.profiles import require_own_profile

router = APIRouter(prefix="/reports", tags=["reports"])


# ----- пользовательская часть -----

@router.post("", status_code=status.HTTP_201_CREATED)
def create_report(
    payload: schemas.ReportIn,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Пожаловаться на анкету. Одна жалоба на анкету от одного человека, не больше 20 в сутки."""
    rate_limit.check("report", user.telegram_id, limit=20, window_seconds=86_400)
    require_own_profile(user)  # жаловаться могут только те, у кого есть своя анкета

    target = db.get(models.Profile, payload.target_profile_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Анкета не найдена")
    if target.user_id == user.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Нельзя пожаловаться на себя")

    db.add(models.Report(reporter_user_id=user.id, target_profile_id=target.id, reason=payload.reason))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        # Повторная жалоба — не ошибка для пользователя, просто идемпотентно «ок»
    return {"ok": True}


# ----- модерация: только ADMIN_TELEGRAM_IDS -----

@router.get("/pending", response_model=list[schemas.ReportOut])
def list_pending_reports(
    _: models.User = Depends(get_current_admin),
    db: Session = Depends(get_db),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    counts = dict(
        db.query(models.Report.target_profile_id, func.count(models.Report.id))
        .filter(models.Report.status == models.ReportStatus.pending)
        .group_by(models.Report.target_profile_id)
        .all()
    )
    reports = (
        db.query(models.Report)
        .filter(models.Report.status == models.ReportStatus.pending)
        .order_by(models.Report.created_at.asc())
        .offset(offset).limit(limit).all()
    )
    return [
        schemas.ReportOut(
            id=r.id, target_profile_id=r.target_profile_id, reason=r.reason, status=r.status,
            created_at=r.created_at, reports_on_same_profile=counts.get(r.target_profile_id, 0),
        )
        for r in reports
    ]


@router.get("/profile/{profile_id}")
def admin_view_profile(profile_id: int, _: models.User = Depends(get_current_admin), db: Session = Depends(get_db)):
    """Модератор смотрит анкету целиком, включая скрытую."""
    p = db.get(models.Profile, profile_id)
    if p is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Анкета не найдена")
    return {
        "id": p.id, "own_gender": p.own_gender, "seeking_gender": p.seeking_gender,
        "bio_text": p.bio_text, "appearance_text": p.appearance_text,
        "tags": [pt.tag.name for pt in p.tags], "is_hidden": p.is_hidden,
        "updated_at": p.updated_at,
    }


@router.post("/{report_id}/hide-profile")
def hide_profile(report_id: int, _: models.User = Depends(get_current_admin), db: Session = Depends(get_db)):
    """Скрыть анкету из ленты (не бан!) до тех пор, пока автор её не поправит.
    Закрывает ВСЕ pending-жалобы на эту анкету, а не только одну."""
    report = db.get(models.Report, report_id)
    if report is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Жалоба не найдена")

    profile = db.get(models.Profile, report.target_profile_id)
    if profile is not None:  # анкету могли удалить пока жалоба висела
        profile.is_hidden = True

    db.query(models.Report).filter(
        models.Report.target_profile_id == report.target_profile_id,
        models.Report.status == models.ReportStatus.pending,
    ).update({"status": models.ReportStatus.resolved})
    db.commit()
    return {"ok": True, "profile_existed": profile is not None}


@router.post("/{report_id}/dismiss")
def dismiss_report(report_id: int, _: models.User = Depends(get_current_admin), db: Session = Depends(get_db)):
    report = db.get(models.Report, report_id)
    if report is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Жалоба не найдена")
    report.status = models.ReportStatus.dismissed
    db.commit()
    return {"ok": True}
