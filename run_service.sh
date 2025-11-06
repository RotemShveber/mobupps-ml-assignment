#!/bin/bash

# MobUpps ML Similarity Service - Quick Start Script

set -e

echo "=========================================="
echo "MobUpps ML Similarity Service"
echo "=========================================="
echo ""

# Check Python version
if ! command -v python3 &> /dev/null; then
    echo "❌ Error: Python 3 is not installed"
    exit 1
fi

echo "✓ Python 3 found"

# Check if embeddings files exist
if [ ! -f "mock_embeddings_v1.pkl" ] || [ ! -f "mock_embeddings_v2.pkl" ]; then
    echo "❌ Error: Embedding files not found"
    echo "Please ensure mock_embeddings_v1.pkl and mock_embeddings_v2.pkl are in the current directory"
    exit 1
fi

echo "✓ Embedding files found"

# Create virtual environment if it doesn't exist
if [ ! -d "venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv venv
fi

# Activate virtual environment
echo "Activating virtual environment..."
source venv/bin/activate

# Install dependencies
echo "Installing dependencies..."
pip install -q -r requirements.txt

echo "✓ Dependencies installed"
echo ""

# Run the service
echo "=========================================="
echo "Starting service on http://localhost:8000"
echo "=========================================="
echo ""
echo "API Documentation: http://localhost:8000/docs"
echo "Health Check: http://localhost:8000/health"
echo "Metrics: http://localhost:8000/metrics"
echo ""
echo "Press Ctrl+C to stop the service"
echo ""

uvicorn src.api.endpoints:app --host 0.0.0.0 --port 8000 --reload
