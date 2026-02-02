#!/bin/bash
# =============================================================================
# AWS EC2 Deployment Script for AssureAlpha-Agentic
# Target: ubuntu@43.205.118.130
# Python Version: 3.13
# =============================================================================

set -e

echo "=============================================="
echo "  AssureAlpha-Agentic AWS EC2 Deployment"
echo "=============================================="
echo ""

# Configuration
APP_DIR="/home/ubuntu/AssureAlpha-Agentic"
EC2_PUBLIC_IP="43.205.118.130"
BACKEND_PORT=9000
FRONTEND_PORT=3000
PARIVARTAK_CLIENT_PORT=3005
PARIVARTAK_SERVER_PORT=5005
PYTHON_VERSION="python3.13"

cd "$APP_DIR"

echo "Configuration:"
echo "  APP_DIR: ${APP_DIR}"
echo "  EC2_PUBLIC_IP: ${EC2_PUBLIC_IP}"
echo "  BACKEND_PORT: ${BACKEND_PORT}"
echo "  FRONTEND_PORT: ${FRONTEND_PORT}"
echo "  PYTHON_VERSION: ${PYTHON_VERSION}"
echo ""

# =============================================================================
# Step 0: Cleanup - Remove old/unused files and caches
# =============================================================================
echo "[0/10] Cleanup - Removing old files and caches..."

# Stop all services first
echo "Stopping all services..."
sudo systemctl stop assurealpha-backend 2>/dev/null || true
sudo systemctl stop assurealpha-frontend 2>/dev/null || true
sudo systemctl stop parivartak-server 2>/dev/null || true
sudo systemctl stop parivartak-client 2>/dev/null || true

# Kill any stray processes on our ports
sudo kill $(sudo lsof -t -i:${BACKEND_PORT}) 2>/dev/null || true
sudo kill $(sudo lsof -t -i:${FRONTEND_PORT}) 2>/dev/null || true
sudo kill $(sudo lsof -t -i:${PARIVARTAK_CLIENT_PORT}) 2>/dev/null || true
sudo kill $(sudo lsof -t -i:${PARIVARTAK_SERVER_PORT}) 2>/dev/null || true

# Remove old log files (keep only last 5)
echo "Cleaning old log files..."
if [ -d "${APP_DIR}/logs" ]; then
    cd ${APP_DIR}/logs
    ls -t session_*.log 2>/dev/null | tail -n +6 | xargs rm -f 2>/dev/null || true
    cd ${APP_DIR}
fi

# Remove Parivartak client build folder (forces fresh dev mode)
echo "Removing old Parivartak client build folder..."
rm -rf ${APP_DIR}/Parivartak/parivartak-azure-open-ai-client/build 2>/dev/null || true

# Clean npm caches
echo "Cleaning npm caches..."
sudo rm -rf ~/.npm/_cacache 2>/dev/null || true
npm cache clean --force 2>/dev/null || true

# Remove Python bytecode files
echo "Cleaning Python cache files..."
find ${APP_DIR} -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
find ${APP_DIR} -type f -name "*.pyc" -delete 2>/dev/null || true

# Remove temporary files
echo "Cleaning temporary files..."
rm -rf ${APP_DIR}/tmp/* 2>/dev/null || true
rm -rf /tmp/playwright* 2>/dev/null || true

# Fix permissions
echo "Fixing permissions..."
sudo chown -R ubuntu:ubuntu ~/.npm 2>/dev/null || true
sudo chown -R ubuntu:ubuntu "$APP_DIR"

echo "Cleanup complete."

# =============================================================================
# Step 1: System Dependencies
# =============================================================================
echo ""
echo "[1/10] Installing system dependencies..."
sudo apt-get update -y

# Install Python 3.13 and venv
sudo apt-get install -y python3.13 python3.13-venv python3.13-dev

# Install other dependencies (Ubuntu 24.04 package names)
sudo apt-get install -y \
    nginx \
    git \
    curl \
    wget \
    build-essential \
    libnss3 \
    libnspr4 \
    libglib2.0-0 \
    libatk1.0-0t64 \
    libatk-bridge2.0-0t64 \
    libcups2t64 \
    libdrm2 \
    libdbus-1-3 \
    libxkbcommon0 \
    libxcomposite1 \
    libxdamage1 \
    libxfixes3 \
    libxrandr2 \
    libgbm1 \
    libpango-1.0-0 \
    libcairo2 \
    libasound2t64 \
    libatspi2.0-0t64 \
    libx11-6 \
    libxcb1 \
    libxext6 \
    fonts-liberation \
    xdg-utils || true

# Install Node.js 20.x if not already installed
if ! command -v node &> /dev/null || [[ $(node --version | cut -d. -f1 | tr -d 'v') -lt 18 ]]; then
    echo "Installing Node.js 20.x..."
    curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
    sudo apt-get install -y nodejs
fi

echo "Node.js version: $(node --version)"
echo "npm version: $(npm --version)"
echo "Python version: $(${PYTHON_VERSION} --version)"

# =============================================================================
# Step 2: Python Virtual Environment
# =============================================================================
echo ""
echo "[2/10] Setting up Python virtual environment with ${PYTHON_VERSION}..."

if [ -d "venv" ]; then
    echo "Removing existing venv..."
    rm -rf venv
fi

${PYTHON_VERSION} -m venv venv
source venv/bin/activate

echo "Installing Python dependencies..."
pip install --upgrade pip
pip install -r requirements.txt

# =============================================================================
# Step 3: Install Playwright (via pip)
# =============================================================================
echo ""
echo "[3/10] Installing Playwright..."

# Install playwright via pip
pip install playwright

# Install chromium browser using python module
${PYTHON_VERSION} -m playwright install chromium || true

# Install system dependencies for playwright
sudo ${PYTHON_VERSION} -m playwright install-deps chromium 2>/dev/null || true

# =============================================================================
# Step 4: Configure AWS Settings
# =============================================================================
echo ""
echo "[4/10] Configuring AWS settings..."

# Copy AWS config as active config
if [ -f "config/aws_app.setting.json" ]; then
    cp config/aws_app.setting.json config/app.setting.json
    echo "AWS configuration applied."
fi

# Update frontend config
cat > react_frontend/src/app_config.json << EOF
{
    "BACKEND_URL": "http://${EC2_PUBLIC_IP}:${BACKEND_PORT}",
    "FRONTEND_URL": "http://${EC2_PUBLIC_IP}:${FRONTEND_PORT}",
    "BACKEND_PORT": ${BACKEND_PORT},
    "FRONTEND_PORT": ${FRONTEND_PORT},
    "BACKEND_HOST": "0.0.0.0",
    "FRONTEND_HOST": "0.0.0.0",
    "APP_HOST": "0.0.0.0",
    "APP_PORT": ${BACKEND_PORT}
}
EOF
echo "Frontend config updated with EC2 IP: ${EC2_PUBLIC_IP}"

# =============================================================================
# Step 5: Build React Frontend (fix rollup bug)
# =============================================================================
echo ""
echo "[5/10] Building React frontend..."

cd react_frontend

# Fix rollup bug: remove both package-lock.json and node_modules
echo "Cleaning npm cache and reinstalling..."
rm -rf node_modules package-lock.json 2>/dev/null || true
npm cache clean --force 2>/dev/null || true

# Fresh install
npm install

# Build using npx
npx vite build || {
    echo "Vite build failed, will use dev mode instead"
}

cd "$APP_DIR"

# =============================================================================
# Step 6: Setup Parivartak Services (with --legacy-peer-deps)
# =============================================================================
echo ""
echo "[6/10] Setting up Parivartak services..."

if [ -d "Parivartak/parivartak-azure-open-ai-server" ]; then
    echo "Installing Parivartak Server dependencies..."
    cd Parivartak/parivartak-azure-open-ai-server
    rm -rf node_modules package-lock.json 2>/dev/null || true
    npm install --legacy-peer-deps || {
        echo "Parivartak server install failed, trying with --force..."
        npm install --force || true
    }
    cd "$APP_DIR"
fi

if [ -d "Parivartak/parivartak-azure-open-ai-client" ]; then
    echo "Installing Parivartak Client dependencies..."
    cd Parivartak/parivartak-azure-open-ai-client
    
    # CRITICAL: Remove old build folder (prevents serving cached old version)
    echo "Removing old build folder..."
    rm -rf build 2>/dev/null || true
    
    # Complete cleanup - force remove everything
    sudo rm -rf node_modules 2>/dev/null || true
    rm -rf package-lock.json 2>/dev/null || true
    rm -rf node_modules/.cache 2>/dev/null || true
    
    # Fresh install WITHOUT postinstall scripts (prevents auto-build)
    echo "Installing dependencies (ignoring scripts)..."
    npm install --legacy-peer-deps --ignore-scripts || {
        echo "First install attempt failed, retrying with --force..."
        npm install --force --ignore-scripts || true
    }
    
    # Explicitly install react-scripts (often missing after ignore-scripts)
    echo "Installing react-scripts explicitly..."
    npm install react-scripts@5.0.1 --legacy-peer-deps --save || {
        echo "react-scripts install failed, trying alternative..."
        npm install react-scripts --legacy-peer-deps --save || true
    }
    
    # Install ajv dependencies to fix codegen error
    echo "Installing ajv dependencies..."
    npm install ajv@8.12.0 ajv-keywords@5.1.0 schema-utils@4.2.0 --legacy-peer-deps --save || true
    
    # Verify react-scripts is installed
    if [ -f "node_modules/.bin/react-scripts" ]; then
        echo "react-scripts installed successfully"
        # DO NOT build - we want to run in dev mode which auto-sets email
    else
        echo "WARNING: react-scripts not found, Parivartak client may not work"
    fi
    
    cd "$APP_DIR"
fi

# =============================================================================
# Step 7: Configure Nginx
# =============================================================================
echo ""
echo "[7/10] Configuring Nginx..."

sudo tee /etc/nginx/sites-available/assurealpha << EOF
server {
    listen 80;
    server_name ${EC2_PUBLIC_IP};

    # Main React Frontend
    location / {
        proxy_pass http://127.0.0.1:${FRONTEND_PORT};
        proxy_http_version 1.1;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection 'upgrade';
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_cache_bypass \$http_upgrade;
    }

    # Backend API
    location /api {
        proxy_pass http://127.0.0.1:${BACKEND_PORT};
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_read_timeout 300s;
        proxy_connect_timeout 75s;
    }

    # Parivartak Client
    location /parivartak {
        proxy_pass http://127.0.0.1:${PARIVARTAK_CLIENT_PORT};
        proxy_http_version 1.1;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection 'upgrade';
        proxy_set_header Host \$host;
        proxy_cache_bypass \$http_upgrade;
    }
}
EOF

sudo ln -sf /etc/nginx/sites-available/assurealpha /etc/nginx/sites-enabled/
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx

# =============================================================================
# Step 8: Create Systemd Services
# =============================================================================
echo ""
echo "[8/10] Creating systemd services..."

# Backend Service
sudo tee /etc/systemd/system/assurealpha-backend.service << EOF
[Unit]
Description=AssureAlpha Backend API
After=network.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=${APP_DIR}/backend
Environment="PATH=${APP_DIR}/venv/bin:/usr/local/bin:/usr/bin:/bin"
Environment="PYTHONPATH=${APP_DIR}"
ExecStart=${APP_DIR}/venv/bin/python app_react.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF

# Frontend Service (using npx vite in dev mode)
sudo tee /etc/systemd/system/assurealpha-frontend.service << EOF
[Unit]
Description=AssureAlpha React Frontend
After=network.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=${APP_DIR}/react_frontend
Environment="PATH=/usr/local/bin:/usr/bin:/bin"
ExecStart=/usr/bin/npm run dev -- --host 0.0.0.0 --port ${FRONTEND_PORT}
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF

# Parivartak Server Service (if exists)
if [ -d "${APP_DIR}/Parivartak/parivartak-azure-open-ai-server" ]; then
sudo tee /etc/systemd/system/parivartak-server.service << EOF
[Unit]
Description=Parivartak Server
After=network.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=${APP_DIR}/Parivartak/parivartak-azure-open-ai-server
Environment="PATH=/usr/local/bin:/usr/bin:/bin"
ExecStart=/usr/bin/npm start
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl enable parivartak-server
fi

# Parivartak Client Service (dev mode, no browser, auto-email)
if [ -d "${APP_DIR}/Parivartak/parivartak-azure-open-ai-client" ]; then
sudo tee /etc/systemd/system/parivartak-client.service << EOF
[Unit]
Description=Parivartak Client (Dev Mode)
After=network.target parivartak-server.service

[Service]
Type=simple
User=ubuntu
WorkingDirectory=${APP_DIR}/Parivartak/parivartak-azure-open-ai-client
Environment="PATH=/usr/local/bin:/usr/bin:/bin"
Environment="PORT=${PARIVARTAK_CLIENT_PORT}"
Environment="BROWSER=none"
Environment="CI=true"
ExecStart=/usr/bin/npm start
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl enable parivartak-client
fi

# =============================================================================
# Step 9: Start All Services
# =============================================================================
echo ""
echo "[9/10] Starting all services..."

sudo systemctl daemon-reload
sudo systemctl enable assurealpha-backend assurealpha-frontend nginx

# Stop any existing services first (in case they didn't stop earlier)
sudo systemctl stop assurealpha-backend 2>/dev/null || true
sudo systemctl stop assurealpha-frontend 2>/dev/null || true
sudo systemctl stop parivartak-server 2>/dev/null || true
sudo systemctl stop parivartak-client 2>/dev/null || true

# Kill any stray processes again
sudo kill $(sudo lsof -t -i:${BACKEND_PORT}) 2>/dev/null || true
sudo kill $(sudo lsof -t -i:${FRONTEND_PORT}) 2>/dev/null || true
sudo kill $(sudo lsof -t -i:${PARIVARTAK_CLIENT_PORT}) 2>/dev/null || true
sudo kill $(sudo lsof -t -i:${PARIVARTAK_SERVER_PORT}) 2>/dev/null || true

sleep 2

# Start services
sudo systemctl start nginx
sudo systemctl start assurealpha-backend
sleep 3
sudo systemctl start assurealpha-frontend

# Start Parivartak if available
if [ -f "/etc/systemd/system/parivartak-server.service" ]; then
    sudo systemctl start parivartak-server
    sleep 2
fi
if [ -f "/etc/systemd/system/parivartak-client.service" ]; then
    sudo systemctl start parivartak-client
fi

# =============================================================================
# Step 10: Verify Deployment
# =============================================================================
echo ""
echo "[10/10] Verifying deployment..."

# Wait for services to stabilize
sleep 5

echo ""
echo "=============================================="
echo "  Deployment Complete!"
echo "=============================================="
echo ""
echo "Checking service status..."
echo ""
echo "--- Backend Status ---"
sudo systemctl status assurealpha-backend --no-pager -l | head -10
echo ""
echo "--- Frontend Status ---"
sudo systemctl status assurealpha-frontend --no-pager -l | head -10
echo ""
echo "--- Parivartak Server Status ---"
sudo systemctl status parivartak-server --no-pager -l 2>/dev/null | head -5 || echo "Not installed"
echo ""
echo "--- Parivartak Client Status ---"
sudo systemctl status parivartak-client --no-pager -l 2>/dev/null | head -5 || echo "Not installed"
echo ""
echo "--- Nginx Status ---"
sudo systemctl status nginx --no-pager -l | head -5
echo ""

# Check ports
echo "--- Listening Ports ---"
sudo netstat -tlpn 2>/dev/null | grep -E '(3000|3005|5005|9000|80)' || \
    sudo ss -tlpn | grep -E '(3000|3005|5005|9000|80)' || true
echo ""

echo "=============================================="
echo "  Access URLs"
echo "=============================================="
echo ""
echo "  Main App:     http://${EC2_PUBLIC_IP}"
echo "  Backend API:  http://${EC2_PUBLIC_IP}:${BACKEND_PORT}/api"
echo "  API Docs:     http://${EC2_PUBLIC_IP}:${BACKEND_PORT}/docs"
echo "  Frontend:     http://${EC2_PUBLIC_IP}:${FRONTEND_PORT}"
echo "  Parivartak:   http://${EC2_PUBLIC_IP}:${PARIVARTAK_CLIENT_PORT}"
echo ""
echo "=============================================="
echo "  Useful Commands"
echo "=============================================="
echo ""
echo "  View logs:"
echo "    sudo journalctl -u assurealpha-backend -f"
echo "    sudo journalctl -u assurealpha-frontend -f"
echo "    sudo journalctl -u parivartak-client -f"
echo ""
echo "  Restart services:"
echo "    sudo systemctl restart assurealpha-backend"
echo "    sudo systemctl restart assurealpha-frontend"
echo "    sudo systemctl restart parivartak-server"
echo "    sudo systemctl restart parivartak-client"
echo ""
echo "  Check status:"
echo "    sudo systemctl status assurealpha-backend"
echo "    sudo systemctl status assurealpha-frontend"
echo ""
echo "=============================================="
echo "  IMPORTANT: Clear browser cache (Ctrl+Shift+R)"
echo "  or use Incognito mode when testing!"
echo "=============================================="
echo ""
