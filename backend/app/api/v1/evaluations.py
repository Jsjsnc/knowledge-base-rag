from fastapi import APIRouter, HTTPException, status

from app.api.dependencies import CurrentUser
from app.core.config import get_settings
from app.schemas.evaluation import EvaluationOverviewRead
from app.services.evaluation_reports import EvaluationReportError, load_evaluation_overview

router = APIRouter(prefix="/evaluations")


@router.get(
    "/overview",
    response_model=EvaluationOverviewRead,
    summary="读取已发布的真实评测结果",
)
async def get_evaluation_overview(_current_user: CurrentUser) -> EvaluationOverviewRead:
    try:
        return load_evaluation_overview(get_settings().evaluation_results_root)
    except EvaluationReportError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Published evaluation artifacts are unavailable or invalid",
        ) from error
