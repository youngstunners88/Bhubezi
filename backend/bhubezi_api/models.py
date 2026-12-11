"""Pydantic models - the single source of truth for the API contract.

Field names are snake_case (as stored in MongoDB). Responses are serialised with
camelCase aliases, which is exactly what the frontend's TypeScript types expect.
Requests accept either spelling.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

Role = Literal["passenger", "driver", "marshal"]
Capacity = Literal["empty", "moving", "half_full", "full_house", "overflowing"]
VerificationStatus = Literal["not_submitted", "pending", "approved", "rejected"]

MAX_NAME = 60
MAX_POST = 500
MAX_REPLY = 300
MAX_MESSAGE = 200
MAX_ANSWER = 500
MAX_PASSWORD = 72  # bcrypt reads at most 72 bytes
MAX_IMAGE_BASE64 = 1_400_000  # ~1 MB of image data
MAX_CHAT = 300
MAX_REVIEW = 300
Channel = Literal["drivers", "marshals", "passengers"]
AlertType = Literal["general", "police", "traffic", "alt_route"]


class Api(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="ignore")


# ---------- Requests ----------


class RegisterRequest(Api):
    name: str = Field(min_length=2, max_length=MAX_NAME)
    phone: str = Field(min_length=8, max_length=24)
    password: str = Field(min_length=8, max_length=MAX_PASSWORD)
    role: Role = "passenger"
    vehicle_brand: str | None = Field(default=None, max_length=40)
    vehicle_color: str | None = Field(default=None, max_length=30)
    vehicle_plate: str | None = Field(default=None, max_length=12)
    age: int | None = Field(default=None, ge=13, le=120)
    gender: str | None = Field(default=None, max_length=20)
    referred_by: str | None = Field(default=None, max_length=64)  # the `?ref=` of a share link


class LoginRequest(Api):
    phone: str = Field(min_length=8, max_length=24)
    password: str = Field(min_length=1, max_length=MAX_PASSWORD)


class PasswordChangeRequest(Api):
    current_password: str = Field(min_length=1, max_length=MAX_PASSWORD)
    new_password: str = Field(min_length=8, max_length=MAX_PASSWORD)


class AccountDeleteRequest(Api):
    password: str = Field(min_length=1, max_length=MAX_PASSWORD)


class RecoveryCodeRequest(Api):
    password: str = Field(min_length=1, max_length=MAX_PASSWORD)


class PasswordResetRequest(Api):
    phone: str = Field(min_length=8, max_length=24)
    secret: str = Field(min_length=1, max_length=40)  # the recovery code (or, later, an SMS code)
    new_password: str = Field(min_length=8, max_length=MAX_PASSWORD)


class ImageUpdateRequest(Api):
    image: str = Field(min_length=32, max_length=MAX_IMAGE_BASE64)


class VehiclePhotoRequest(Api):
    """One taxi photo per request: Vercel caps a request body at 4.5 MB."""

    side: Literal["front", "side"]
    image: str = Field(min_length=32, max_length=MAX_IMAGE_BASE64)


class Point(Api):
    """A position on the schematic network map (0-100 on each axis), never raw GPS."""

    x: float = Field(ge=0, le=100)
    y: float = Field(ge=0, le=100)


class PingCreateRequest(Api):
    # Where: a rank, or the passenger's own position. To: a rank, or a typed place.
    origin_rank_id: str | None = Field(default=None, min_length=1, max_length=40)
    origin_point: Point | None = None
    destination_rank_id: str | None = Field(default=None, min_length=1, max_length=40)
    custom_destination: str | None = Field(default=None, max_length=80)
    message: str = Field(default="", max_length=MAX_MESSAGE)


class PingAcceptRequest(Api):
    price: int | None = Field(default=None, ge=1, le=500)


class DriverStatusRequest(Api):
    on_duty: bool | None = None
    origin_rank_id: str | None = Field(default=None, max_length=40)
    destination_rank_id: str | None = Field(default=None, max_length=40)
    destination_name: str | None = Field(default=None, max_length=80)
    route_id: str | None = Field(default=None, max_length=40)
    occupancy: int | None = Field(default=None, ge=0, le=22)
    position: Point | None = None


class RankStatusUpdateRequest(Api):
    capacity: str = Field(min_length=3, max_length=20)
    load_estimate: int = Field(ge=0, le=100)


class FareUpdateRequest(Api):
    fare: int = Field(ge=1, le=2000)


class WashPhotos(Api):
    front: str = Field(min_length=32, max_length=MAX_IMAGE_BASE64)
    back: str = Field(min_length=32, max_length=MAX_IMAGE_BASE64)
    side: str = Field(min_length=32, max_length=MAX_IMAGE_BASE64)


class PostCreateRequest(Api):
    content: str = Field(default="", max_length=MAX_POST)
    is_anonymous: bool = False
    image: str | None = Field(default=None, max_length=MAX_IMAGE_BASE64)
    voice_note: str | None = Field(default=None, max_length=MAX_IMAGE_BASE64)
    wash_photos: WashPhotos | None = None


class ChatMessageRequest(Api):
    content: str = Field(min_length=1, max_length=MAX_CHAT)
    channel: Channel
    route_id: str | None = Field(default=None, max_length=40)
    rank_tag: str | None = Field(default=None, max_length=80)
    is_alert: bool = False
    alert_type: AlertType = "general"


class ReviewRequest(Api):
    target_id: str = Field(min_length=1, max_length=64)
    rating: int = Field(ge=1, le=5)
    comment: str = Field(default="", max_length=MAX_REVIEW)


class ReplyCreateRequest(Api):
    content: str = Field(min_length=1, max_length=MAX_REPLY)


class QuestionRequest(Api):
    question: str = Field(min_length=3, max_length=MAX_MESSAGE)
    route_id: str | None = Field(default=None, max_length=40)


class AnswerRequest(Api):
    answer: str = Field(min_length=1, max_length=MAX_ANSWER)


class SuggestionRequest(Api):
    content: str = Field(min_length=3, max_length=MAX_ANSWER)
    kind: Literal["improve", "remove"] = "improve"


# ---------- Responses ----------


class Coords(Api):
    x: float
    y: float


class Vehicle(Api):
    brand: str
    color: str
    plate: str | None = None


class PublicUser(Api):
    """What other users may see about someone. Never phone numbers or private media."""

    id: str
    name: str
    role: Role
    points: int = 0
    verified: bool = False
    vehicle: Vehicle | None = None
    occupancy: int | None = None
    current_route_id: str | None = None
    avatar_url: str | None = None
    average_rating: float | None = None
    review_count: int = 0
    trips_completed: int = 0


class PointsEntry(Api):
    id: str
    action: str
    points: int
    at: datetime


class Suspension(Api):
    reason: str
    until: datetime


class UserProfile(Api):
    """The signed-in user's own profile."""

    id: str
    name: str
    phone: str
    role: Role
    verified: bool = False
    verification_status: VerificationStatus = "not_submitted"
    is_admin: bool = False
    is_legitimate: bool = False  # marshals only: enough driver vouches to verify drivers
    vouches_received: int = 0
    vouches_required: int = 0
    vehicle: Vehicle | None = None
    points: int = 0
    points_log: list[PointsEntry] = Field(default_factory=list)
    current_route_id: str | None = None
    occupancy: int | None = None
    on_duty: bool = False
    avatar_url: str | None = None
    created_at: datetime | None = None
    suspension: Suspension | None = None
    age: int | None = None
    gender: str | None = None
    trips_completed: int = 0
    current_streak: int = 0
    average_rating: float | None = None
    review_count: int = 0
    has_recovery_code: bool = False


class TokenResponse(Api):
    access_token: str
    token_type: str = "bearer"
    user: UserProfile
    recovery_code: str | None = None  # shown once: at sign-up and after a password reset


class RecoveryCodeResponse(Api):
    recovery_code: str


class Rank(Api):
    id: str
    name: str
    location: str
    category: str
    coords: Coords | None = None


class Route(Api):
    id: str
    origin_id: str
    destination_id: str
    fare: int
    label: str
    path: list[Coords] = Field(default_factory=list)


class RankStatus(Api):
    rank_id: str
    capacity: Capacity
    load_estimate: int
    marshal_name: str
    last_updated: datetime | None = None


class Quote(Api):
    driver: PublicUser
    price: int | None = None


class PingOut(Api):
    id: str
    passenger: PublicUser
    origin_rank_id: str | None = None
    origin_point: Coords | None = None
    destination_rank_id: str | None = None
    custom_destination: str | None = None
    price: int | None = None  # the route fare when the trip is on the price board
    message: str
    accepted_drivers: list[PublicUser] = Field(default_factory=list)
    quotes: list[Quote] = Field(default_factory=list)
    created_at: datetime | None = None
    picked_up: bool = False
    arrived: bool = False
    status: str = "active"


class Reply(Api):
    id: str
    author_id: str
    author_name: str
    content: str
    created_at: datetime | None = None


class WashPhotoUrls(Api):
    front: str
    back: str
    side: str


class PostOut(Api):
    id: str
    author_id: str
    author_name: str
    is_anonymous: bool = False
    content: str
    kind: Literal["general", "taxi_wash"] = "general"
    image_url: str | None = None
    voice_note_url: str | None = None
    wash_photo_urls: WashPhotoUrls | None = None
    likes: int = 0
    liked_by_me: bool = False
    replies: list[Reply] = Field(default_factory=list)
    created_at: datetime | None = None


class FaqOut(Api):
    id: str
    author_id: str | None = None
    question: str
    answer: str | None = None
    answered_by: str | None = None
    route_id: str | None = None
    verified_by: list[str] = Field(default_factory=list)
    verified_by_me: bool = False
    created_at: datetime | None = None


class Suggestion(Api):
    id: str
    user_id: str
    user_name: str
    content: str
    kind: str = "improve"
    created_at: datetime | None = None


class LeaderboardEntry(Api):
    id: str
    name: str
    role: Role
    points: int
    verified: bool = False
    avatar_url: str | None = None
    average_rating: float | None = None
    review_count: int = 0


class VehiclePhotoUrls(Api):
    front: str | None = None
    side: str | None = None


class PendingUser(Api):
    id: str
    name: str
    avatar_url: str | None = None
    vehicle: Vehicle | None = None
    created_at: datetime | None = None
    vouches_received: int = 0
    vouches_required: int = 0
    vouched_by_me: bool = False
    vehicle_photo_urls: VehiclePhotoUrls | None = None  # private: fetched with the viewer's token


class ChatMessageOut(Api):
    id: str
    sender_id: str
    sender_name: str
    role: Role
    content: str
    channel: Channel
    route_id: str | None = None
    rank_tag: str | None = None
    is_alert: bool = False
    alert_type: AlertType = "general"
    created_at: datetime | None = None


class MarshalOut(Api):
    id: str
    name: str
    rank_id: str | None = None
    average_rating: float | None = None
    review_count: int = 0
    is_online: bool = False
    verified: bool = False


class ActiveDriver(Api):
    id: str
    name: str
    route_id: str | None = None
    origin_rank_id: str | None = None
    destination_rank_id: str | None = None
    destination_name: str | None = None
    occupancy: int | None = None
    position: Coords | None = None
    verified: bool = False


class Snapshot(Api):
    ranks: list[Rank]
    routes: list[Route]
    rank_statuses: list[RankStatus]
    pings: list[PingOut] = Field(default_factory=list)
    posts: list[PostOut] = Field(default_factory=list)
    faqs: list[FaqOut] = Field(default_factory=list)
    suggestions: list[Suggestion] = Field(default_factory=list)
    leaderboard: list[LeaderboardEntry] = Field(default_factory=list)
    me: UserProfile | None = None
    pending_drivers: list[PendingUser] = Field(default_factory=list)
    pending_marshals: list[PendingUser] = Field(default_factory=list)
    messages: list[ChatMessageOut] = Field(default_factory=list)
    marshals: list[MarshalOut] = Field(default_factory=list)
    active_drivers: list[ActiveDriver] = Field(default_factory=list)


class Message(Api):
    message: str
