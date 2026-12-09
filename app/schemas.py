"""Request/response models and validation."""
import re
from typing import Optional, Union

from pydantic import BaseModel, Field, field_validator

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")
SLUG_RE = re.compile(r"[^a-z0-9]+")


def slugify(text: str) -> str:
    return SLUG_RE.sub("-", text.lower()).strip("-")[:60] or "exam"


class StartRequest(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    email: str = Field(max_length=120)

    @field_validator("name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        v = " ".join(v.split())
        if len(v) < 2:
            raise ValueError("Please enter your full name")
        return v

    @field_validator("email")
    @classmethod
    def clean_email(cls, v: str) -> str:
        v = v.strip().lower()
        if not EMAIL_RE.match(v):
            raise ValueError("Please enter a valid email address")
        return v


class AnswerPayload(BaseModel):
    # Keys are question ids; values are the option index AS DISPLAYED (0-3) or null.
    answers: dict[str, Optional[int]] = Field(default_factory=dict)
    time_spent: dict[str, float] = Field(default_factory=dict)
    marked: list[str] = Field(default_factory=list)
    tab_switches: int = 0


class SubmitPayload(AnswerPayload):
    auto: bool = False  # true when the browser timer fired the submit


class QuestionIn(BaseModel):
    text: str = Field(min_length=1)          # main language (Marathi)
    options: list[str]
    answer: Union[int, str]  # 0-3, or "A"-"D"
    topic: str = "General"
    explanation: str = ""
    text_en: str = ""                        # optional English version
    options_en: list[str] = Field(default_factory=list)
    explanation_en: str = ""

    @field_validator("options_en")
    @classmethod
    def en_options(cls, v: list[str]) -> list[str]:
        v = [str(o).strip() for o in v]
        if not any(v):
            return []
        if len(v) != 4 or any(not o for o in v):
            raise ValueError("English options must be all 4 or none")
        return v

    @field_validator("options")
    @classmethod
    def four_options(cls, v: list[str]) -> list[str]:
        v = [str(o).strip() for o in v]
        if len(v) != 4 or any(not o for o in v):
            raise ValueError("Each question needs exactly 4 non-empty options")
        return v

    @field_validator("answer")
    @classmethod
    def valid_answer(cls, v):
        if isinstance(v, str):
            s = v.strip().upper()
            if s in {"A", "B", "C", "D"}:
                return "ABCD".index(s)
            if s.isdigit():
                v = int(s)
            else:
                raise ValueError("answer must be A, B, C, D or 0-3")
        if not 0 <= int(v) <= 3:
            raise ValueError("answer must be A, B, C, D or 0-3")
        return int(v)

    @field_validator("topic")
    @classmethod
    def default_topic(cls, v: str) -> str:
        return v.strip() or "General"


class ExamIn(BaseModel):
    id: Optional[str] = None
    title: str = Field(min_length=2, max_length=150)
    title_en: str = ""          # used on the certificate when set
    description: str = ""
    description_en: str = ""
    event_name: str = ""
    duration_minutes: int = Field(ge=1, le=600)
    pass_percent: float = Field(default=40, ge=0, le=100)
    marks_correct: float = Field(default=1, gt=0)
    marks_wrong: float = Field(default=0, ge=0)  # marks deducted per wrong answer
    shuffle_questions: bool = True
    shuffle_options: bool = False
    max_attempts: int = Field(default=1, ge=0)  # 0 = unlimited
    max_tab_switches: int = Field(default=0, ge=0)  # 0 = only record, never auto-submit
    is_active: bool = True
    questions: list[QuestionIn] = Field(min_length=1)


class ExamPatch(BaseModel):
    is_active: Optional[bool] = None


def _email(v: str) -> str:
    v = v.strip().lower()
    if not EMAIL_RE.match(v):
        raise ValueError("Please enter a valid email address")
    return v


class LoginRequest(BaseModel):
    email: str
    password: str = Field(min_length=1, max_length=200)

    _e = field_validator("email")(classmethod(lambda cls, v: _email(v)))


QUALIFICATIONS = ["12th", "Graduate", "Post-graduate", "Any Other"]
PHONE_RE = re.compile(r"^\+?[0-9][0-9 \-]{8,15}$")


def _phone(v: str) -> str:
    v = (v or "").strip()
    if v and not PHONE_RE.match(v):
        raise ValueError("Please enter a valid phone number")
    return v


def _qual(v: str) -> str:
    v = (v or "").strip()
    if v and v not in QUALIFICATIONS:
        raise ValueError(f"Qualification must be one of: {', '.join(QUALIFICATIONS)}")
    return v


class RegisterRequest(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    email: str
    phone: str = Field(min_length=1, max_length=20)
    qualification: str = Field(min_length=1)
    password: str = Field(min_length=6, max_length=200)

    _p = field_validator("phone")(classmethod(lambda cls, v: _phone(v)))
    _q = field_validator("qualification")(classmethod(lambda cls, v: _qual(v)))

    _e = field_validator("email")(classmethod(lambda cls, v: _email(v)))
    _n = field_validator("name")(classmethod(lambda cls, v: StartRequest.clean_name(v)))


class UserCreate(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    email: str
    phone: str = ""
    qualification: str = ""
    _p = field_validator("phone")(classmethod(lambda cls, v: _phone(v)))
    _q = field_validator("qualification")(classmethod(lambda cls, v: _qual(v)))
    password: Optional[str] = Field(default=None, max_length=200)  # generated when empty
    send_email: bool = False

    _e = field_validator("email")(classmethod(lambda cls, v: _email(v)))


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(min_length=6, max_length=200)


class ResetPassword(BaseModel):
    send_email: bool = False
