import logging
from time import perf_counter

from fastapi import FastAPI, HTTPException, Request, Response
from httpx import ASGITransport, AsyncClient
from .schemas import PredictRequest, PredictResponse, SensorSample, StagingSample
from .model_loader import ModelBundle
from .predictor import predict_request

app = FastAPI(
    title="PCCOM AI Inference Service",
    description="W6 Staging AT 06 fault detection and W5 model compatibility",
    version="1.1.0"
)

models = ModelBundle()
logger = logging.getLogger(__name__)
MODEL_ARTIFACTS = ("isolation_forest", "preprocessor", "autoencoder", "threshold")
PREDICTION_PATH = "/api/v1/ai/predict-anomaly"


def artifacts_loaded():
    return all(models.status.get(name) == "loaded" for name in MODEL_ARTIFACTS)


@app.on_event("startup")
async def startup():
    models.load()
    if not artifacts_loaded():
        return

    sample = SensorSample(
        device_id="startup", ambient_temp_c=25, driver_temp_c=45, led_temp_c=48,
        voltage_v=220, current_a=0.25, power_w=55, lumen_pct=60,
        display_sync_ok=True, sync_error_count=0,
    )
    observation = StagingSample(taxonomy="at06-v1", device_id=sample.device_id, model_features=sample)
    try:
        # Warm request validation, the worker pool and response serialization before listening.
        batch = [observation.model_dump(mode="json", exclude_none=True)] * 50
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://startup") as client:
            reply = await client.post(PREDICTION_PATH, json={"batch": batch})
            reply.raise_for_status()
    except Exception:
        logger.exception("Inference warm-up failed")
        models.status["warmup"] = "failed"
    else:
        models.status["warmup"] = "ready"


@app.get("/")
def root():
    return {
        "service": "PCCOM AI Inference",
        "version": "1.1.0",
        "docs": "/docs"
    }


@app.get("/health")
def health():
    return {
        "status": "ok" if artifacts_loaded() and models.status.get("warmup") == "ready" else "degraded",
        "models": models.status
    }


@app.middleware("http")
async def report_api_time(request: Request, call_next):
    started = perf_counter()
    response = await call_next(request)
    if "Server-Timing" in response.headers:
        elapsed_ms = (perf_counter() - started) * 1000
        response.headers["Server-Timing"] += f", app;dur={elapsed_ms:.3f}"
    return response


@app.post(
    PREDICTION_PATH,
    response_model=PredictResponse
)
def predict(request: PredictRequest, response: Response):
    try:
        started = perf_counter()
        results = predict_request(request.batch, models)
        elapsed_ms = (perf_counter() - started) * 1000
        response.headers["Server-Timing"] = f"inference;dur={elapsed_ms:.3f}"

        return {
            "success": True,
            "total_samples": len(results),
            "results": results,
            "model_status": models.status
        }

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc)
        )

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Inference error: {exc}"
        )
