"""
Performance tests to ensure <200ms latency requirement
"""
import pytest
import time
import statistics
import pickle
import tempfile
from pathlib import Path
import numpy as np

from src.services.similarity import SimilarityService


@pytest.fixture
def large_embeddings_file():
    """Create a larger embeddings file for realistic performance testing."""
    # Create embeddings similar to production size
    app_ids = [f"APP_{i:05d}" for i in range(500)]
    embeddings = np.random.randn(500, 128)

    with tempfile.NamedTemporaryFile(mode='wb', delete=False, suffix='.pkl') as f:
        pickle.dump((app_ids, embeddings.tolist()), f)
        temp_path = f.name

    yield temp_path
    Path(temp_path).unlink()


@pytest.fixture
def similarity_service_large(large_embeddings_file):
    """Create a SimilarityService with realistic data size."""
    return SimilarityService(embeddings_path=large_embeddings_file, version="v1")


class TestPerformance:
    """Performance test cases."""

    def test_single_query_latency(self, similarity_service_large):
        """Test that a single query completes within 200ms."""
        app_id = similarity_service_large.app_ids[0]

        start = time.time()
        similar_apps, scores, latency = similarity_service_large.find_similar(
            app_id=app_id,
            top_k=10
        )
        end = time.time()

        measured_latency = (end - start) * 1000

        assert latency < 200, f"Query latency {latency:.2f}ms exceeds 200ms target"
        assert measured_latency < 250, f"Measured latency {measured_latency:.2f}ms too high"

    def test_average_latency_multiple_queries(self, similarity_service_large):
        """Test average latency over multiple queries."""
        latencies = []
        n_queries = 50

        for i in range(n_queries):
            app_id = similarity_service_large.app_ids[i % len(similarity_service_large.app_ids)]
            _, _, latency = similarity_service_large.find_similar(
                app_id=app_id,
                top_k=10
            )
            latencies.append(latency)

        avg_latency = statistics.mean(latencies)
        p95_latency = statistics.quantiles(latencies, n=20)[18]  # 95th percentile
        p99_latency = statistics.quantiles(latencies, n=100)[98]  # 99th percentile

        print(f"\nPerformance Stats ({n_queries} queries):")
        print(f"  Average: {avg_latency:.2f}ms")
        print(f"  Median: {statistics.median(latencies):.2f}ms")
        print(f"  P95: {p95_latency:.2f}ms")
        print(f"  P99: {p99_latency:.2f}ms")
        print(f"  Min: {min(latencies):.2f}ms")
        print(f"  Max: {max(latencies):.2f}ms")

        assert avg_latency < 200, f"Average latency {avg_latency:.2f}ms exceeds 200ms"
        assert p95_latency < 250, f"P95 latency {p95_latency:.2f}ms too high"

    def test_latency_different_top_k(self, similarity_service_large):
        """Test latency with different top_k values."""
        app_id = similarity_service_large.app_ids[0]
        results = {}

        for k in [1, 5, 10, 20, 50]:
            latencies = []
            for _ in range(10):
                _, _, latency = similarity_service_large.find_similar(
                    app_id=app_id,
                    top_k=k
                )
                latencies.append(latency)

            avg_latency = statistics.mean(latencies)
            results[k] = avg_latency

            print(f"\nTop-k={k}: {avg_latency:.2f}ms average")

            # All should be under 200ms
            assert avg_latency < 200, f"Top-k={k} average latency {avg_latency:.2f}ms exceeds 200ms"

    def test_cold_start_latency(self, large_embeddings_file):
        """Test latency including service initialization."""
        start = time.time()
        service = SimilarityService(embeddings_path=large_embeddings_file, version="test")
        init_time = (time.time() - start) * 1000

        print(f"\nService initialization time: {init_time:.2f}ms")

        # First query (cold)
        app_id = service.app_ids[0]
        start = time.time()
        service.find_similar(app_id=app_id, top_k=10)
        first_query_time = (time.time() - start) * 1000

        # Second query (warm)
        start = time.time()
        service.find_similar(app_id=app_id, top_k=10)
        second_query_time = (time.time() - start) * 1000

        print(f"First query time: {first_query_time:.2f}ms")
        print(f"Second query time: {second_query_time:.2f}ms")

        assert first_query_time < 200, f"First query {first_query_time:.2f}ms too slow"

    def test_throughput(self, similarity_service_large):
        """Test queries per second throughput."""
        n_queries = 100
        app_ids = similarity_service_large.app_ids[:10]

        start = time.time()
        for i in range(n_queries):
            app_id = app_ids[i % len(app_ids)]
            similarity_service_large.find_similar(app_id=app_id, top_k=10)
        end = time.time()

        total_time = end - start
        qps = n_queries / total_time

        print(f"\nThroughput: {qps:.2f} queries/second")
        print(f"Total time for {n_queries} queries: {total_time:.2f}s")

        # Should handle at least 5 QPS for 200ms latency target
        assert qps >= 5, f"Throughput {qps:.2f} QPS too low"

    def test_memory_efficiency(self, similarity_service_large):
        """Test memory usage is reasonable."""
        import sys

        # Get approximate memory usage
        embeddings_size = sys.getsizeof(similarity_service_large.embeddings)
        app_ids_size = sys.getsizeof(similarity_service_large.app_ids)

        total_mb = (embeddings_size + app_ids_size) / (1024 * 1024)

        print(f"\nMemory usage:")
        print(f"  Embeddings: {embeddings_size / (1024 * 1024):.2f} MB")
        print(f"  App IDs: {app_ids_size / 1024:.2f} KB")
        print(f"  Total: {total_mb:.2f} MB")

        # 500 apps * 128 dims * 8 bytes = ~0.5 MB (reasonable)
        assert total_mb < 100, f"Memory usage {total_mb:.2f}MB too high"

    def test_consistency_under_load(self, similarity_service_large):
        """Test that results are consistent under repeated queries."""
        app_id = similarity_service_large.app_ids[0]

        # Get baseline result
        baseline_apps, baseline_scores, _ = similarity_service_large.find_similar(
            app_id=app_id,
            top_k=10
        )

        # Run multiple queries and verify consistency
        for _ in range(20):
            similar_apps, scores, _ = similarity_service_large.find_similar(
                app_id=app_id,
                top_k=10
            )

            assert similar_apps == baseline_apps, "Results not consistent"
            assert np.allclose(scores, baseline_scores), "Scores not consistent"

    def test_latency_stability(self, similarity_service_large):
        """Test that latency is stable over time."""
        app_id = similarity_service_large.app_ids[0]
        latencies = []

        # Run 100 queries
        for _ in range(100):
            _, _, latency = similarity_service_large.find_similar(
                app_id=app_id,
                top_k=10
            )
            latencies.append(latency)

        # Calculate coefficient of variation (std / mean)
        mean_latency = statistics.mean(latencies)
        std_latency = statistics.stdev(latencies)
        cv = std_latency / mean_latency

        print(f"\nLatency stability:")
        print(f"  Mean: {mean_latency:.2f}ms")
        print(f"  Std Dev: {std_latency:.2f}ms")
        print(f"  Coefficient of Variation: {cv:.2%}")

        # CV should be reasonable (< 50%)
        assert cv < 0.5, f"Latency too variable (CV={cv:.2%})"


if __name__ == "__main__":
    # Run performance tests
    pytest.main([__file__, "-v", "-s"])
