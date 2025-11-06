"""
Unit tests for ABTestController
"""
import pytest
from src.services.ab_testing import ABTestController, VariantMetrics


@pytest.fixture
def ab_controller():
    """Create an ABTestController instance."""
    return ABTestController(
        variants={"v1": 0.7, "v2": 0.3},
        default_variant="v1"
    )


class TestABTestController:
    """Test cases for ABTestController."""

    def test_initialization(self, ab_controller):
        """Test controller initialization."""
        assert ab_controller.variants == {"v1": 0.7, "v2": 0.3}
        assert ab_controller.default_variant == "v1"
        assert "v1" in ab_controller.metrics
        assert "v2" in ab_controller.metrics

    def test_invalid_weights_sum(self):
        """Test that invalid weight sums raise error."""
        with pytest.raises(ValueError, match="must sum to 1.0"):
            ABTestController(variants={"v1": 0.5, "v2": 0.3})

    def test_invalid_default_variant(self):
        """Test that invalid default variant raises error."""
        with pytest.raises(ValueError, match="not in variants"):
            ABTestController(
                variants={"v1": 0.7, "v2": 0.3},
                default_variant="v3"
            )

    def test_select_variant_distribution(self, ab_controller):
        """Test that variant selection follows expected distribution."""
        selections = {"v1": 0, "v2": 0}
        n_trials = 10000

        for _ in range(n_trials):
            variant = ab_controller.select_variant()
            selections[variant] += 1

        # Check that distribution is approximately correct (within 5%)
        v1_ratio = selections["v1"] / n_trials
        v2_ratio = selections["v2"] / n_trials

        assert 0.65 < v1_ratio < 0.75
        assert 0.25 < v2_ratio < 0.35

    def test_select_variant_sticky(self, ab_controller):
        """Test that sticky sessions return same variant."""
        user_id = "user_123"

        # Get variant multiple times
        variants = [
            ab_controller.select_variant(user_id=user_id, sticky=True)
            for _ in range(10)
        ]

        # All should be the same
        assert len(set(variants)) == 1

    def test_select_variant_sticky_different_users(self, ab_controller):
        """Test sticky sessions for different users."""
        user_variants = {}

        for i in range(100):
            user_id = f"user_{i}"
            variant = ab_controller.select_variant(user_id=user_id, sticky=True)
            user_variants[user_id] = variant

        # Each user should consistently get the same variant
        for user_id in user_variants:
            for _ in range(5):
                variant = ab_controller.select_variant(user_id=user_id, sticky=True)
                assert variant == user_variants[user_id]

    def test_record_request_success(self, ab_controller):
        """Test recording successful requests."""
        ab_controller.record_request(variant="v1", latency_ms=50.0, success=True)

        metrics = ab_controller.metrics["v1"]
        assert metrics.requests == 1
        assert metrics.total_latency_ms == 50.0
        assert metrics.avg_latency_ms == 50.0
        assert metrics.errors == 0
        assert metrics.success_rate == 1.0

    def test_record_request_failure(self, ab_controller):
        """Test recording failed requests."""
        ab_controller.record_request(variant="v1", latency_ms=100.0, success=False)

        metrics = ab_controller.metrics["v1"]
        assert metrics.requests == 1
        assert metrics.errors == 1
        assert metrics.success_rate == 0.0

    def test_record_multiple_requests(self, ab_controller):
        """Test recording multiple requests."""
        # Record multiple requests with mixed success
        ab_controller.record_request("v1", 50.0, True)
        ab_controller.record_request("v1", 60.0, True)
        ab_controller.record_request("v1", 70.0, False)

        metrics = ab_controller.metrics["v1"]
        assert metrics.requests == 3
        assert metrics.total_latency_ms == 180.0
        assert metrics.avg_latency_ms == 60.0
        assert metrics.errors == 1
        assert abs(metrics.success_rate - 2/3) < 0.01

    def test_get_metrics(self, ab_controller):
        """Test metrics retrieval."""
        ab_controller.record_request("v1", 50.0, True)
        ab_controller.record_request("v2", 40.0, True)

        metrics = ab_controller.get_metrics()

        assert "v1" in metrics
        assert "v2" in metrics
        assert metrics["v1"]["requests"] == 1
        assert metrics["v2"]["requests"] == 1

    def test_get_winner_insufficient_data(self, ab_controller):
        """Test winner selection with insufficient data."""
        # Record only a few requests
        for _ in range(10):
            ab_controller.record_request("v1", 50.0, True)

        winner = ab_controller.get_winner(min_requests=100)
        assert winner is None

    def test_get_winner_by_latency(self, ab_controller):
        """Test winner selection based on latency."""
        # v2 is faster
        for _ in range(100):
            ab_controller.record_request("v1", 100.0, True)
            ab_controller.record_request("v2", 50.0, True)

        winner = ab_controller.get_winner(
            min_requests=100,
            latency_weight=1.0,
            success_weight=0.0
        )
        assert winner == "v2"

    def test_get_winner_by_success_rate(self, ab_controller):
        """Test winner selection based on success rate."""
        # v1 has better success rate
        for _ in range(100):
            ab_controller.record_request("v1", 50.0, True)
            ab_controller.record_request("v2", 50.0, False)

        winner = ab_controller.get_winner(
            min_requests=100,
            latency_weight=0.0,
            success_weight=1.0
        )
        assert winner == "v1"

    def test_get_winner_balanced(self, ab_controller):
        """Test winner selection with balanced weights."""
        # v2 is faster but v1 is more reliable
        for _ in range(100):
            ab_controller.record_request("v1", 60.0, True)
            ab_controller.record_request("v2", 40.0, success=(_ % 2 == 0))

        winner = ab_controller.get_winner(min_requests=100)
        assert winner in ["v1", "v2"]  # Both could win depending on weights

    def test_update_traffic_split(self, ab_controller):
        """Test updating traffic split."""
        new_split = {"v1": 0.5, "v2": 0.5}
        ab_controller.update_traffic_split(new_split)

        assert ab_controller.variants == new_split

    def test_update_traffic_split_invalid(self, ab_controller):
        """Test that invalid traffic split raises error."""
        with pytest.raises(ValueError, match="must sum to 1.0"):
            ab_controller.update_traffic_split({"v1": 0.6, "v2": 0.6})

    def test_update_traffic_split_new_variant(self, ab_controller):
        """Test adding new variant via traffic split update."""
        new_split = {"v1": 0.5, "v2": 0.3, "v3": 0.2}
        ab_controller.update_traffic_split(new_split)

        assert "v3" in ab_controller.metrics
        assert ab_controller.metrics["v3"].requests == 0

    def test_reset_metrics(self, ab_controller):
        """Test resetting metrics."""
        # Record some requests
        ab_controller.record_request("v1", 50.0, True)
        ab_controller.record_request("v2", 60.0, True)

        # Reset
        ab_controller.reset_metrics()

        # Verify all metrics are reset
        for variant, metrics in ab_controller.metrics.items():
            assert metrics.requests == 0
            assert metrics.total_latency_ms == 0.0
            assert metrics.errors == 0

    def test_get_summary(self, ab_controller):
        """Test getting test summary."""
        # Record requests
        for _ in range(50):
            ab_controller.record_request("v1", 50.0, True)
            ab_controller.record_request("v2", 40.0, True)

        summary = ab_controller.get_summary()

        assert summary["total_requests"] == 100
        assert summary["total_errors"] == 0
        assert summary["overall_success_rate"] == 1.0
        assert "variants" in summary
        assert "current_split" in summary

    def test_thread_safety(self, ab_controller):
        """Test that metrics updates are thread-safe."""
        import threading

        def record_requests(variant, n):
            for _ in range(n):
                ab_controller.record_request(variant, 50.0, True)

        # Create threads
        threads = [
            threading.Thread(target=record_requests, args=("v1", 100)),
            threading.Thread(target=record_requests, args=("v2", 100)),
        ]

        # Start threads
        for t in threads:
            t.start()

        # Wait for completion
        for t in threads:
            t.join()

        # Verify counts
        assert ab_controller.metrics["v1"].requests == 100
        assert ab_controller.metrics["v2"].requests == 100

    def test_empty_variants_error(self):
        """Test that empty variants raises error."""
        with pytest.raises(ValueError, match="At least one variant"):
            ABTestController(variants={})

    def test_single_variant(self):
        """Test with single variant."""
        controller = ABTestController(
            variants={"v1": 1.0},
            default_variant="v1"
        )

        # Should always select v1
        for _ in range(10):
            assert controller.select_variant() == "v1"
