from datetime import datetime, timedelta, timezone
import hashlib
import json
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.exc import SQLAlchemyError

from app.core.security import require_roles
from app.db import (
    claim_idempotency_key,
    fetch_all_assets,
    get_idempotency_record,
    release_idempotency_key,
    update_idempotency_response,
)
import core_api

router = APIRouter()

# In-memory command ledger fallback for standalone dev mode without staging outbox
_DEV_COMMAND_STATUS: dict[str, dict] = {}


class LightingDimRequest(BaseModel):
    asset_id: UUID
    brightness_pct: float | None = Field(default=None, ge=0, le=100)
    brightness: int | None = Field(default=None, ge=0, le=100)
    priority: Literal["operator", "approved_override", "emergency"] = "operator"
    approval_ref: UUID | None = None
    expires_in_seconds: int = Field(default=60, ge=1, le=3600)
    policy_version: str = Field(default="v1.0", min_length=1, max_length=80)
    reason: str | None = Field(default=None, max_length=512)

    @model_validator(mode="after")
    def validate_fields(self):
        if self.brightness_pct is None and self.brightness is None:
            raise ValueError("Cần cung cấp brightness_pct hoặc brightness trong [0, 100]")
        if self.priority in ("approved_override", "emergency") and self.approval_ref is None:
            raise ValueError("priority 'approved_override'/'emergency' bắt buộc có approval_ref")
        return self

    @property
    def target_brightness(self) -> int:
        val = self.brightness_pct if self.brightness_pct is not None else self.brightness
        return int(round(float(val)))


@router.post("/dim", status_code=202)
def dim_lighting(
    body: LightingDimRequest,
    user: dict = Depends(require_roles("OPERATOR")),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    if core_api.MQTT_CLIENT is None or core_api.RUNTIME_CONFIG is None:
        raise HTTPException(status_code=503, detail="MQTT chua ket noi")

    key = idempotency_key.strip() if idempotency_key else None
    if idempotency_key is not None and (not key or len(key) > 128):
        raise HTTPException(status_code=422, detail="Idempotency-Key khong hop le")

    brightness = body.target_brightness
    request_data = {
        "asset_id": str(body.asset_id),
        "brightness": brightness,
        "priority": body.priority,
        "approval_ref": str(body.approval_ref) if body.approval_ref else None,
        "expires_in_seconds": body.expires_in_seconds,
        "policy_version": body.policy_version,
    }
    request_hash = hashlib.sha256(
        json.dumps(request_data, sort_keys=True).encode("utf-8")
    ).hexdigest()

    if key:
        try:
            existing = get_idempotency_record(key, str(user["user_id"]))
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Loi truy cap Idempotency")

        if existing:
            if existing["request_hash"] != request_hash:
                raise HTTPException(status_code=409, detail="Idempotency-Key da duoc dung voi noi dung khac")
            if existing["response_json"] is None:
                raise HTTPException(status_code=409, detail="Lenh dang duoc xu ly")
            return existing["response_json"]

    try:
        assets = fetch_all_assets()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="Khong truy van duoc TimescaleDB")

    asset = next(
        (item for item in assets if str(item.get("asset_id")) == str(body.asset_id)),
        None,
    )
    if asset is None:
        raise HTTPException(status_code=404, detail="Khong tim thay asset")

    if asset.get("kind") != "lighting":
        raise HTTPException(status_code=422, detail="Asset khong phai thiet bi chieu sang")

    asset_code = asset.get("asset_code")
    if not asset_code:
        raise HTTPException(status_code=422, detail="Asset chua co asset_code")

    spec = core_api._find_light_spec(str(asset_code))
    if spec is None:
        raise HTTPException(status_code=404, detail="Asset chua khop cau hinh MQTT")

    if key:
        try:
            claimed = claim_idempotency_key(
                key, str(user["user_id"]), request_hash
            )
        except SQLAlchemyError:
            raise HTTPException(status_code=503, detail="Khong tao duoc Idempotency-Key")

        if not claimed:
            try:
                existing = get_idempotency_record(key, str(user["user_id"]))
            except SQLAlchemyError:
                raise HTTPException(status_code=503, detail="Loi truy cap Idempotency")

            if existing:
                if existing["request_hash"] != request_hash:
                    raise HTTPException(status_code=409, detail="Idempotency-Key da duoc dung voi noi dung khac")
                if existing["response_json"] is not None:
                    return existing["response_json"]

            raise HTTPException(status_code=409, detail="Idempotency-Key dang duoc su dung")

    try:
        command_id = core_api.send_dim_command(str(asset_code), brightness)
    except ValueError as exc:
        if key:
            release_idempotency_key(key, str(user["user_id"]), request_hash)
        raise HTTPException(status_code=422, detail=str(exc))
    except Exception:
        if key:
            release_idempotency_key(key, str(user["user_id"]), request_hash)
        raise HTTPException(status_code=503, detail="Gui lenh MQTT that bai")

    if command_id is None:
        if key:
            release_idempotency_key(key, str(user["user_id"]), request_hash)
        raise HTTPException(status_code=503, detail="Khong gui duoc lenh MQTT")

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(seconds=body.expires_in_seconds)
    response = {
        "status": "accepted",
        "publish_status": "published",
        "command_status": "pending",
        "command_id": command_id,
        "correlation_id": command_id,
        "asset_id": str(body.asset_id),
        "asset_code": str(asset_code),
        "brightness": brightness,
        "brightness_pct": brightness,
        "submitted_at": now.isoformat(),
        "expires_at": expires_at.isoformat(),
        "message": "Da gui lenh xuong MQTT broker; cho ket qua thuc thi tu thiet bi",
    }
    _DEV_COMMAND_STATUS[str(command_id)] = {
        "command_id": str(command_id),
        "asset_id": str(body.asset_id),
        "status": "pending",
        "result": None,
        "updated_at": now.isoformat(),
        "expires_at": expires_at.isoformat(),
    }

    if key:
        try:
            saved = update_idempotency_response(
                key, str(user["user_id"]), request_hash, response
            )
            if not saved:
                raise HTTPException(
                    status_code=503,
                    detail="Lenh da gui nhung khong luu duoc ket qua Idempotency",
                )
        except SQLAlchemyError:
            raise HTTPException(
                status_code=503,
                detail="Lenh da gui nhung loi luu ket qua Idempotency",
            )

    return response


@router.get("/commands/{command_id}")
def get_lighting_command(
    command_id: UUID,
    user: dict = Depends(require_roles("ADMIN", "OPERATOR")),
):
    record = _DEV_COMMAND_STATUS.get(str(command_id))
    if record is None:
        raise HTTPException(status_code=404, detail="Khong tim thay lenh dieu khien")
    if record["status"] == "pending" and datetime.now(timezone.utc) > datetime.fromisoformat(record["expires_at"]):
        record["status"] = "expired"
        record["updated_at"] = datetime.now(timezone.utc).isoformat()
    return record
