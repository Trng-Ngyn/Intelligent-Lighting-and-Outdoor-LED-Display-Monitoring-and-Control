import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

SRC_ROOT = Path(__file__).resolve().parents[2]
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from app.routers import analytics, assets, auth, controls
import core_api
from staging_api import admin_audit, emergency, led_workflow

app = FastAPI(
    title="Intelligent Lighting & Outdoor LED Core API",
    version="1.1.0",
    description=(
        "FastAPI Core API (OpenAPI 3.0.3) - Multi-tier LED Approval Workflow, "
        "2FA Emergency Broadcast Override with TTL, RBAC, Audit, and E2E Lighting Dimming"
    ),
    openapi_url="/openapi.json",
    docs_url="/docs",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Tenant-Id", "X-Site-Id", "X-MFA-Code"],
)


@app.on_event("startup")
def startup_mqtt():
    core_api.configure_logging()
    core_api.init_mqtt()


@app.get("/health", tags=["Health"])
def health():
    return {
        "status": "ok",
        "service": "core-api",
        "mqtt_connected": core_api.MQTT_CLIENT is not None,
    }


app.include_router(auth.router, prefix="/api/v1/auth", tags=["Authentication"])
app.include_router(assets.router, prefix="/api/v1/assets", tags=["Assets"])
app.include_router(controls.router, prefix="/api/v1/controls/lighting", tags=["Lighting Controls"])
app.include_router(analytics.router, prefix="/api/v1/analytics/telemetry", tags=["Analytics"])
app.include_router(led_workflow.router, prefix="/api/v1", tags=["LED Content & Approval Workflow"])
app.include_router(emergency.router, prefix="/api/v1", tags=["Emergency Broadcast Override"])
app.include_router(admin_audit.router, prefix="/api/v1", tags=["Administration & Audit"])
