#!/bin/bash
set -euo pipefail

echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Starting AssureAlpha Fullstack App..."

if [ ! -d "backend" ]; then
    echo "Error: backend folder not found in current directory: $(pwd)"
    ls -la
    exit 1
fi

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

echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Setting up Playwright for browser automation..."

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BUNDLED_LIBS_DIR=""

if [ -d "$SCRIPT_DIR/playwright_libs" ]; then
    BUNDLED_LIBS_DIR="$SCRIPT_DIR/playwright_libs"
elif [ -d "$SCRIPT_DIR/../playwright_libs" ]; then
    BUNDLED_LIBS_DIR="$SCRIPT_DIR/../playwright_libs"
else
    TMP_PW=$(find /tmp -maxdepth 2 -type d -name "playwright_libs" 2>/dev/null | head -1)
    if [ -n "$TMP_PW" ] && [ -d "$TMP_PW" ]; then
        BUNDLED_LIBS_DIR="$TMP_PW"
    fi
fi
if [ -z "$BUNDLED_LIBS_DIR" ] && [ -d "../playwright_libs" ]; then
    BUNDLED_LIBS_DIR="../playwright_libs"
fi

if [ -n "$BUNDLED_LIBS_DIR" ] && [ -d "$BUNDLED_LIBS_DIR" ]; then
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Found bundled Playwright libraries at: $BUNDLED_LIBS_DIR"
    
    LIB_PATHS=""
    for libdir in $(find "$BUNDLED_LIBS_DIR" -type d -name "lib" 2>/dev/null); do
        LIB_PATHS="$LIB_PATHS:$libdir"
    done
    for libdir in $(find "$BUNDLED_LIBS_DIR" -type d -name "*-linux-gnu" 2>/dev/null); do
        LIB_PATHS="$LIB_PATHS:$libdir"
    done
    
    if [ -n "$LIB_PATHS" ]; then
        export LD_LIBRARY_PATH="${LD_LIBRARY_PATH}${LIB_PATHS}"
        echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - LD_LIBRARY_PATH updated with bundled libraries"
    fi
    
    if [ -d "$BUNDLED_LIBS_DIR/usr/share/fonts" ]; then
        export FONTCONFIG_PATH="$BUNDLED_LIBS_DIR/usr/share/fonts"
    fi
fi

echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Installing Playwright system dependencies (install-deps)..."
python -m playwright install-deps 2>&1 || true

if [ -z "$BUNDLED_LIBS_DIR" ] || [ ! -d "$BUNDLED_LIBS_DIR" ]; then
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - No bundled libs; attempting apt-get for Chromium deps..."
    export DEBIAN_FRONTEND=noninteractive
    apt-get update 2>/dev/null || true
    (apt-get install -y --no-install-recommends \
        libglib2.0-0 libnss3 libnspr4 libatk1.0-0 libatk-bridge2.0-0 \
        libcups2 libdrm2 libxcb1 libx11-xcb1 libxcursor1 libxkbcommon0 \
        libx11-6 libxcomposite1 libxdamage1 libxext6 libxfixes3 libxrandr2 \
        libxshmfence1 libgbm1 libpango-1.0-0 libpangocairo-1.0-0 libcairo2 \
        libcairo-gobject2 libasound2 libatspi2.0-0 libdbus-1-3 libgtk-3-0 \
        libgtk-4-1 libgdk-pixbuf-2.0-0 libenchant-2-2 libsecret-1-0 \
        libhyphen0 libgles2 libvpx7 libxslt1.1 libgstreamer1.0-0 \
        libgstreamer-plugins-base1.0-0 libgstreamer-plugins-bad1.0-0 \
        gstreamer1.0-plugins-good libgraphene-1.0-0 libevent-2.1-7 libopus0 \
        libharfbuzz-icu0 libwebpdemux2 libwebpmux3 libavif15 libmanette-0.2-0 \
        libwoff2dec1.0.2 libx264-164 flite1-dev libwayland-client0 \
        libwayland-server0 libxrender1 libxi6 libxtst6 fonts-liberation \
        2>/dev/null) || \
    (apt-get install -y --no-install-recommends \
        libglib2.0-0t64 libnss3 libnspr4 libatk1.0-0t64 libatk-bridge2.0-0t64 \
        libcups2t64 libdrm2 libxcb1 libx11-xcb1 libxcursor1 libxkbcommon0 \
        libx11-6 libxcomposite1 libxdamage1 libxext6 libxfixes3 libxrandr2 \
        libxshmfence1 libgbm1 libpango-1.0-0 libpangocairo-1.0-0 libcairo2 \
        libcairo-gobject2 libasound2t64 libatspi2.0-0t64 libdbus-1-3 libgtk-3-0 \
        libgtk-4-1 libgdk-pixbuf-2.0-0 libenchant-2-2 libsecret-1-0 \
        libhyphen0 libgles2 libvpx7 libxslt1.1 libgstreamer1.0-0 \
        libgstreamer-plugins-base1.0-0 libgstreamer-plugins-bad1.0-0 \
        gstreamer1.0-plugins-good libgraphene-1.0-0 libevent-2.1-7 libopus0 \
        libharfbuzz-icu0 libwebpdemux2 libwebpmux3 libavif15 libmanette-0.2-0 \
        libwoff2dec1.0.2 libx264-164 flite1-dev libwayland-client0 \
        libwayland-server0 libxrender1 libxi6 libxtst6 fonts-liberation \
        2>/dev/null) || echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - WARNING: apt-get install failed (may need root)"
fi

echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Installing Playwright Chromium (with-deps first for Azure)..."
if ! python -m playwright install --with-deps chromium 2>&1; then
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - install --with-deps failed, trying chromium only..."
    python -m playwright install chromium 2>&1 || npx playwright install chromium 2>/dev/null || true
fi
echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Playwright setup complete"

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
