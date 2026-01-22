#!/bin/bash
# Setup script for Linux servers (Ubuntu/Debian)
# Installs Node.js, npm, and Playwright system dependencies

set -e  # Exit on error

echo "🚀 Setting up dependencies for AssureAlpha Agentic on Linux..."
echo ""

# Detect Linux distribution
if [ -f /etc/os-release ]; then
    . /etc/os-release
    OS=$ID
    VER=$VERSION_ID
else
    echo "❌ Cannot detect Linux distribution"
    exit 1
fi

echo "📦 Detected OS: $OS $VER"
echo ""

# Function to check if command exists
command_exists() {
    command -v "$1" >/dev/null 2>&1
}

# Install Node.js and npm
if ! command_exists node || ! command_exists npm; then
    echo "📥 Installing Node.js and npm..."
    
    # Check if nvm is installed
    if [ -s "$HOME/.nvm/nvm.sh" ]; then
        echo "✅ NVM found, using NVM to install Node.js..."
        source "$HOME/.nvm/nvm.sh"
        nvm install 20
        nvm use 20
        nvm alias default 20
    else
        echo "📥 Installing Node.js via NodeSource repository..."
        curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
        sudo apt-get install -y nodejs
    fi
    
    # Verify installation
    if command_exists node && command_exists npm; then
        echo "✅ Node.js $(node --version) and npm $(npm --version) installed successfully"
    else
        echo "❌ Failed to install Node.js/npm"
        exit 1
    fi
else
    echo "✅ Node.js $(node --version) and npm $(npm --version) already installed"
fi

echo ""

# Install Playwright system dependencies
echo "📥 Installing Playwright system dependencies..."
sudo apt-get update
sudo apt-get install -y \
    libnss3 \
    libnspr4 \
    libatk1.0-0 \
    libatk-bridge2.0-0 \
    libcups2 \
    libdrm2 \
    libdbus-1-3 \
    libxkbcommon0 \
    libxcomposite1 \
    libxdamage1 \
    libxfixes3 \
    libxrandr2 \
    libgbm1 \
    libasound2

echo "✅ System dependencies installed"
echo ""

# Verify installations
echo "🔍 Verifying installations..."
echo "Node.js version: $(node --version)"
echo "npm version: $(npm --version)"
echo ""

# Check system libraries
echo "📚 Checking system libraries..."
MISSING_LIBS=""
for lib in libnss3 libnspr4 libatk1.0-0 libatk-bridge2.0-0 libcups2 libdrm2 libdbus-1-3 \
           libxkbcommon0 libxcomposite1 libxdamage1 libxfixes3 libxrandr2 libgbm1 libasound2; do
    if ! dpkg -l | grep -q "^ii  $lib"; then
        MISSING_LIBS="$MISSING_LIBS $lib"
    fi
done

if [ -z "$MISSING_LIBS" ]; then
    echo "✅ All required system libraries are installed"
else
    echo "⚠️  Missing libraries: $MISSING_LIBS"
    echo "   Please install them manually"
fi

echo ""
echo "✅ Setup complete!"
echo ""
echo "📝 Next steps:"
echo "   1. Ensure Node.js and npm are in your PATH"
echo "   2. Test with: node --version && npm --version"
echo "   3. For Playwright, run: npx playwright install chromium"

