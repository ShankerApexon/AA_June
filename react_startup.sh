#!/bin/bash
set -euo pipefail

echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Starting AssureAlpha Fullstack App..."

if [ ! -d "backend" ]; then
    echo "Error: backend folder not found in current directory: $(pwd)"
    ls -la
    exit 1
fi

APP_ROOT="$(pwd)"
cd backend || { echo "Failed to change to backend directory"; exit 1; }

PORT="${PORT:-9000}"
HOST="${HOST:-0.0.0.0}"
APP_MODULE="${APP_MODULE:-app_react:app}"
WORKERS="${WORKERS:-2}"

if command -v python3 >/dev/null 2>&1; then
    PYTHON_CMD="python3"
elif command -v python >/dev/null 2>&1; then
    PYTHON_CMD="python"
else
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - ERROR: python3 or python not found in PATH"
    exit 1
fi

echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Current directory: $(pwd)"
echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - PORT: $PORT, HOST: $HOST"

if [ -d "../antenv" ]; then
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Activating virtual environment: ../antenv"
    source ../antenv/bin/activate
elif [ -d "antenv" ]; then
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Activating virtual environment: antenv"
    source antenv/bin/activate
else
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - No venv found. Creating ../antenv and installing dependencies..."
    "$PYTHON_CMD" -m venv ../antenv || { echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - ERROR: venv creation failed"; exit 1; }
    source ../antenv/bin/activate
    pip install --upgrade pip
    if [ -f "../requirements.txt" ]; then
        echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Installing from ../requirements.txt"
        pip install -r ../requirements.txt || { echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - WARNING: pip install -r failed, trying uvicorn+gunicorn only"; pip install gunicorn uvicorn; }
    else
        pip install gunicorn uvicorn
    fi
fi

echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Python path: $(which python)"
echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Python version: $(python --version)"
echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Pip path: $(which pip)"
echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Current directory contents:"
ls -la . || echo "Cannot list current directory"
echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Parent directory contents:"
ls -la .. || echo "Cannot list parent directory"

REQUIREMENTS_FILE=""
if [ -f "../requirements.txt" ]; then
    REQUIREMENTS_FILE="../requirements.txt"
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Found requirements.txt at ../requirements.txt"
elif [ -f "requirements.txt" ]; then
    REQUIREMENTS_FILE="requirements.txt"
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Found requirements.txt at requirements.txt"
else
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - WARNING: requirements.txt not found in current or parent directory"
fi

echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Checking for uvicorn..."
if ! python -c "import uvicorn" 2>/dev/null; then
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - uvicorn not found. Installing dependencies..."
    pip install --upgrade pip
    if [ -n "$REQUIREMENTS_FILE" ]; then
        echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Installing from $REQUIREMENTS_FILE"
        pip install -r "$REQUIREMENTS_FILE"
    else
        echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Installing gunicorn and uvicorn directly..."
        pip install gunicorn==21.2.0 uvicorn==0.34.0
    fi
else
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - uvicorn is already installed"
fi

echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Verifying installations..."
if ! python -c "import gunicorn" 2>/dev/null; then
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - ERROR: gunicorn not found after installation!"
    pip install gunicorn==21.2.0
fi

if ! python -c "import uvicorn" 2>/dev/null; then
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - ERROR: uvicorn not found after installation!"
    pip install uvicorn==0.34.0
    if ! python -c "import uvicorn" 2>/dev/null; then
        echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - FATAL: uvicorn installation failed!"
        exit 1
    fi
fi

echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Dependencies verified successfully"
echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Gunicorn version: $(python -c 'import gunicorn; print(gunicorn.__version__)' 2>/dev/null || echo 'unknown')"
echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Uvicorn version: $(python -c 'import uvicorn; print(uvicorn.__version__)' 2>/dev/null || echo 'unknown')"

echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - [Playwright] Setting up browser automation (APP_ROOT=$APP_ROOT)"

BUNDLED_LIBS_DIR=""
if [ -d "$APP_ROOT/playwright_libs" ]; then
    BUNDLED_LIBS_DIR="$APP_ROOT/playwright_libs"
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - [Playwright] Found bundled libs at: $BUNDLED_LIBS_DIR"
else
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - [Playwright] No playwright_libs at $APP_ROOT/playwright_libs (will try install-deps or apt-get)"
fi

if [ -n "$BUNDLED_LIBS_DIR" ] && [ -d "$BUNDLED_LIBS_DIR" ]; then
    LIB_PATHS=""
    for libdir in $(find "$BUNDLED_LIBS_DIR" -type d -name "lib" 2>/dev/null); do
        LIB_PATHS="${LIB_PATHS}:${libdir}"
    done
    for libdir in $(find "$BUNDLED_LIBS_DIR" -type d -name "*-linux-gnu" 2>/dev/null); do
        LIB_PATHS="${LIB_PATHS}:${libdir}"
    done
    if [ -n "$LIB_PATHS" ]; then
        export LD_LIBRARY_PATH="${LD_LIBRARY_PATH}${LIB_PATHS}"
        echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - [Playwright] LD_LIBRARY_PATH set (bundled libs). Value: $LD_LIBRARY_PATH"
    else
        echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - [Playwright] WARNING: No lib dirs found under $BUNDLED_LIBS_DIR (find lib / *-linux-gnu returned empty)"
    fi
    if [ -d "$BUNDLED_LIBS_DIR/usr/share/fonts" ]; then
        export FONTCONFIG_PATH="$BUNDLED_LIBS_DIR/usr/share/fonts"
        echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - [Playwright] FONTCONFIG_PATH set"
    fi
fi

echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - [Playwright] Running: python -m playwright install-deps"
if python -m playwright install-deps 2>&1; then
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - [Playwright] install-deps completed successfully"
else
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - [Playwright] install-deps failed (expected on Azure without root). Relying on bundled libs or apt-get fallback."
fi

if [ -z "$BUNDLED_LIBS_DIR" ] || [ ! -d "$BUNDLED_LIBS_DIR" ]; then
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - [Playwright] No bundled libs; attempting apt-get for Chromium deps..."
    export DEBIAN_FRONTEND=noninteractive
    apt-get update 2>/dev/null || true
    if apt-get install -y --no-install-recommends \
        libglib2.0-0 libnss3 libnspr4 libatk1.0-0 libatk-bridge2.0-0 \
        libcups2 libdrm2 libxcb1 libx11-xcb1 libxcursor1 libxkbcommon0 \
        libx11-6 libxcomposite1 libxdamage1 libxext6 libxfixes3 libxrandr2 \
        libxshmfence1 libgbm1 libpango-1.0-0 libpangocairo-1.0-0 libcairo2 \
        libcairo-gobject2 libasound2 libatspi2.0-0 libdbus-1-3 fonts-liberation \
        2>&1; then
        echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - [Playwright] apt-get install succeeded"
    else
        echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - [Playwright] apt-get install failed (may need root). Check bundled libs or deploy with playwright_libs in zip."
    fi
fi

echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - [Playwright] Installing Chromium: python -m playwright install chromium"
if python -m playwright install chromium 2>&1; then
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - [Playwright] Chromium installed successfully"
else
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - [Playwright] Chromium install failed. Trying: python -m playwright install --with-deps chromium"
    if python -m playwright install --with-deps chromium 2>&1; then
        echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - [Playwright] Chromium installed with --with-deps"
    else
        echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - [Playwright] ERROR: Chromium install failed. Check logs above. Ensure playwright_libs is in deploy zip and LD_LIBRARY_PATH is set."
    fi
fi

echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - [Playwright] Verifying: python -c \"from playwright.sync_api import sync_playwright; ...\""
if python -c "
from playwright.sync_api import sync_playwright
p = sync_playwright().start()
b = p.chromium.launch(headless=True)
b.close()
p.stop()
print('OK')
" 2>&1; then
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - [Playwright] Verification passed: Chromium launches successfully"
else
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - [Playwright] ERROR: Verification failed. Chromium did not launch. Check LD_LIBRARY_PATH and missing dependencies above."
fi

echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - [Playwright] Setup complete"

if command -v npx >/dev/null 2>&1; then
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - [Playwright Node] Running: npx playwright install"
    npx playwright install 2>&1 || true
else
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - [Playwright Node] npx not found (skipping npx playwright install)"
fi

# Start Parivartak services in background AFTER Gunicorn starts
start_parivartak() {
    sleep 15  # Wait for Gunicorn to fully start
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Starting Parivartak background setup..."
    
    ORIGINAL_DIR=$(pwd)
    APP_ROOT=$(dirname "$ORIGINAL_DIR")
    
    # Install Node.js via nvm if not available
    if ! command -v node &> /dev/null; then
        echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Installing Node.js..."
        export NVM_DIR="$HOME/.nvm"
        if [ ! -d "$NVM_DIR" ]; then
            curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.39.7/install.sh | bash
        fi
        [ -s "$NVM_DIR/nvm.sh" ] && \. "$NVM_DIR/nvm.sh"
        nvm install 20 && nvm use 20
    fi
    
    # Source nvm if installed
    export NVM_DIR="$HOME/.nvm"
    [ -s "$NVM_DIR/nvm.sh" ] && \. "$NVM_DIR/nvm.sh"

    if command -v npx >/dev/null 2>&1; then
        echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - [Playwright Node] Running (background): npx playwright install"
        npx playwright install 2>&1 || true
    fi
    
    PARIVARTAK_SERVER_DIR="$APP_ROOT/Parivartak/parivartak-azure-open-ai-server"
    PARIVARTAK_CLIENT_DIR="$APP_ROOT/Parivartak/parivartak-azure-open-ai-client"
    
    # Start Parivartak Server with auto-restart on crash
    if [ -d "$PARIVARTAK_SERVER_DIR" ]; then
        echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Setting up Parivartak Server..."
        cd "$PARIVARTAK_SERVER_DIR"
        [ ! -d "node_modules" ] && npm install --legacy-peer-deps
        
        # Create a wrapper script that restarts on crash
        cat > /tmp/parivartak_server_wrapper.sh << 'WRAPPER'
#!/bin/bash
export NVM_DIR="$HOME/.nvm"
[ -s "$NVM_DIR/nvm.sh" ] && \. "$NVM_DIR/nvm.sh"
cd "$1"
while true; do
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Starting Parivartak Server..."
    npm start
    EXIT_CODE=$?
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Parivartak Server exited with code $EXIT_CODE, restarting in 5s..."
    sleep 5
done
WRAPPER
        chmod +x /tmp/parivartak_server_wrapper.sh
        nohup /tmp/parivartak_server_wrapper.sh "$PARIVARTAK_SERVER_DIR" > /tmp/parivartak_server.log 2>&1 &
        echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Parivartak Server started on port 5005 with auto-restart"
    fi
    
    sleep 5
    
    # Serve Parivartak Client (pre-built)
    if [ -d "$PARIVARTAK_CLIENT_DIR" ]; then
        echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Setting up Parivartak Client..."
        cd "$PARIVARTAK_CLIENT_DIR"
        
        if [ -d "build" ]; then
            echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Pre-built Parivartak client found, serving..."
            npm install -g serve 2>/dev/null || true
            nohup serve -s build -l 3005 > /tmp/parivartak_client.log 2>&1 &
            echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Parivartak Client started on port 3005"
        else
            echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - WARNING: Parivartak client build folder not found, skipping client setup"
        fi
    fi
    
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Parivartak setup complete"
}

# Start Parivartak in background (non-blocking)
start_parivartak >> /tmp/parivartak_setup.log 2>&1 &

echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Launching Gunicorn on $HOST:$PORT for $APP_MODULE"

exec gunicorn --bind "$HOST:$PORT" \
  --workers "$WORKERS" \
  --worker-class uvicorn.workers.UvicornWorker \
  --log-level info \
  --timeout 300 \
  --graceful-timeout 60 \
  --keep-alive 65 \
  --access-logfile - \
  --error-logfile - \
  "$APP_MODULE"
