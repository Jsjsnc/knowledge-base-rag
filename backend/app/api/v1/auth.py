from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import CurrentUser
from app.core.config import get_settings
from app.core.security import create_access_token
from app.db.session import get_db_session
from app.schemas.auth import AccessTokenResponse, UserCreate, UserRead
from app.services import auth as auth_service

router = APIRouter(prefix="/auth")
DatabaseSession = Annotated[AsyncSession, Depends(get_db_session)]


@router.post(
    "/register",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    summary="Register a local user account",
)
async def register_user(data: UserCreate, session: DatabaseSession) -> UserRead:
    try:
        user = await auth_service.create_user(
            session,
            username=data.username,
            password=data.password.get_secret_value(),
        )
    except IntegrityError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username already exists",
        ) from error
    return UserRead.model_validate(user)


@router.post(
    "/login",
    response_model=AccessTokenResponse,
    summary="Exchange username and password for a JWT access token",
)
async def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    session: DatabaseSession,
) -> AccessTokenResponse:
    user = await auth_service.authenticate_user(
        session,
        username=form.username,
        password=form.password,
    )
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token, expires_in = create_access_token(user.id, get_settings())
    return AccessTokenResponse(access_token=token, expires_in=expires_in)


@router.get("/me", response_model=UserRead, summary="Get the current user")
async def get_me(current_user: CurrentUser) -> UserRead:
    return UserRead.model_validate(current_user)
