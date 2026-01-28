# Azure Deployment Guide

## Overview

This guide covers the end-to-end deployment process for AssureAlpha to Azure App Services using Bitbucket Pipelines.

---

## Prerequisites

1. Azure subscription with an App Service created
2. Bitbucket repository with Pipelines enabled
3. Access to Azure Portal and Bitbucket repository settings

---

## Step 1: Download Azure Publish Profile

1. Go to [Azure Portal](https://portal.azure.com)
2. Navigate to **App Services**
3. Select your app service
4. Click **Download publish profile** from the top menu
5. Save the `.PublishSettings` file

The downloaded file contains XML with deployment credentials:

```xml
<publishData>
  <publishProfile 
    profileName="your-app - Web Deploy"
    publishMethod="MSDeploy"
    publishUrl="your-app.scm.azurewebsites.net:443"
    msdeploySite="your-app"
    userName="$your-app"
    userPWD="your-password-here"
    ...
  />
</publishData>
```

---

## Step 2: Configure Bitbucket Repository Variables

### Navigate to Repository Variables

1. Go to your Bitbucket repository
2. Click **Repository settings** (gear icon in left sidebar)
3. Under **Pipelines**, click **Repository variables**

### Add Deployment Credentials

| Field | Value |
|-------|-------|
| Name | `AZURE_PUBLISH_PROFILE` |
| Value | Paste the entire XML content from the `.PublishSettings` file |
| Secured | Yes (checked) |

Click **Add**

### Verify Variables

After adding, you should see:

| Name | Value | Secured |
|------|-------|---------|
| AZURE_PUBLISH_PROFILE | *** | Yes |

---

## Step 3: Configure Azure App Service Startup Command

Configure the startup command in Azure (one-time setup):

1. Go to [Azure Portal](https://portal.azure.com)
2. Navigate to **App Services** > Select your app
3. Go to **Configuration** > **General settings**
4. Find the **Startup Command** field
5. Enter: `react_startup.sh`
6. Click **Save**
7. Click **Restart** to apply changes

---

## Step 4: Deploy Code

### Push to Main Branch

1. Make changes and commit
   ```bash
   git add .
   git commit -m "your commit message"
   ```

2. Push to trigger deployment
   ```bash
   git push origin main
   ```

3. Pipeline automatically builds and deploys to Azure

---

## Step 5: Monitor Deployment

### In Bitbucket

1. Go to **Pipelines** in your repository
2. Click on the running/completed pipeline
3. View build and deploy step logs

### In Azure Portal

1. Go to **App Services** > Select your app
2. Navigate to **Deployment Center**
3. View deployment history and logs

---

## Pipeline Steps

The deployment pipeline performs the following:

1. **Build Frontend**: Installs dependencies and builds React application
2. **Build Backend**: Sets up Python environment and installs requirements
3. **Package**: Creates deployment package with frontend and backend
4. **Deploy**: Uploads package to Azure App Service

---

## Troubleshooting

### Common Errors

| Error | Cause | Solution |
|-------|-------|----------|
| HTTP 401 | Invalid credentials | Re-download publish profile and update variable |
| HTTP 409 | Deployment in progress | Wait 2-3 minutes and retry |
| HTTP 504 | Gateway timeout | Retry the pipeline |
| Credentials extraction failed | Malformed publish profile | Ensure full XML is pasted without modifications |

### Verify Credentials

1. In Bitbucket, go to **Repository settings** > **Repository variables**
2. Delete and re-add the variable if needed
3. Ensure the XML starts with `<publishData>` and ends with `</publishData>`

### Check App Service Logs

1. Azure Portal > App Services > Your App
2. Go to **Log stream** for real-time logs
3. Go to **Diagnose and solve problems** for detailed diagnostics

### Startup Issues

If the app deploys but doesn't start:

1. Verify startup command is set to `react_startup.sh`
2. View **Log stream** in Azure Portal for errors
3. Restart the App Service

---

## Update Credentials

If deployment fails due to expired credentials:

1. Download a new publish profile from Azure Portal
2. Go to Bitbucket **Repository settings** > **Repository variables**
3. Delete the existing `AZURE_PUBLISH_PROFILE` variable
4. Add new variable with the fresh publish profile content
5. Retry the deployment

---

## Security Best Practices

1. Always mark credential variables as **Secured** in Bitbucket
2. Never commit publish profiles to the repository
3. Rotate credentials periodically by downloading new publish profiles
4. Restrict repository access to authorized team members only
