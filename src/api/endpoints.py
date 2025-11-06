"""
REST API Endpoints for the Similarity Service
Implements FastAPI endpoints with comprehensive error handling and logging.
"""
import logging
import time
from typing import List, Optional, Dict
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, validator
import uvicorn
import yaml

from src.services.similarity import SimilarityService
from src.services.ab_testing import ABTestController

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Pydantic models for request/response validation
class FindSimilarRequest(BaseModel):
    """Request model for finding similar apps."""
    app_id: str = Field(..., description="The app ID to find similar apps for")
    top_k: int = Field(default=10, ge=1, le=50, description="Number of similar apps to return")
    user_id: Optional[str] = Field(None, description="User ID for A/B test sticky sessions")

    @validator('app_id')
    def validate_app_id(cls, v):
        if not v or not v.strip():
            raise ValueError("app_id cannot be empty")
        return v.strip()


class SimilarApp(BaseModel):
    """Model for a similar app result."""
    app_id: str
    similarity_score: float = Field(..., ge=0.0, le=1.0)


class FindSimilarResponse(BaseModel):
    """Response model for finding similar apps."""
    query_app_id: str
    similar_apps: List[SimilarApp]
    model_version: str
    latency_ms: float
    timestamp: float


class PredictPerformanceRequest(BaseModel):
    """Request model for performance prediction."""
    app_id: str = Field(..., description="The app ID to predict performance for")
    similar_apps: Optional[List[str]] = Field(None, description="Pre-computed similar apps")


class PredictPerformanceResponse(BaseModel):
    """Response model for performance prediction."""
    app_id: str
    predicted_score: float = Field(..., ge=0.0, le=1.0)
    confidence: float = Field(..., ge=0.0, le=1.0)
    model_version: str
    timestamp: float


class HealthResponse(BaseModel):
    """Response model for health check."""
    status: str
    version: str
    models_loaded: Dict[str, bool]
    uptime_seconds: float


class MetricsResponse(BaseModel):
    """Response model for metrics."""
    ab_test_summary: Dict
    model_metrics: Dict[str, Dict]
    system_uptime_seconds: float


# Create FastAPI app
app = FastAPI(
    title="MobUpps ML Similarity Service",
    description="Production ML service for finding similar mobile apps using embeddings",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

# Global state
similarity_services: Dict[str, SimilarityService] = {}
ab_controller: Optional[ABTestController] = None
app_start_time = time.time()


@app.on_event("startup")
async def startup_event():
    """Initialize services on startup."""
    global similarity_services, ab_controller

    try:
        # Load configuration
        config_path = Path(__file__).parent.parent / "config" / "config.yaml"
        with open(config_path, 'r') as f:
            config = yaml.safe_load(f)

        # Initialize similarity services for each model version
        base_path = Path(config['embeddings']['base_path'])
        for version, filename in config['embeddings']['versions'].items():
            embedding_path = base_path / filename
            logger.info(f"Loading embeddings for {version} from {embedding_path}")
            similarity_services[version] = SimilarityService(
                embeddings_path=str(embedding_path),
                version=version
            )

        # Initialize A/B test controller
        ab_config = config['ab_testing']
        ab_controller = ABTestController(
            variants=ab_config['variants'],
            default_variant=ab_config['default_variant']
        )

        logger.info("All services initialized successfully")

    except Exception as e:
        logger.error(f"Failed to initialize services: {str(e)}")
        raise


@app.middleware("http")
async def log_requests(request: Request, call_next):
    """Middleware to log all requests."""
    start_time = time.time()

    try:
        response = await call_next(request)
        latency = (time.time() - start_time) * 1000

        logger.info(
            f"{request.method} {request.url.path} - "
            f"Status: {response.status_code} - "
            f"Latency: {latency:.2f}ms"
        )

        return response
    except Exception as e:
        logger.error(f"Request failed: {str(e)}")
        raise


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Global exception handler."""
    logger.error(f"Unhandled exception: {str(exc)}", exc_info=True)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error": "Internal server error",
            "message": str(exc),
            "path": str(request.url)
        }
    )


@app.get("/", tags=["General"])
async def root():
    """Root endpoint."""
    return {
        "service": "MobUpps ML Similarity Service",
        "version": "1.0.0",
        "status": "running",
        "docs": "/docs"
    }


@app.get("/health", response_model=HealthResponse, tags=["Monitoring"])
async def health_check():
    """
    Health check endpoint.
    Returns the status of the service and loaded models.
    """
    try:
        models_loaded = {
            version: service is not None
            for version, service in similarity_services.items()
        }

        uptime = time.time() - app_start_time

        # Determine overall status
        all_loaded = all(models_loaded.values())
        status_str = "healthy" if all_loaded else "degraded"

        return HealthResponse(
            status=status_str,
            version="1.0.0",
            models_loaded=models_loaded,
            uptime_seconds=uptime
        )

    except Exception as e:
        logger.error(f"Health check failed: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Service unhealthy: {str(e)}"
        )


@app.post("/find-similar", response_model=FindSimilarResponse, tags=["Similarity"])
async def find_similar(request: FindSimilarRequest):
    """
    Find similar apps based on embeddings.
    Uses A/B testing to route requests between model versions.
    """
    try:
        # Select model version via A/B testing
        variant = ab_controller.select_variant(
            user_id=request.user_id,
            sticky=True if request.user_id else False
        )

        logger.info(f"Selected variant: {variant} for app_id: {request.app_id}")

        # Get similarity service for selected variant
        service = similarity_services.get(variant)
        if not service:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Model version {variant} not available"
            )

        # Find similar apps
        try:
            similar_apps, scores, latency_ms = service.find_similar(
                app_id=request.app_id,
                top_k=request.top_k
            )

            # Record metrics for A/B test
            ab_controller.record_request(
                variant=variant,
                latency_ms=latency_ms,
                success=True
            )

            # Build response
            similar_apps_response = [
                SimilarApp(app_id=app_id, similarity_score=score)
                for app_id, score in zip(similar_apps, scores)
            ]

            return FindSimilarResponse(
                query_app_id=request.app_id,
                similar_apps=similar_apps_response,
                model_version=variant,
                latency_ms=latency_ms,
                timestamp=time.time()
            )

        except ValueError as e:
            # App not found
            ab_controller.record_request(
                variant=variant,
                latency_ms=0.0,
                success=False
            )
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=str(e)
            )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error finding similar apps: {str(e)}", exc_info=True)
        ab_controller.record_request(
            variant=variant if 'variant' in locals() else 'unknown',
            latency_ms=0.0,
            success=False
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error processing request: {str(e)}"
        )


@app.post("/predict", response_model=PredictPerformanceResponse, tags=["Prediction"])
async def predict_performance(request: PredictPerformanceRequest):
    """
    Predict campaign performance for an app.
    Optional endpoint that uses historical performance data.
    """
    try:
        # Select model version
        variant = ab_controller.select_variant()
        service = similarity_services.get(variant)

        if not service:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Model version {variant} not available"
            )

        # If similar apps not provided, find them
        if not request.similar_apps:
            similar_apps, _, _ = service.find_similar(
                app_id=request.app_id,
                top_k=20
            )
        else:
            similar_apps = request.similar_apps

        # Simple performance prediction based on similarity
        # In production, this would use the historical_performance.csv data
        # For now, we'll use a mock prediction
        predicted_score = 0.75  # Mock score
        confidence = 0.85  # Mock confidence

        return PredictPerformanceResponse(
            app_id=request.app_id,
            predicted_score=predicted_score,
            confidence=confidence,
            model_version=variant,
            timestamp=time.time()
        )

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e)
        )
    except Exception as e:
        logger.error(f"Error predicting performance: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error processing request: {str(e)}"
        )


@app.get("/metrics", response_model=MetricsResponse, tags=["Monitoring"])
async def get_metrics():
    """
    Get performance metrics for the service.
    Includes A/B test statistics and model performance.
    """
    try:
        ab_summary = ab_controller.get_summary()

        model_metrics = {
            version: service.get_metrics()
            for version, service in similarity_services.items()
        }

        uptime = time.time() - app_start_time

        return MetricsResponse(
            ab_test_summary=ab_summary,
            model_metrics=model_metrics,
            system_uptime_seconds=uptime
        )

    except Exception as e:
        logger.error(f"Error getting metrics: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error retrieving metrics: {str(e)}"
        )


def run_server(host: str = "0.0.0.0", port: int = 8000):
    """Run the FastAPI server."""
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    run_server()
