# AWS EC2 Deployment Guide for AssureAlpha

## Overview

This guide covers the automated deployment of AssureAlpha to AWS EC2 using Bitbucket Pipelines.

## Architecture

- **EC2 Instance**: Ubuntu-based server
- **Backend**: FastAPI (Python 3.10) on port 9000
- **Frontend**: React (Vite) on port 3000
- **Parivartak Client**: React on port 3005
- **Parivartak Server**: Node.js on port 5005
- **Reverse Proxy**: Nginx on port 80

## Prerequisites

### EC2 Instance Requirements

| Requirement | Value |
|-------------|-------|
| AMI | Ubuntu 22.04/24.04 LTS |
| Instance Type | t3.medium or larger |
| Storage | 30GB+ |
| SSH User | ubuntu |

### Security Group Rules

| Port | Protocol | Source | Purpose |
|------|----------|--------|---------|
| 22 | TCP | Your IP / Bitbucket IPs | SSH |
| 80 | TCP | 0.0.0.0/0 | HTTP (Nginx) |
| 443 | TCP | 0.0.0.0/0 | HTTPS |
| 3000 | TCP | 0.0.0.0/0 | React Frontend |
| 3005 | TCP | 0.0.0.0/0 | Parivartak Client |
| 5005 | TCP | 0.0.0.0/0 | Parivartak Server |
| 9000 | TCP | 0.0.0.0/0 | FastAPI Backend |

### Current Production EC2

| Property | Value |
|----------|-------|
| Public IPv4 | 43.205.118.130 |
| Public DNS | ec2-43-205-118-130.ap-south-1.compute.amazonaws.com |
| Region | ap-south-1 (Mumbai) |
| SSH User | ubuntu |
| App Directory | /home/ubuntu/AssureAlpha-Agentic |

## Bitbucket Repository Variables

### Required Variables

| Variable Name | Description | Required |
|---------------|-------------|----------|
| `AWS_EC2_SSH_KEY` | Base64 encoded PEM private key | Yes |
| `AWS_EC2_HOST` | EC2 public IP (default: 43.205.118.130) | No |
| `AWS_EC2_USER` | SSH username (default: ubuntu) | No |
| `AWS_EC2_APP_DIR` | App directory (default: /home/ubuntu/AssureAlpha-Agentic) | No |

## How to Encode SSH Key (PEM) for Bitbucket

Bitbucket strips newlines from multi-line variables, so the PEM key must be base64 encoded.

### Using Git Bash (Windows)

```bash
base64 -w 0 "/c/Users/your-username/path/to/your-key.pem"
```

Or:

```bash
cat "/c/Users/your-username/path/to/your-key.pem" | base64 -w 0
```

### Adding to Bitbucket

1. Go to **Bitbucket > Repository Settings > Repository Variables**
2. Click **Add variable**
3. Set:
   - **Name**: `AWS_EC2_SSH_KEY`
   - **Value**: Paste the base64 encoded string (single long line)
   - **Secured**: Checked (important!)
4. Click **Add**

## Pipeline Configuration

### Automatic Deployment

| Branch | Deployment Target |
|--------|-------------------|
| `main` | AWS EC2 |

### Deployment Flow

```
Push to main
    │
    ├── Build Step
    │   ├── Install Node.js 20
    │   ├── Build React Frontend
    │   ├── Setup Python Backend
    │   └── Create deploy.zip
    │
    └── Deploy to AWS EC2
        ├── Configure SSH key
        ├── Test SSH connection
        ├── Sync files via rsync
        ├── Run deploy_aws_ec2.sh
        └── Verify services
```

## Deployment Script (deploy_aws_ec2.sh)

The deployment script performs:

1. **Cleanup** - Stop services, remove old files
2. **System Dependencies** - Install Python 3.10, Node.js 20, Nginx
3. **Python Virtual Environment** - Create venv, install requirements
4. **Playwright** - Install for browser automation
5. **AWS Config** - Copy aws_app.setting.json
6. **React Frontend** - Build with Vite
7. **Parivartak Services** - Install dependencies
8. **Nginx Configuration** - Setup reverse proxy
9. **Systemd Services** - Create and enable services
10. **Start Services** - Start all components
11. **Verification** - Check service status

## Systemd Services

| Service | Description | Port |
|---------|-------------|------|
| assurealpha-backend | FastAPI Backend | 9000 |
| assurealpha-frontend | React Frontend (dev mode) | 3000 |
| parivartak-server | Parivartak API Server | 5005 |
| parivartak-client | Parivartak React Client | 3005 |

### Useful Commands

```bash
# View logs
sudo journalctl -u assurealpha-backend -f
sudo journalctl -u assurealpha-frontend -f
sudo journalctl -u parivartak-server -f
sudo journalctl -u parivartak-client -f

# Restart services
sudo systemctl restart assurealpha-backend
sudo systemctl restart assurealpha-frontend
sudo systemctl restart parivartak-server
sudo systemctl restart parivartak-client

# Check status
sudo systemctl status assurealpha-backend
sudo systemctl status assurealpha-frontend
sudo systemctl status parivartak-server
sudo systemctl status parivartak-client

# Check ports
sudo ss -tlpn | grep -E '(3000|3005|5005|9000|80)'
```

## Access URLs

| Service | URL |
|---------|-----|
| Main App (via Nginx) | http://43.205.118.130 |
| Backend API | http://43.205.118.130:9000/api |
| API Documentation | http://43.205.118.130:9000/docs |
| Frontend Direct | http://43.205.118.130:3000 |
| Parivartak Client | http://43.205.118.130:3005 |

## Troubleshooting

### SSH Connection Failed

**Error**: `Load key "ec2_key.pem": error in libcrypto`

**Cause**: PEM key not properly base64 encoded

**Solution**:
1. Re-encode the key using commands above
2. Ensure output is a single line with no spaces
3. Update Bitbucket variable

### Permission Denied (publickey)

**Cause**: Wrong key or key not authorized on EC2

**Solution**:
1. Verify the PEM key is correct for this EC2 instance
2. Check EC2 instance has the correct key pair assigned
3. Verify security group allows SSH from Bitbucket IPs

### Service Not Starting

**Check logs**:
```bash
sudo journalctl -u <service-name> -n 50 --no-pager
```

**Common fixes**:
- Check port conflicts: `sudo ss -tlpn`
- Kill stray processes: `sudo kill $(sudo lsof -t -i:<port>)`
- Reinstall dependencies

### Deployment Timeout

**Cause**: Large file sync or slow network

**Solution**:
- Check EC2 instance network
- Verify disk space: `df -h`
- Reduce deployment package size

## Security Notes

1. **SSH Keys**: Always use secured variables in Bitbucket
2. **Security Groups**: Restrict SSH access to known IPs
3. **Credentials**: Never commit PEM files to repository
4. **Environment Variables**: Use Bitbucket variables for secrets

## Related Files

| File | Purpose |
|------|---------|
| `bitbucket-pipelines.yml` | CI/CD pipeline configuration |
| `deploy_aws_ec2.sh` | EC2 deployment script |
| `config/aws_app.setting.json` | AWS-specific app configuration |

## Version History

| Date | Change |
|------|--------|
| 2026-01-28 | Initial AWS EC2 deployment setup |
| 2026-01-28 | Added base64 SSH key encoding |
