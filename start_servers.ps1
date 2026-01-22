# PowerShell script to start both servers
# Usage: .\start_servers.ps1

Write-Host "Starting AssureAlpha React App..." -ForegroundColor Cyan
Write-Host "=================================" -ForegroundColor Cyan

# Set working directory to script location
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ScriptDir

# Check if virtual environment exists
$VenvPath = "..\venv\Scripts\python.exe"
if (Test-Path $VenvPath) {
    Write-Host "✓ Found virtual environment: $VenvPath" -ForegroundColor Green
    $PythonCmd = $VenvPath
} else {
    Write-Host "Virtual environment not found, using system Python" -ForegroundColor Yellow
    $PythonCmd = "python"
}

# Check if React frontend exists
$FrontendDir = "react_frontend"
if (-not (Test-Path $FrontendDir)) {
    Write-Host "React frontend directory not found: $FrontendDir" -ForegroundColor Red
    exit 1
}

# Check if node_modules exists
$NodeModules = Join-Path $FrontendDir "node_modules"
if (-not (Test-Path $NodeModules)) {
    Write-Host "node_modules not found. Running 'npm install'..." -ForegroundColor Yellow
    try {
        Set-Location $FrontendDir
        npm install
        if ($LASTEXITCODE -ne 0) {
            Write-Host "npm install failed" -ForegroundColor Red
            exit 1
        }
        Write-Host "npm install completed" -ForegroundColor Green
        Set-Location $ScriptDir
    } catch {
        Write-Host "npm install failed: $_" -ForegroundColor Red
        exit 1
    }
}

$configOutput = python -c "import sys; sys.path.insert(0, '.'); from config.config_file import BACKEND_URL, FRONTEND_URL, APP_PORT, FRONTEND_PORT; print(f'{BACKEND_URL}|{FRONTEND_URL}|{APP_PORT}|{FRONTEND_PORT}')" 2>$null
if ($configOutput) {
    $configParts = $configOutput -split '\|'
    $BackendUrl = $configParts[0]
    $FrontendUrl = $configParts[1]
    $BackendPort = $configParts[2]
    $FrontendPort = $configParts[3]
    $BackendHost = "localhost"
    $FrontendHost = "localhost"
} else {
    Write-Host "Warning: Could not read config_file.py, using defaults" -ForegroundColor Yellow
    $BackendUrl = "http://localhost:9000"
    $FrontendUrl = "http://localhost:3000"
    $BackendPort = "9000"
    $FrontendPort = "3000"
    $BackendHost = "localhost"
    $FrontendHost = "localhost"
}

Write-Host ""
Write-Host "Starting servers..." -ForegroundColor Cyan
Write-Host "  Backend:  $BackendUrl (FastAPI with React endpoints)" -ForegroundColor Cyan
Write-Host "  Frontend: $FrontendUrl (React + Vite)" -ForegroundColor Cyan
Write-Host ""

# Start backend server
Write-Host "Starting backend server..." -ForegroundColor Blue
$BackendJob = Start-Job -ScriptBlock {
    param($PythonCmd, $BackendDir)
    Set-Location $BackendDir
    & $PythonCmd app_react.py
} -ArgumentList $PythonCmd, "backend"

# Wait a moment for backend to start
Start-Sleep -Seconds 3

# Start frontend server
Write-Host "Starting frontend server..." -ForegroundColor Blue
$FrontendJob = Start-Job -ScriptBlock {
    param($FrontendDir)
    Set-Location $FrontendDir
    npm run dev
} -ArgumentList $FrontendDir

# Wait for both servers to be ready
Write-Host "Waiting for servers to start..." -ForegroundColor Yellow
$BackendReady = $false
$FrontendReady = $false
$Timeout = 60
$Elapsed = 0

while ($Elapsed -lt $Timeout -and (-not $BackendReady -or -not $FrontendReady)) {
    Start-Sleep -Seconds 2
    $Elapsed += 2
    
    # Check backend
    if (-not $BackendReady) {
        try {
            $BackendHealthUrl = "${BackendUrl}/health"
            $Response = Invoke-WebRequest -Uri $BackendHealthUrl -UseBasicParsing -TimeoutSec 2
            if ($Response.StatusCode -eq 200) {
                $BackendReady = $true
                Write-Host "✓ Backend server is ready" -ForegroundColor Green
            }
        } catch {
            # Backend not ready yet
        }
    }
    
    # Check frontend
    if (-not $FrontendReady) {
        try {
            $Response = Invoke-WebRequest -Uri $FrontendUrl -UseBasicParsing -TimeoutSec 2
            if ($Response.StatusCode -eq 200) {
                $FrontendReady = $true
                Write-Host "✓ Frontend server is ready" -ForegroundColor Green
            }
        } catch {
            # Frontend not ready yet
        }
    }
}

if ($BackendReady -and $FrontendReady) {
    Write-Host ""
    Write-Host "Both servers are ready!" -ForegroundColor Green
    Write-Host "Opening React app in browser..." -ForegroundColor Cyan
    Start-Sleep -Seconds 2
    Start-Process $FrontendUrl
} else {
    Write-Host ""
    Write-Host "Some servers may not be ready. Check the output above." -ForegroundColor Yellow
}

Write-Host ""
Write-Host "Press Ctrl+C to stop all servers" -ForegroundColor Yellow
Write-Host "=================================" -ForegroundColor Cyan

try {
    # Keep script running and show job output
    while ($true) {
        # Show backend output
        $BackendOutput = Receive-Job $BackendJob
        if ($BackendOutput) {
            Write-Host "[BACKEND] $BackendOutput" -ForegroundColor Blue
        }
        
        # Show frontend output
        $FrontendOutput = Receive-Job $FrontendJob
        if ($FrontendOutput) {
            Write-Host "[FRONTEND] $FrontendOutput" -ForegroundColor Green
        }
        
        Start-Sleep -Seconds 1
    }
} finally {
    Write-Host "Stopping servers..." -ForegroundColor Yellow
    Stop-Job $BackendJob, $FrontendJob
    Remove-Job $BackendJob, $FrontendJob
    Write-Host "Shutdown complete." -ForegroundColor Cyan
}
