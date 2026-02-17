#!/bin/bash
# Setup Neo4j on Azure VM

echo "=============================================="
echo "NEO4J SETUP ON AZURE VM"
echo "=============================================="

# Stop and remove any existing Neo4j container
echo "Cleaning up existing containers..."
sudo docker stop neo4j 2>/dev/null || true
sudo docker rm neo4j 2>/dev/null || true

# Run Neo4j with Docker
echo "Starting Neo4j Docker container..."
sudo docker run -d \
  --name neo4j \
  -p 7474:7474 \
  -p 7687:7687 \
  -e NEO4J_AUTH=neo4j/Assurealpha@123 \
  neo4j:latest

# Wait for Neo4j to start
echo "Waiting 10 seconds for Neo4j to start..."
sleep 10

# Check container status
echo ""
echo "Docker container status:"
sudo docker ps --filter name=neo4j

echo ""
echo "=============================================="
echo "✓ Neo4j setup complete!"
echo "=============================================="
echo ""
echo "Connection details:"
echo "  Host: 4.240.103.6"
echo "  Port: 7687 (Bolt protocol)"
echo "  User: neo4j"
echo "  Password: Assurealpha@123"
echo ""
