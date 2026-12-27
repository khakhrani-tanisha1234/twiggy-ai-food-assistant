
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Literal

import jwt
from dotenv import load_dotenv
from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    status
)
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, EmailStr, Field
from pwdlib import PasswordHash
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import User, UserProfile

load_dotenv()


router = APIRouter(prefix="/auth", tags=["Authentication"])

password_hash = PasswordHash.recommended()
bearer_scheme = HTTPBearer()

SECRET_KEY = os.getenv("JWT_SECRET_KEY")
ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
ACCESS_TOKEN_EXPIRE_MINUTES = int(
    os.getenv("JWT_ACCESS_TOKEN_EXPIRE_MINUTES", "60")
)

if not SECRET_KEY:
    raise RuntimeError("JWT_SECRET_KEY is missing from the .env file.")


# -----------------------------
# Request and response schemas
# -----------------------------

class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    diet: Literal["veg", "jain", "eggetarian", "nonveg"]
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(min_length=2, max_length=100)
    address: str | None = None
    budget: int = Field(default=500, gt=0)


class SignupResponse(BaseModel):
    message: str
    user_id: str
    email: EmailStr


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str
    expires_in: int


class UserResponse(BaseModel):
    user_id: str
    email: EmailStr
    diet: str
    allergens: list[str]
    city: str
    address: str | None
    budget: int


class ProfileUpdateRequest(BaseModel):
    diet: Literal["veg", "jain", "eggetarian", "nonveg"] | None = None
    allergens: list[str] | None = None
    city: str | None = Field(default=None, min_length=2, max_length=100)
    address: str | None = None
    budget: int | None = Field(default=None, gt=0)


class EvalTokenRequest(BaseModel):
    profile_id: str = Field(min_length=1, max_length=100)
    diet: Literal["veg", "jain", "eggetarian", "nonveg"] = "veg"
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(min_length=2, max_length=100)
    address: str | None = None
    budget: int = Field(default=500, gt=0)


def _profile_response(current_user: User) -> UserResponse:
    profile = current_user.profile
    if not profile:
        raise HTTPException(status_code=404, detail="User profile not found.")
    return UserResponse(
        user_id=current_user.id,
        email=current_user.email,
        diet=profile.diet,
        allergens=profile.allergens,
        city=profile.city,
        address=profile.address,
        budget=profile.budget,
    )


# -----------------------------
# JWT token creation
# -----------------------------

def create_access_token(user_id: str):
    expires_at = datetime.now(timezone.utc) + timedelta(
        minutes=ACCESS_TOKEN_EXPIRE_MINUTES
    )

    payload = {
        "sub": user_id,
        "exp": expires_at
    }

    token = jwt.encode(
        payload,
        SECRET_KEY,
        algorithm=ALGORITHM
    )

    return token


# -----------------------------
# Signup API
# -----------------------------

@router.post(
    "/signup",
    response_model=SignupResponse,
    status_code=status.HTTP_201_CREATED
)
def signup(
    data: SignupRequest,
    db: Session = Depends(get_db)
):
    email = str(data.email).lower()

    existing_user = db.query(User).filter(
        User.email == email
    ).first()

    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists."
        )

    hashed_password = password_hash.hash(data.password)

    new_user = User(
        email=email,
        password_hash=hashed_password
    )

    db.add(new_user)
    db.flush()

    new_profile = UserProfile(
        user_id=new_user.id,
        diet=data.diet,
        allergens=data.allergens,
        city=data.city,
        address=data.address,
        budget=data.budget
    )

    db.add(new_profile)

    try:
        db.commit()
        db.refresh(new_user)
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not create account."
        )

    return SignupResponse(
        message="Account created successfully!",
        user_id=new_user.id,
        email=new_user.email
    )


# -----------------------------
# Login API
# -----------------------------

@router.post("/login", response_model=TokenResponse)
def login(
    data: LoginRequest,
    db: Session = Depends(get_db)
):
    email = str(data.email).lower()

    user = db.query(User).filter(
        User.email == email
    ).first()

    if not user or not password_hash.verify(
        data.password,
        user.password_hash
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password."
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is inactive."
        )

    token = create_access_token(user.id)

    return TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in=ACCESS_TOKEN_EXPIRE_MINUTES * 60
    )


# -----------------------------
# Get current authenticated user
# -----------------------------

def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db)
):
    token = credentials.credentials

    try:
        payload = jwt.decode(
            token,
            SECRET_KEY,
            algorithms=[ALGORITHM]
        )

        user_id = payload.get("sub")

        if not user_id:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication token."
            )

    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token."
        )

    user = db.query(User).filter(
        User.id == user_id
    ).first()

    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive."
        )

    return user


# -----------------------------
# Current user profile API
# -----------------------------

@router.get("/me", response_model=UserResponse)
def get_my_profile(
    current_user: User = Depends(get_current_user)
):
    return _profile_response(current_user)


@router.patch("/me", response_model=UserResponse)
def update_my_profile(
    data: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = current_user.profile
    if not profile:
        raise HTTPException(status_code=404, detail="User profile not found.")

    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(profile, field, value)

    try:
        db.commit()
        db.refresh(profile)
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Could not update profile.")

    return _profile_response(current_user)


@router.post("/eval/token", response_model=TokenResponse)
def eval_token(
    data: EvalTokenRequest,
    db: Session = Depends(get_db),
):
    email = f"eval-{data.profile_id.strip().lower()}@twiggy.local"
    user = db.query(User).filter(User.email == email).first()

    if not user:
        user = User(
            email=email,
            password_hash=password_hash.hash(secrets.token_urlsafe(32)),
        )
        db.add(user)
        db.flush()
        db.add(UserProfile(
            user_id=user.id,
            diet=data.diet,
            allergens=data.allergens,
            city=data.city,
            address=data.address,
            budget=data.budget,
        ))
    else:
        profile = user.profile
        if profile:
            profile.diet = data.diet
            profile.allergens = data.allergens
            profile.city = data.city
            profile.address = data.address
            profile.budget = data.budget

    try:
        db.commit()
        db.refresh(user)
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Could not create evaluation profile.")

    token = create_access_token(user.id)
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )
