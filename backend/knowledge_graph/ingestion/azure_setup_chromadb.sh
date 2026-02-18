#!/bin/bash
# Setup ChromaDB on Azure VM

echo "=============================================="
echo "CHROMADB SETUP ON AZURE VM"
echo "=============================================="

# Stop and remove any existing ChromaDB container
echo "Cleaning up existing containers..."
sudo docker stop chromadb 2>/dev/null || true
sudo docker rm chromadb 2>/dev/null || true

# Pull ChromaDB image
echo "Pulling ChromaDB image..."
sudo docker pull chromadb/chroma

# Run ChromaDB with Docker
echo "Starting ChromaDB Docker container..."
sudo docker run -d \
  --name chromadb \
  -p 8000:8000 \
  -v chroma_data:/chroma/chroma \
  chromadb/chroma

# Wait for ChromaDB to start
echo "Waiting 10 seconds for ChromaDB to start..."
sleep 10

# Check container status
echo ""
echo "Docker container status:"
sudo docker ps --filter name=chromadb

echo ""
echo "=============================================="
echo "✓ ChromaDB setup complete!"
echo "=============================================="
echo ""
echo "Connection details:"
echo "  Host: 4.240.103.6"
echo "  Port: 8000"
echo "  API: http://4.240.103.6:8000"
echo ""
