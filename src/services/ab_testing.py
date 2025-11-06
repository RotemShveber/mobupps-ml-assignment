"""
A/B Testing Framework for Model Version Comparison
Handles traffic routing, performance tracking, and winner selection.
"""
import logging
import random
import time
from typing import Dict, Optional, List
from dataclasses import dataclass, asdict
from datetime import datetime
import threading

logger = logging.getLogger(__name__)


@dataclass
class VariantMetrics:
    """Metrics for a single variant in an A/B test."""
    variant_name: str
    requests: int = 0
    total_latency_ms: float = 0.0
    avg_latency_ms: float = 0.0
    errors: int = 0
    success_rate: float = 1.0


class ABTestController:
    """
    Controller for A/B testing between model versions.
    Routes traffic between variants and tracks performance metrics.
    """

    def __init__(
        self,
        variants: Dict[str, float],
        default_variant: str = "v1"
    ):
        """
        Initialize the A/B test controller.

        Args:
            variants: Dictionary mapping variant names to traffic allocation
                     (e.g., {"v1": 0.7, "v2": 0.3})
            default_variant: Default variant to use if routing fails
        """
        self.variants = variants
        self.default_variant = default_variant
        self._validate_variants()

        # Metrics storage (thread-safe)
        self._lock = threading.Lock()
        self.metrics: Dict[str, VariantMetrics] = {
            name: VariantMetrics(variant_name=name)
            for name in variants.keys()
        }

        # For weighted random selection
        self.variant_names = list(variants.keys())
        self.variant_weights = list(variants.values())

        logger.info(f"Initialized A/B test with variants: {variants}")

    def _validate_variants(self):
        """Validate variant configuration."""
        if not self.variants:
            raise ValueError("At least one variant must be specified")

        total_weight = sum(self.variants.values())
        if not (0.99 <= total_weight <= 1.01):  # Allow small floating point errors
            raise ValueError(f"Variant weights must sum to 1.0, got {total_weight}")

        if self.default_variant not in self.variants:
            raise ValueError(
                f"Default variant '{self.default_variant}' not in variants"
            )

    def select_variant(
        self,
        user_id: Optional[str] = None,
        sticky: bool = False
    ) -> str:
        """
        Select a variant for this request.

        Args:
            user_id: Optional user ID for sticky sessions
            sticky: If True, same user_id always gets same variant

        Returns:
            Selected variant name
        """
        try:
            if sticky and user_id:
                # Use hash of user_id for deterministic variant selection
                hash_val = hash(user_id)
                cumulative = 0.0
                for name, weight in self.variants.items():
                    cumulative += weight
                    if (hash_val % 100) / 100.0 < cumulative:
                        return name
                return self.default_variant
            else:
                # Random selection based on weights
                return random.choices(
                    self.variant_names,
                    weights=self.variant_weights,
                    k=1
                )[0]

        except Exception as e:
            logger.error(f"Error selecting variant: {str(e)}")
            return self.default_variant

    def record_request(
        self,
        variant: str,
        latency_ms: float,
        success: bool = True
    ):
        """
        Record metrics for a request.

        Args:
            variant: The variant that handled the request
            latency_ms: Request latency in milliseconds
            success: Whether the request succeeded
        """
        with self._lock:
            if variant not in self.metrics:
                logger.warning(f"Unknown variant: {variant}")
                return

            metrics = self.metrics[variant]
            metrics.requests += 1
            metrics.total_latency_ms += latency_ms

            if not success:
                metrics.errors += 1

            # Update derived metrics
            metrics.avg_latency_ms = (
                metrics.total_latency_ms / metrics.requests
                if metrics.requests > 0 else 0.0
            )
            metrics.success_rate = (
                (metrics.requests - metrics.errors) / metrics.requests
                if metrics.requests > 0 else 1.0
            )

    def get_metrics(self) -> Dict[str, Dict]:
        """
        Get current metrics for all variants.

        Returns:
            Dictionary of variant metrics
        """
        with self._lock:
            return {
                name: asdict(metrics)
                for name, metrics in self.metrics.items()
            }

    def get_winner(
        self,
        min_requests: int = 100,
        latency_weight: float = 0.5,
        success_weight: float = 0.5
    ) -> Optional[str]:
        """
        Determine the winning variant based on performance metrics.

        Args:
            min_requests: Minimum requests required before declaring a winner
            latency_weight: Weight for latency in scoring (0-1)
            success_weight: Weight for success rate in scoring (0-1)

        Returns:
            Name of winning variant, or None if insufficient data
        """
        with self._lock:
            # Check if we have enough data
            total_requests = sum(m.requests for m in self.metrics.values())
            if total_requests < min_requests:
                logger.info(
                    f"Insufficient data for winner selection: "
                    f"{total_requests}/{min_requests} requests"
                )
                return None

            # Ensure all variants have some requests
            if any(m.requests == 0 for m in self.metrics.values()):
                logger.info("Not all variants have been tested")
                return None

            # Normalize weights
            total_weight = latency_weight + success_weight
            latency_weight = latency_weight / total_weight
            success_weight = success_weight / total_weight

            # Calculate scores for each variant
            scores = {}
            latencies = [m.avg_latency_ms for m in self.metrics.values()]
            max_latency = max(latencies) if latencies else 1.0

            for name, metrics in self.metrics.items():
                # Normalize latency score (lower is better, so invert)
                latency_score = (
                    1.0 - (metrics.avg_latency_ms / max_latency)
                    if max_latency > 0 else 1.0
                )

                # Success rate score (higher is better)
                success_score = metrics.success_rate

                # Combined score
                scores[name] = (
                    latency_weight * latency_score +
                    success_weight * success_score
                )

                logger.debug(
                    f"Variant {name} score: {scores[name]:.3f} "
                    f"(latency: {latency_score:.3f}, success: {success_score:.3f})"
                )

            # Get winner
            winner = max(scores.items(), key=lambda x: x[1])
            logger.info(f"Winner: {winner[0]} with score {winner[1]:.3f}")

            return winner[0]

    def update_traffic_split(self, new_variants: Dict[str, float]):
        """
        Update traffic split configuration.

        Args:
            new_variants: New variant allocation dictionary
        """
        # Validate new configuration
        total = sum(new_variants.values())
        if not (0.99 <= total <= 1.01):
            raise ValueError(f"Variant weights must sum to 1.0, got {total}")

        with self._lock:
            self.variants = new_variants
            self.variant_names = list(new_variants.keys())
            self.variant_weights = list(new_variants.values())

            # Initialize metrics for new variants
            for name in new_variants:
                if name not in self.metrics:
                    self.metrics[name] = VariantMetrics(variant_name=name)

        logger.info(f"Updated traffic split: {new_variants}")

    def reset_metrics(self):
        """Reset all metrics (useful for starting a new test)."""
        with self._lock:
            self.metrics = {
                name: VariantMetrics(variant_name=name)
                for name in self.variants.keys()
            }
        logger.info("Reset A/B test metrics")

    def get_summary(self) -> Dict:
        """
        Get a summary of the A/B test performance.

        Returns:
            Summary dictionary with key statistics
        """
        with self._lock:
            total_requests = sum(m.requests for m in self.metrics.values())
            total_errors = sum(m.errors for m in self.metrics.values())

            summary = {
                "total_requests": total_requests,
                "total_errors": total_errors,
                "overall_success_rate": (
                    (total_requests - total_errors) / total_requests
                    if total_requests > 0 else 1.0
                ),
                "variants": self.get_metrics(),
                "current_split": self.variants
            }

            # Add winner if available
            winner = self.get_winner()
            if winner:
                summary["winner"] = winner

            return summary
