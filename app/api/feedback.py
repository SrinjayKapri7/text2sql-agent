"""POST /v1/feedback: 👍/👎 on one answer → a Langfuse score on that answer's trace."""
import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from redis import RedisError

from app.core import tracing
from app.core.limits import limit_requests
from app.core.security import Identity, current_identity, current_user
from app.memory.trace_owner import is_owner

log = logging.getLogger(__name__)
router = APIRouter(prefix="/v1", dependencies=[Depends(current_user), Depends(limit_requests)])

SCORE_NAME = "user-feedback"


class FeedbackRequest(BaseModel):
    trace_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    rating: Literal["up", "down"]


@router.post("/feedback", status_code=204)
def feedback(body: FeedbackRequest, identity: Identity = Depends(current_identity)) -> None:
    lf = tracing.get_langfuse()
    if lf is None:
        raise HTTPException(status_code=503, detail="Feedback is off")
    try:
        allowed = is_owner(body.trace_id, identity.person)
    except RedisError:
        raise HTTPException(status_code=503, detail="Feedback is unavailable")
    if not allowed:               # unknown, expired or someone else's: same answer for all three
        raise HTTPException(status_code=404, detail="Answer not found")
    lf.create_score(
        name=SCORE_NAME,
        value=1 if body.rating == "up" else 0,
        data_type="BOOLEAN",
        trace_id=body.trace_id,
        score_id=f"{body.trace_id}-{SCORE_NAME}",     # fixed id: changing 👍 to 👎 replaces the vote
    )
