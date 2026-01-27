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

echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Current directory: $(pwd)"
echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - PORT: $PORT, HOST: $HOST"

if [ -d "../antenv" ]; then
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Activating virtual environment: ../antenv"
    source ../antenv/bin/activate
elif [ -d "antenv" ]; then
    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Activating virtual environment: antenv"
    source antenv/bin/activate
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
    
    # Build and Start Parivartak Client
    if [ -d "$PARIVARTAK_CLIENT_DIR" ]; then
        echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Setting up Parivartak Client..."
        cd "$PARIVARTAK_CLIENT_DIR"
        
        if [ ! -d "node_modules" ] || [ ! -d "build" ]; then
            echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Installing Parivartak client dependencies..."
            npm install --legacy-peer-deps
            
            if [ ! -d "build" ]; then
                echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Building Parivartak client..."
                npm run build || {
                    echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - ERROR: Parivartak client build failed!"
                    exit 1
                }
                echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Parivartak client build completed"
            fi
        else
            echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Parivartak client already built, skipping..."
        fi
        
        if [ ! -d "build" ]; then
            echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - ERROR: Parivartak client build folder not found!"
            exit 1
        fi
        
        npm install -g serve
        nohup serve -s build -l 3005 > /tmp/parivartak_client.log 2>&1 &
        echo "$(date -u +'%Y-%m-%dT%H:%M:%SZ') - Parivartak Client started on port 3005"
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
