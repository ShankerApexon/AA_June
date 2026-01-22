#!/bin/bash

# Cross-platform server startup script for macOS and Linux
# This script sets up proper Unicode support and runs the Python script

# Set Unicode support
export PYTHONIOENCODING=utf-8
export PYTHONUTF8=1
export LC_ALL=en_US.UTF-8
export LANG=en_US.UTF-8

# Check if Python is available
if command -v python3 &> /dev/null; then
    PYTHON_CMD="python3"
elif command -v python &> /dev/null; then
    PYTHON_CMD="python"
else
    echo "Error: Python not found. Please install Python 3.7 or higher."
    exit 1
fi

# Check if the Python script exists
if [ ! -f "start_servers.py" ]; then
    echo "Error: start_servers.py not found in current directory."
    exit 1
fi

# Run the Python script with all arguments passed through
$PYTHON_CMD start_servers.py "$@"
