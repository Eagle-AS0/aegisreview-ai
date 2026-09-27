from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.db.session import get_db
from app.models.user import User
from app.schemas.user import UserRead

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/users", response_model=list[UserRead])
def list_users(db: Session = Depends(get_db), _admin: User = Depends(require_admin)) -> list[User]:
    return db.query(User).order_by(User.created_at.desc()).all()

# Further admin endpoints (disable user, view all projects/analyses/logs) are
# straightforward extensions of this same require_admin pattern, and are left
# for the phase that builds out the Analysis/Finding models these would report on.
