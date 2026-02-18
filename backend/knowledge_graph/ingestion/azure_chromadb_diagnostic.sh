#!/bin/bash

# Comprehensive ChromaDB Diagnostic Script for Azure VM
# Run this on: aa_user@4.240.103.6

echo "============================================================"
echo "CHROMADB COMPREHENSIVE DIAGNOSTIC"
echo "============================================================"
echo "Timestamp: $(date)"
echo "User: $(whoami)"
echo "Hostname: $(hostname)"
echo ""

# ============================================================
# 1. DOCKER STATUS
# ============================================================
echo "============================================================"
echo "1. DOCKER INSTALLATION & STATUS"
echo "============================================================"
which docker && echo "✓ Docker is installed" || echo "✗ Docker is NOT installed"
docker --version 2>/dev/null || echo "✗ Cannot get Docker version"
echo ""

# ============================================================
# 2. CHROMADB CONTAINER STATUS
# ============================================================
echo "============================================================"
echo "2. CHROMADB CONTAINER STATUS"
echo "============================================================"
echo "All containers:"
sudo docker ps -a --filter "name=chroma" --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"
echo ""

# ============================================================
# 3. CHROMADB CONTAINER DETAILS
# ============================================================
echo "============================================================"
echo "3. CHROMADB CONTAINER DETAILS"
echo "============================================================"
if sudo docker ps --filter "name=chromadb" --quiet | grep -q .; then
    echo "✓ ChromaDB container is running"
    echo ""
    echo "Container Info:"
    sudo docker inspect chromadb --format='
    Name: {{.Name}}
    Image: {{.Config.Image}}
    Status: {{.State.Status}}
    Started: {{.State.StartedAt}}
    Ports: {{range $p, $conf := .NetworkSettings.Ports}}{{$p}} {{end}}
    '
else
    echo "✗ ChromaDB container is NOT running"
fi
echo ""

# ============================================================
# 4. PORT INFORMATION
# ============================================================
echo "============================================================"
echo "4. PORT INFORMATION"
echo "============================================================"
echo "Checking if ports 8000 is in use:"
sudo lsof -i :8000 2>/dev/null || echo "Port 8000: Available/Not in use"
echo ""

# ============================================================
# 5. CHROMADB LOGS
# ============================================================
echo "============================================================"
echo "5. CHROMADB RECENT LOGS (Last 30 lines)"
echo "============================================================"
if sudo docker ps --filter "name=chromadb" --quiet | grep -q .; then
    sudo docker logs chromadb --tail 30
else
    echo "Container not running - no logs available"
fi
echo ""

# ============================================================
# 6. DOCKER VOLUME INFORMATION
# ============================================================
echo "============================================================"
echo "6. DOCKER VOLUME INFORMATION"
echo "============================================================"
echo "All volumes:"
sudo docker volume ls
echo ""
echo "ChromaDB volume details:"
sudo docker volume inspect chroma_data 2>/dev/null || echo "chroma_data volume not found"
echo ""

# ============================================================
# 7. DISK USAGE
# ============================================================
echo "============================================================"
echo "7. DISK USAGE"
echo "============================================================"
echo "Overall disk usage:"
df -h /
echo ""
echo "Docker data directory:"
du -sh /var/lib/docker/ 2>/dev/null || echo "Could not determine Docker storage size"
echo ""

# ============================================================
# 8. CHROMADB API TEST
# ============================================================
echo "============================================================"
echo "8. CHROMADB API CONNECTIVITY TEST"
echo "============================================================"
echo "Testing ChromaDB API endpoint..."
curl -s -w "HTTP Status: %{http_code}\n" -o /dev/null http://localhost:8000/api/v1/ 2>/dev/null && echo "✓ API is responding" || echo "✗ API not responding"
echo ""
echo "Full API response:"
curl -s http://localhost:8000/api/v1/ 2>/dev/null | head -20 || echo "Could not reach API"
echo ""

# ============================================================
# 9. CHROMADB SYSTEM ENVIRONMENT
# ============================================================
echo "============================================================"
echo "9. CHROMADB ENVIRONMENT VARIABLES (in container)"
echo "============================================================"
if sudo docker ps --filter "name=chromadb" --quiet | grep -q .; then
    sudo docker exec chromadb env | grep -i chroma || echo "No CHROMA env vars found"
else
    echo "Container not running"
fi
echo ""

# ============================================================
# 10. MEMORY & CPU INFO
# ============================================================
echo "============================================================"
echo "10. SYSTEM RESOURCES"
echo "============================================================"
echo "Memory info:"
free -h
echo ""
echo "Container resource usage:"
sudo docker stats chromadb --no-stream 2>/dev/null || echo "Container not running or stats unavailable"
echo ""

# ============================================================
# 11. NETWORK STATUS
# ============================================================
echo "============================================================"
echo "11. NETWORK STATUS"
echo "============================================================"
echo "Network interfaces:"
ip addr show | grep -E "inet |name=" || ifconfig
echo ""

# ============================================================
# 12. CHROMADB DATA LOCATION
# ============================================================
echo "============================================================"
echo "12. CHROMADB DATA LOCATION & SIZE"
echo "============================================================"
echo "Checking mount points:"
sudo docker inspect chromadb --format='{{range .Mounts}}{{.Source}} -> {{.Destination}}{{println}}{{end}}' 2>/dev/null || echo "Could not determine mounts"
echo ""
echo "Volume data size:"
sudo du -sh /var/lib/docker/volumes/chroma_data/_data 2>/dev/null || echo "Cannot determine volume size"
echo ""

# ============================================================
# 13. SUMMARY
# ============================================================
echo "============================================================"
echo "SUMMARY"
echo "============================================================"
echo "Configuration Details:"
echo "  Host: 4.240.103.6"
echo "  Port: 8000"
echo "  URL: http://4.240.103.6:8000"
echo ""
if sudo docker ps --filter "name=chromadb" --quiet | grep -q .; then
    echo "✓ ChromaDB Container Status: RUNNING"
else
    echo "✗ ChromaDB Container Status: NOT RUNNING"
fi
echo ""
echo "Next Steps:"
echo "1. If not running: sudo docker start chromadb"
echo "2. If error: sudo docker logs chromadb"
echo "3. Test from Windows: python azure_test_chromadb.py"
echo ""
echo "============================================================"
echo "Report generated: $(date)"
echo "============================================================"
