"""
Unit tests for SimilarityService
"""
import pytest
import numpy as np
import pickle
import tempfile
from pathlib import Path

from src.services.similarity import SimilarityService


@pytest.fixture
def mock_embeddings_file():
    """Create a temporary mock embeddings file."""
    # Create mock data
    app_ids = [f"APP_{i:05d}" for i in range(100)]
    embeddings = np.random.randn(100, 128)

    # Create temp file
    with tempfile.NamedTemporaryFile(mode='wb', delete=False, suffix='.pkl') as f:
        pickle.dump((app_ids, embeddings.tolist()), f)
        temp_path = f.name

    yield temp_path

    # Cleanup
    Path(temp_path).unlink()


@pytest.fixture
def similarity_service(mock_embeddings_file):
    """Create a SimilarityService instance with mock data."""
    return SimilarityService(embeddings_path=mock_embeddings_file, version="v1")


class TestSimilarityService:
    """Test cases for SimilarityService."""

    def test_initialization(self, similarity_service):
        """Test service initialization."""
        assert similarity_service.version == "v1"
        assert similarity_service.app_ids is not None
        assert similarity_service.embeddings is not None
        assert len(similarity_service.app_ids) == 100
        assert similarity_service.embeddings.shape == (100, 128)

    def test_embeddings_normalized(self, similarity_service):
        """Test that embeddings are normalized."""
        norms = np.linalg.norm(similarity_service.embeddings, axis=1)
        assert np.allclose(norms, 1.0, atol=1e-6)

    def test_find_similar_basic(self, similarity_service):
        """Test basic similarity search."""
        app_id = similarity_service.app_ids[0]
        similar_apps, scores, latency = similarity_service.find_similar(
            app_id=app_id,
            top_k=10
        )

        assert len(similar_apps) == 10
        assert len(scores) == 10
        assert latency > 0
        assert all(0 <= score <= 1 for score in scores)

        # Scores should be in descending order
        assert scores == sorted(scores, reverse=True)

    def test_find_similar_exclude_self(self, similarity_service):
        """Test that query app is excluded from results."""
        app_id = similarity_service.app_ids[0]
        similar_apps, scores, latency = similarity_service.find_similar(
            app_id=app_id,
            top_k=10,
            exclude_self=True
        )

        assert app_id not in similar_apps

    def test_find_similar_include_self(self, similarity_service):
        """Test similarity search including self."""
        app_id = similarity_service.app_ids[0]
        similar_apps, scores, latency = similarity_service.find_similar(
            app_id=app_id,
            top_k=10,
            exclude_self=False
        )

        # Self should be first with score of 1.0
        assert similar_apps[0] == app_id
        assert np.isclose(scores[0], 1.0, atol=1e-6)

    def test_find_similar_invalid_app(self, similarity_service):
        """Test error handling for invalid app ID."""
        with pytest.raises(ValueError, match="not found"):
            similarity_service.find_similar(app_id="INVALID_APP", top_k=10)

    def test_find_similar_various_top_k(self, similarity_service):
        """Test similarity search with different top_k values."""
        app_id = similarity_service.app_ids[0]

        for k in [1, 5, 10, 20, 50]:
            similar_apps, scores, _ = similarity_service.find_similar(
                app_id=app_id,
                top_k=k
            )
            assert len(similar_apps) == k
            assert len(scores) == k

    def test_find_similar_by_embedding(self, similarity_service):
        """Test similarity search by embedding vector."""
        query_embedding = np.random.randn(128)

        similar_apps, scores, latency = similarity_service.find_similar_by_embedding(
            query_embedding=query_embedding,
            top_k=10
        )

        assert len(similar_apps) == 10
        assert len(scores) == 10
        assert latency > 0
        assert all(0 <= score <= 1 for score in scores)

    def test_get_metrics(self, similarity_service):
        """Test metrics retrieval."""
        # Perform some queries
        app_id = similarity_service.app_ids[0]
        similarity_service.find_similar(app_id=app_id, top_k=10)
        similarity_service.find_similar(app_id=app_id, top_k=5)

        metrics = similarity_service.get_metrics()

        assert metrics['version'] == 'v1'
        assert metrics['total_apps'] == 100
        assert metrics['embedding_dimension'] == 128
        assert metrics['total_queries'] == 2
        assert metrics['avg_latency_ms'] > 0
        assert metrics['errors'] == 0

    def test_get_metrics_with_errors(self, similarity_service):
        """Test metrics tracking with errors."""
        # Trigger an error
        try:
            similarity_service.find_similar(app_id="INVALID", top_k=10)
        except ValueError:
            pass

        metrics = similarity_service.get_metrics()
        assert metrics['errors'] == 1

    def test_get_app_embedding(self, similarity_service):
        """Test retrieving specific app embedding."""
        app_id = similarity_service.app_ids[0]
        embedding = similarity_service.get_app_embedding(app_id)

        assert isinstance(embedding, np.ndarray)
        assert embedding.shape == (128,)
        assert np.isclose(np.linalg.norm(embedding), 1.0, atol=1e-6)

    def test_get_app_embedding_invalid(self, similarity_service):
        """Test error handling for invalid app embedding retrieval."""
        with pytest.raises(ValueError, match="not found"):
            similarity_service.get_app_embedding("INVALID_APP")

    def test_performance_under_target_latency(self, similarity_service):
        """Test that queries complete within target latency."""
        app_id = similarity_service.app_ids[0]

        # Run multiple queries and check latency
        latencies = []
        for _ in range(10):
            _, _, latency = similarity_service.find_similar(app_id=app_id, top_k=10)
            latencies.append(latency)

        avg_latency = np.mean(latencies)
        assert avg_latency < 200, f"Average latency {avg_latency}ms exceeds 200ms target"

    def test_consistency(self, similarity_service):
        """Test that results are consistent across calls."""
        app_id = similarity_service.app_ids[0]

        # Run same query twice
        similar_apps_1, scores_1, _ = similarity_service.find_similar(
            app_id=app_id, top_k=10
        )
        similar_apps_2, scores_2, _ = similarity_service.find_similar(
            app_id=app_id, top_k=10
        )

        assert similar_apps_1 == similar_apps_2
        assert np.allclose(scores_1, scores_2)

    def test_dict_format_embeddings(self):
        """Test loading embeddings from dict format."""
        app_ids = [f"APP_{i:05d}" for i in range(10)]
        embeddings_dict = {
            app_id: np.random.randn(128).tolist()
            for app_id in app_ids
        }

        with tempfile.NamedTemporaryFile(mode='wb', delete=False, suffix='.pkl') as f:
            pickle.dump(embeddings_dict, f)
            temp_path = f.name

        try:
            service = SimilarityService(embeddings_path=temp_path, version="test")
            assert len(service.app_ids) == 10
            assert service.embeddings.shape == (10, 128)
        finally:
            Path(temp_path).unlink()
