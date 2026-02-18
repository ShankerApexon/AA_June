#!/bin/bash

# Complete Neo4j cleanup and fresh installation on Azure VM
# Run this on: aa_user@4.240.103.6

echo "============================================================"
echo "NEO4J COMPLETE CLEANUP & FRESH INSTALLATION"
echo "============================================================"
echo "Timestamp: $(date)"
echo ""

# ============================================================
# 1. STOP AND REMOVE EXISTING CONTAINERS
# ============================================================
echo "Step 1: Stopping and removing existing Neo4j containers..."
sudo docker stop neo4j 2>/dev/null || echo "  No running containers"
sudo docker rm -f neo4j 2>/dev/null || echo "  No containers to remove"
echo "✓ Containers cleaned up"
echo ""

# ============================================================
# 2. REMOVE VOLUMES
# ============================================================
echo "Step 2: Removing existing volumes..."
sudo docker volume rm neo4j_data 2>/dev/null || echo "  No neo4j_data volume"
echo "✓ Volumes cleaned up"
echo ""

# ============================================================
# 3. PRUNE SYSTEM
# ============================================================
echo "Step 3: Pruning Docker system..."
sudo docker system prune -f --volumes 2>/dev/null || echo "  No items to prune"
echo "✓ System pruned"
echo ""

# ============================================================
# 4. PULL LATEST NEO4J IMAGE
# ============================================================
echo "Step 4: Pulling latest Neo4j image..."
sudo docker pull neo4j:latest
echo "✓ Neo4j image pulled"
echo ""

# ============================================================
# 5. CREATE FRESH NEO4J INSTANCE
# ============================================================
echo "Step 5: Creating fresh Neo4j container..."

CONTAINER_ID=$(sudo docker run -d \
  --name neo4j \
  -p 7474:7474 \
  -p 7687:7687 \
  -e NEO4J_AUTH=neo4j/Assurealpha@123 \
  -v neo4j_data:/data \
  neo4j:latest)

echo "✓ Neo4j container created: $CONTAINER_ID"
echo ""

# ============================================================
# 6. WAIT FOR NEO4J TO START
# ============================================================
echo "Step 6: Waiting for Neo4j to start (30 seconds)..."
sleep 30
echo "✓ Wait complete"
echo ""

# ============================================================
# 7. CHECK STATUS
# ============================================================
echo "Step 7: Checking Neo4j status..."
echo ""
echo "Container status:"
sudo docker ps --filter name=neo4j --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"
echo ""

echo "============================================================"
echo "NEO4J LOGS (Last 50 lines)"
echo "============================================================"
sudo docker logs neo4j --tail 50
echo ""

# ============================================================
# 8. TEST LOCAL CONNECTIVITY
# ============================================================
echo "============================================================"
echo "TESTING LOCAL CONNECTIVITY"
echo "============================================================"
echo "Testing port 7687 (Bolt):"
sudo lsof -i :7687 2>/dev/null || echo "  Port check skipped"
echo ""

echo "Testing port 7474 (HTTP):"
sudo lsof -i :7474 2>/dev/null || echo "  Port check skipped"
echo ""

# ============================================================
# 9. SUMMARY
# ============================================================
echo "============================================================"
echo "FRESH NEO4J INSTALLATION COMPLETE"
echo "============================================================"
echo ""
echo "✅ Configuration Details:"
echo "   Host: 4.240.103.6"
echo "   Bolt Port: 7687"
echo "   HTTP Port: 7474"
echo "   Username: neo4j"
echo "   Password: Assurealpha@123"
echo ""
echo "✅ Next Steps:"
echo "   1. Add Azure firewall rule for port 7687 (if not done)"
echo "   2. Test connection from Windows"
echo "   3. Access Neo4j Browser: http://4.240.103.6:7474/browser"
echo ""
echo "============================================================"
