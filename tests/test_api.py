"""
Integration tests for API endpoints
"""
import pytest
from fastapi.testclient import TestClient
import numpy as np
import pickle
import tempfile
from pathlib import Path
import yaml

# We'll need to set up a test config before importing the app


@pytest.fixture
def test_config_and_embeddings(tmp_path):
    """Create test configuration and embeddings."""
    # Create mock embeddings
    app_ids = [f"APP_{i:05d}" for i in range(50)]
    embeddings_v1 = np.random.randn(50, 128)
    embeddings_v2 = np.random.randn(50, 128)

    # Save embeddings
    emb_v1_path = tmp_path / "mock_embeddings_v1.pkl"
    emb_v2_path = tmp_path / "mock_embeddings_v2.pkl"

    with open(emb_v1_path, 'wb') as f:
        pickle.dump((app_ids, embeddings_v1.tolist()), f)

    with open(emb_v2_path, 'wb') as f:
        pickle.dump((app_ids, embeddings_v2.tolist()), f)

    # Create config
    config = {
        'embeddings': {
            'base_path': str(tmp_path),
            'versions': {
                'v1': 'mock_embeddings_v1.pkl',
                'v2': 'mock_embeddings_v2.pkl'
            }
        },
        'ab_testing': {
            'variants': {'v1': 0.7, 'v2': 0.3},
            'default_variant': 'v1'
        }
    }

    # Create config directory and file
    config_dir = tmp_path / "src" / "config"
    config_dir.mkdir(parents=True)
    config_path = config_dir / "config.yaml"

    with open(config_path, 'w') as f:
        yaml.dump(config, f)

    return tmp_path, config_path, app_ids


@pytest.fixture
def test_client(test_config_and_embeddings, monkeypatch):
    """Create a test client with mocked configuration."""
    tmp_path, config_path, app_ids = test_config_and_embeddings

    # Monkeypatch the config path in the endpoints module
    import src.api.endpoints as endpoints

    original_startup = endpoints.startup_event

    async def mock_startup():
        # Load test config
        with open(config_path, 'r') as f:
            config = yaml.safe_load(f)

        from src.services.similarity import SimilarityService
        from src.services.ab_testing import ABTestController

        # Initialize services
        base_path = Path(config['embeddings']['base_path'])
        for version, filename in config['embeddings']['versions'].items():
            embedding_path = base_path / filename
            endpoints.similarity_services[version] = SimilarityService(
                embeddings_path=str(embedding_path),
                version=version
            )

        # Initialize A/B controller
        ab_config = config['ab_testing']
        endpoints.ab_controller = ABTestController(
            variants=ab_config['variants'],
            default_variant=ab_config['default_variant']
        )

    # Replace startup event
    monkeypatch.setattr(endpoints, "startup_event", mock_startup)

    # Import after monkeypatching
    from src.api.endpoints import app
    import asyncio

    # Run startup manually
    asyncio.run(mock_startup())

    client = TestClient(app)
    return client, app_ids


class TestAPIEndpoints:
    """Test cases for API endpoints."""

    def test_root_endpoint(self, test_client):
        """Test root endpoint."""
        client, _ = test_client
        response = client.get("/")

        assert response.status_code == 200
        data = response.json()
        assert data["service"] == "MobUpps ML Similarity Service"
        assert data["status"] == "running"

    def test_health_check(self, test_client):
        """Test health check endpoint."""
        client, _ = test_client
        response = client.get("/health")

        assert response.status_code == 200
        data = response.json()
        assert data["status"] in ["healthy", "degraded"]
        assert "models_loaded" in data
        assert "uptime_seconds" in data

    def test_find_similar_valid_request(self, test_client):
        """Test find similar with valid request."""
        client, app_ids = test_client
        response = client.post(
            "/find-similar",
            json={"app_id": app_ids[0], "top_k": 10}
        )

        assert response.status_code == 200
        data = response.json()
        assert data["query_app_id"] == app_ids[0]
        assert len(data["similar_apps"]) == 10
        assert data["model_version"] in ["v1", "v2"]
        assert data["latency_ms"] > 0

        # Check similarity scores are in valid range
        for app in data["similar_apps"]:
            assert 0 <= app["similarity_score"] <= 1

    def test_find_similar_with_user_id(self, test_client):
        """Test find similar with sticky user session."""
        client, app_ids = test_client

        # Make multiple requests with same user_id
        responses = []
        for _ in range(3):
            response = client.post(
                "/find-similar",
                json={
                    "app_id": app_ids[0],
                    "top_k": 5,
                    "user_id": "test_user"
                }
            )
            responses.append(response)

        # All should succeed
        assert all(r.status_code == 200 for r in responses)

        # All should use same model version (sticky)
        versions = [r.json()["model_version"] for r in responses]
        assert len(set(versions)) == 1

    def test_find_similar_invalid_app_id(self, test_client):
        """Test find similar with invalid app ID."""
        client, _ = test_client
        response = client.post(
            "/find-similar",
            json={"app_id": "INVALID_APP", "top_k": 10}
        )

        assert response.status_code == 404
        assert "not found" in response.json()["detail"]

    def test_find_similar_invalid_top_k(self, test_client):
        """Test find similar with invalid top_k."""
        client, app_ids = test_client

        # top_k too large
        response = client.post(
            "/find-similar",
            json={"app_id": app_ids[0], "top_k": 100}
        )
        assert response.status_code == 422

        # top_k too small
        response = client.post(
            "/find-similar",
            json={"app_id": app_ids[0], "top_k": 0}
        )
        assert response.status_code == 422

    def test_find_similar_missing_app_id(self, test_client):
        """Test find similar without app_id."""
        client, _ = test_client
        response = client.post(
            "/find-similar",
            json={"top_k": 10}
        )

        assert response.status_code == 422

    def test_predict_performance(self, test_client):
        """Test performance prediction endpoint."""
        client, app_ids = test_client
        response = client.post(
            "/predict",
            json={"app_id": app_ids[0]}
        )

        assert response.status_code == 200
        data = response.json()
        assert data["app_id"] == app_ids[0]
        assert 0 <= data["predicted_score"] <= 1
        assert 0 <= data["confidence"] <= 1
        assert data["model_version"] in ["v1", "v2"]

    def test_predict_performance_with_similar_apps(self, test_client):
        """Test performance prediction with pre-computed similar apps."""
        client, app_ids = test_client
        response = client.post(
            "/predict",
            json={
                "app_id": app_ids[0],
                "similar_apps": app_ids[1:6]
            }
        )

        assert response.status_code == 200

    def test_get_metrics(self, test_client):
        """Test metrics endpoint."""
        client, app_ids = test_client

        # Make some requests first
        for i in range(5):
            client.post(
                "/find-similar",
                json={"app_id": app_ids[i], "top_k": 10}
            )

        # Get metrics
        response = client.get("/metrics")

        assert response.status_code == 200
        data = response.json()
        assert "ab_test_summary" in data
        assert "model_metrics" in data
        assert "system_uptime_seconds" in data

        # Check A/B test summary
        summary = data["ab_test_summary"]
        assert summary["total_requests"] >= 5
        assert "variants" in summary

    def test_performance_under_200ms(self, test_client):
        """Test that requests complete within 200ms target."""
        client, app_ids = test_client

        latencies = []
        for i in range(10):
            response = client.post(
                "/find-similar",
                json={"app_id": app_ids[i % len(app_ids)], "top_k": 10}
            )
            if response.status_code == 200:
                latencies.append(response.json()["latency_ms"])

        avg_latency = sum(latencies) / len(latencies)
        assert avg_latency < 200, f"Average latency {avg_latency}ms exceeds 200ms"

    def test_concurrent_requests(self, test_client):
        """Test handling concurrent requests."""
        client, app_ids = test_client
        import concurrent.futures

        def make_request(app_id):
            return client.post(
                "/find-similar",
                json={"app_id": app_id, "top_k": 10}
            )

        # Make concurrent requests
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
            futures = [
                executor.submit(make_request, app_ids[i % len(app_ids)])
                for i in range(20)
            ]
            responses = [f.result() for f in futures]

        # All should succeed
        assert all(r.status_code == 200 for r in responses)

    def test_ab_test_distribution(self, test_client):
        """Test that A/B test routes traffic according to configuration."""
        client, app_ids = test_client

        version_counts = {"v1": 0, "v2": 0}

        # Make many requests
        for _ in range(100):
            response = client.post(
                "/find-similar",
                json={"app_id": app_ids[0], "top_k": 5}
            )
            if response.status_code == 200:
                version = response.json()["model_version"]
                version_counts[version] += 1

        # Check approximate distribution (70/30 split with some tolerance)
        total = sum(version_counts.values())
        v1_ratio = version_counts["v1"] / total

        # Should be roughly 70% (allow 55-85% range due to randomness)
        assert 0.55 < v1_ratio < 0.85

    def test_openapi_docs(self, test_client):
        """Test that OpenAPI docs are accessible."""
        client, _ = test_client

        # Test /docs endpoint
        response = client.get("/docs")
        assert response.status_code == 200

        # Test OpenAPI JSON
        response = client.get("/openapi.json")
        assert response.status_code == 200
        schema = response.json()
        assert "openapi" in schema
        assert "paths" in schema
