"""
Similarity Service for App Recommendations
Handles loading embeddings and finding similar apps using cosine similarity.
"""
import pickle
import logging
import time
from typing import List, Dict, Tuple
import numpy as np
from pathlib import Path

logger = logging.getLogger(__name__)


class SimilarityService:
    """
    Service for finding similar apps based on embeddings.
    Supports multiple model versions and efficient similarity search.
    """

    def __init__(self, embeddings_path: str, version: str = "v1"):
        """
        Initialize the similarity service.

        Args:
            embeddings_path: Path to the embeddings pickle file
            version: Model version identifier (v1 or v2)
        """
        self.version = version
        self.embeddings_path = embeddings_path
        self.embeddings = None
        self.app_ids = None
        self.metrics = {
            "total_queries": 0,
            "total_latency_ms": 0.0,
            "avg_latency_ms": 0.0,
            "errors": 0
        }
        self._load_embeddings()

    def _load_embeddings(self):
        """Load embeddings from pickle file."""
        try:
            start_time = time.time()
            with open(self.embeddings_path, 'rb') as f:
                data = pickle.load(f)

            # Handle different possible pickle formats
            if isinstance(data, dict):
                self.app_ids = list(data.keys())
                self.embeddings = np.array([data[app_id] for app_id in self.app_ids])
            elif isinstance(data, tuple) and len(data) == 2:
                self.app_ids, embeddings_list = data
                self.embeddings = np.array(embeddings_list)
            else:
                raise ValueError(f"Unexpected embeddings format: {type(data)}")

            # Normalize embeddings for cosine similarity
            self.embeddings = self._normalize_embeddings(self.embeddings)

            load_time = (time.time() - start_time) * 1000
            logger.info(
                f"Loaded {len(self.app_ids)} app embeddings for {self.version} "
                f"in {load_time:.2f}ms"
            )

        except FileNotFoundError:
            logger.error(f"Embeddings file not found: {self.embeddings_path}")
            raise
        except Exception as e:
            logger.error(f"Error loading embeddings: {str(e)}")
            raise

    def _normalize_embeddings(self, embeddings: np.ndarray) -> np.ndarray:
        """
        Normalize embeddings to unit length for cosine similarity.

        Args:
            embeddings: Array of embeddings

        Returns:
            Normalized embeddings
        """
        norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
        norms = np.where(norms == 0, 1, norms)  # Avoid division by zero
        return embeddings / norms

    def find_similar(
        self,
        app_id: str,
        top_k: int = 10,
        exclude_self: bool = True
    ) -> Tuple[List[str], List[float], float]:
        """
        Find similar apps based on embedding similarity.

        Args:
            app_id: The app ID to find similar apps for
            top_k: Number of similar apps to return
            exclude_self: Whether to exclude the query app from results

        Returns:
            Tuple of (similar_app_ids, similarity_scores, latency_ms)

        Raises:
            ValueError: If app_id is not found in embeddings
        """
        start_time = time.time()

        try:
            # Find app index
            if app_id not in self.app_ids:
                self.metrics["errors"] += 1
                raise ValueError(f"App ID {app_id} not found in embeddings")

            app_idx = self.app_ids.index(app_id)
            query_embedding = self.embeddings[app_idx]

            # Compute cosine similarities (dot product of normalized vectors)
            similarities = np.dot(self.embeddings, query_embedding)

            # Get top-k indices
            if exclude_self:
                # Set similarity to self to -inf to exclude it
                similarities[app_idx] = -np.inf

            top_indices = np.argsort(similarities)[-top_k:][::-1]

            # Get results
            similar_apps = [self.app_ids[idx] for idx in top_indices]
            similarity_scores = [float(similarities[idx]) for idx in top_indices]

            # Update metrics
            latency_ms = (time.time() - start_time) * 1000
            self.metrics["total_queries"] += 1
            self.metrics["total_latency_ms"] += latency_ms
            self.metrics["avg_latency_ms"] = (
                self.metrics["total_latency_ms"] / self.metrics["total_queries"]
            )

            logger.debug(
                f"Found {len(similar_apps)} similar apps for {app_id} "
                f"in {latency_ms:.2f}ms"
            )

            return similar_apps, similarity_scores, latency_ms

        except Exception as e:
            self.metrics["errors"] += 1
            logger.error(f"Error finding similar apps: {str(e)}")
            raise

    def find_similar_by_embedding(
        self,
        query_embedding: np.ndarray,
        top_k: int = 10
    ) -> Tuple[List[str], List[float], float]:
        """
        Find similar apps based on a provided embedding vector.
        Useful for new apps without existing embeddings.

        Args:
            query_embedding: The embedding vector to query with
            top_k: Number of similar apps to return

        Returns:
            Tuple of (similar_app_ids, similarity_scores, latency_ms)
        """
        start_time = time.time()

        try:
            # Normalize query embedding
            query_embedding = query_embedding / np.linalg.norm(query_embedding)

            # Compute cosine similarities
            similarities = np.dot(self.embeddings, query_embedding)

            # Get top-k indices
            top_indices = np.argsort(similarities)[-top_k:][::-1]

            # Get results
            similar_apps = [self.app_ids[idx] for idx in top_indices]
            similarity_scores = [float(similarities[idx]) for idx in top_indices]

            # Update metrics
            latency_ms = (time.time() - start_time) * 1000
            self.metrics["total_queries"] += 1
            self.metrics["total_latency_ms"] += latency_ms
            self.metrics["avg_latency_ms"] = (
                self.metrics["total_latency_ms"] / self.metrics["total_queries"]
            )

            return similar_apps, similarity_scores, latency_ms

        except Exception as e:
            self.metrics["errors"] += 1
            logger.error(f"Error finding similar apps by embedding: {str(e)}")
            raise

    def get_metrics(self) -> Dict:
        """
        Get performance metrics for this service.

        Returns:
            Dictionary of metrics
        """
        return {
            "version": self.version,
            "total_apps": len(self.app_ids) if self.app_ids else 0,
            "embedding_dimension": self.embeddings.shape[1] if self.embeddings is not None else 0,
            **self.metrics
        }

    def get_app_embedding(self, app_id: str) -> np.ndarray:
        """
        Get the embedding vector for a specific app.

        Args:
            app_id: The app ID

        Returns:
            The embedding vector

        Raises:
            ValueError: If app_id is not found
        """
        if app_id not in self.app_ids:
            raise ValueError(f"App ID {app_id} not found in embeddings")

        app_idx = self.app_ids.index(app_id)
        return self.embeddings[app_idx]
