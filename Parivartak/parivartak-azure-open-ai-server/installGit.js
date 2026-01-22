const { execSync } = require('child_process');
const os = require('os');

// Function to check if Git is installed
function isGitInstalled() {
    try {
        execSync('git --version', { stdio: 'ignore' });
        return true;
    } catch (error) {
        return false;
    }
}

// Function to install Git using apt-get on Linux
function installGitOnLinux() {
    try {
        execSync('apt-get update');
        execSync('apt-get install -y git');
        console.log('Git installed successfully.');
    } catch (error) {
        console.error('Failed to install Git:', error);
        process.exit(1);
    }
}

// Function to install Git based on the operating system
function installGit() {
    if (!isGitInstalled()) {
        const platform = os.platform();
        if (platform === 'linux') {
            installGitOnLinux();
        } else {
            console.error('Unsupported operating system');
            process.exit(1);
        }
    } else {
        console.log('Git is already installed.');
    }
}

module.exports = {
    installGit
  }
