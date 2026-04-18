from pydantic import BaseModel, EmailStr
from datetime import datetime
from typing import Optional, List


# Auth Models
class RegisterRequest(BaseModel):
    email: EmailStr
    username: str
    password: str
    confirm_password: str


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class UserResponse(BaseModel):
    id: int
    username: str
    email: str
    created_at: datetime


class SessionResponse(BaseModel):
    id: int
    ip_address: Optional[str]
    user_agent: Optional[str]
    created_at: datetime
    last_active_at: datetime
    is_current: bool = False


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str


# Room Models
class RoomCreate(BaseModel):
    name: str
    description: Optional[str] = None
    visibility: str = "public"


class RoomUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    visibility: Optional[str] = None


class RoomResponse(BaseModel):
    id: int
    name: str
    description: Optional[str]
    visibility: str
    owner_id: Optional[int]
    created_at: datetime
    member_count: int = 0


class RoomDetailResponse(RoomResponse):
    is_member: bool = False
    is_admin: bool = False
    is_owner: bool = False


class InviteRequest(BaseModel):
    username: str


# Message Models
class AttachmentResponse(BaseModel):
    id: int
    filename: str
    original_name: str
    file_size: int
    mime_type: Optional[str]
    comment: Optional[str]


class ReplyToInfo(BaseModel):
    id: int
    username: Optional[str]
    content: str


class MessageCreate(BaseModel):
    content: str
    reply_to_id: Optional[int] = None


class MessageUpdate(BaseModel):
    content: str


class MessageResponse(BaseModel):
    id: int
    room_id: int
    user_id: Optional[int]
    username: Optional[str]
    content: str
    reply_to_id: Optional[int]
    reply_to: Optional[ReplyToInfo] = None
    is_edited: bool
    is_deleted: bool
    created_at: datetime
    updated_at: datetime
    attachments: List[AttachmentResponse] = []


# Friend Models
class FriendRequest(BaseModel):
    username: str
    message: Optional[str] = None


class FriendResponse(BaseModel):
    id: int
    user_id: int
    username: str
    status: str
    created_at: datetime


class FriendRequestResponse(BaseModel):
    id: int
    requester_id: int
    username: str
    message: Optional[str]
    created_at: datetime


class UserSearchResponse(BaseModel):
    id: int
    username: str


class BannedUserResponse(BaseModel):
    id: int
    username: str
    created_at: datetime


class PersonalConversationResponse(BaseModel):
    user_id: int
    username: str
    status: str
    last_message: Optional[dict]
    unread_count: int


class ReadRequest(BaseModel):
    message_id: Optional[int] = None


class DeleteAccountRequest(BaseModel):
    password: str
