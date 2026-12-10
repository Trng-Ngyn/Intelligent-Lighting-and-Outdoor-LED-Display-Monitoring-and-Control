from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .model_loader import MODEL_STATUS, ModelBundle
from .predictor import predict_batch
from .schemas import PredictRequest, PredictResponse


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.models = ModelBundle.load()
    try:
        yield
    finally:
        app.state.models = None


app = FastAPI(
    title="W5-ML AI Inference Service",
    description="Microservice du doan bat thuong den LED F01-F04",
    version="1.1.0",
    lifespan=lifespan,
)


@app.exception_handler(RequestValidationError)
async def invalid_request(_request: Request, exc: RequestValidationError) -> JSONResponse:
    # Error inputs may contain values such as NaN that cannot be encoded as JSON.
    detail = [{key: error[key] for key in ("loc", "msg", "type")} for error in exc.errors()]
    return JSONResponse({"detail": detail}, status_code=422)


def loaded_models(request: Request) -> ModelBundle:
    models = getattr(request.app.state, "models", None)
    if models is None:
        raise HTTPException(status_code=503, detail="Inference models are not ready")
    return models


@app.get("/")
def root():
    return {"service": "W5-ML AI Inference", "version": app.version, "docs": "/docs"}


@app.get("/health")
def health(_models: Annotated[ModelBundle, Depends(loaded_models)]):
    return {"status": "ok", "models": MODEL_STATUS}


@app.post("/api/v1/ai/predict-anomaly", response_model=PredictResponse)
def predict(request: PredictRequest, models: Annotated[ModelBundle, Depends(loaded_models)]):
    try:
        results = predict_batch(request.batch, models)
    except (ValueError, FloatingPointError, OverflowError) as exc:
        raise HTTPException(status_code=422, detail="Sensor values are out of range") from exc

    return PredictResponse(
        success=True, total_samples=len(results), results=results, model_status=MODEL_STATUS
    )
