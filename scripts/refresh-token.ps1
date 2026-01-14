#!/usr/bin/env pwsh
<#
.SYNOPSIS
    Refresh Kite Access Token for WebSocket
.DESCRIPTION
    Generates a new access token that works for both REST API and WebSocket
#>

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

Write-Host ""
Write-Host "=" * 60 -ForegroundColor Cyan
Write-Host "  KITE ACCESS TOKEN REFRESH" -ForegroundColor Cyan
Write-Host "=" * 60 -ForegroundColor Cyan
Write-Host ""

# Read current credentials
$credFile = "config\credentials.yaml"
$content = Get-Content $credFile -Raw
$apiKey = if ($content -match 'api_key:\s*"([^"]+)"') { $matches[1] } else { "" }
$apiSecret = if ($content -match 'api_secret:\s*"([^"]+)"') { $matches[1] } else { "" }

Write-Host "API Key: $apiKey" -ForegroundColor Gray
Write-Host ""

# Check if request_token provided as argument
if ($args[0]) {
    $requestToken = $args[0]
    Write-Host "Using provided request_token: $($requestToken.Substring(0, 10))..." -ForegroundColor Yellow
} else {
    # Open login URL
    $loginUrl = "https://kite.zerodha.com/connect/login?api_key=$apiKey&v=3"
    Write-Host "Opening login URL in browser..." -ForegroundColor Yellow
    Write-Host ""
    Write-Host "LOGIN URL:" -ForegroundColor Cyan
    Write-Host $loginUrl -ForegroundColor Green
    Write-Host ""
    
    Start-Process $loginUrl
    
    Write-Host "After login, copy the 'request_token' from the redirect URL" -ForegroundColor Yellow
    Write-Host "(URL looks like: http://127.0.0.1/?request_token=XXXXX&action=login)" -ForegroundColor Gray
    Write-Host ""
    $requestToken = Read-Host "Paste request_token here"
}

if (-not $requestToken) {
    Write-Host "[ERROR] No request_token provided!" -ForegroundColor Red
    exit 1
}

Write-Host ""
Write-Host "Generating access token..." -ForegroundColor Yellow

# Generate checksum (SHA256 of api_key + request_token + api_secret)
$checksumInput = "$apiKey$requestToken$apiSecret"
$sha256 = [System.Security.Cryptography.SHA256]::Create()
$bytes = [System.Text.Encoding]::UTF8.GetBytes($checksumInput)
$hash = $sha256.ComputeHash($bytes)
$checksum = [BitConverter]::ToString($hash).Replace("-", "").ToLower()

# Exchange request_token for access_token
$body = @{
    api_key = $apiKey
    request_token = $requestToken
    checksum = $checksum
}

try {
    $response = Invoke-RestMethod -Uri "https://api.kite.trade/session/token" -Method POST -Body $body
    $accessToken = $response.data.access_token
    $userId = $response.data.user_id
    
    Write-Host ""
    Write-Host "[SUCCESS] Access token generated!" -ForegroundColor Green
    Write-Host ""
    Write-Host "User ID: $userId" -ForegroundColor Cyan
    Write-Host "Access Token: $accessToken" -ForegroundColor Cyan
    Write-Host ""
    
    # Update credentials.yaml
    Write-Host "Updating credentials.yaml..." -ForegroundColor Yellow
    $newContent = $content -replace 'access_token:\s*"[^"]*"', "access_token: `"$accessToken`""
    $newContent = $newContent -replace 'user_id:\s*"[^"]*"', "user_id: `"$userId`""
    Set-Content -Path $credFile -Value $newContent
    
    Write-Host "[OK] credentials.yaml updated!" -ForegroundColor Green
    Write-Host ""
    
    # Test WebSocket
    Write-Host "Testing WebSocket connection..." -ForegroundColor Yellow
    
    # Restart gateway
    Write-Host "Restarting gateway with new token..." -ForegroundColor Yellow
    docker-compose -f docker-compose.yml -f docker-compose.services.yml up -d market-data-gateway --force-recreate 2>&1 | Out-Null
    
    Start-Sleep -Seconds 10
    
    # Check logs
    Write-Host ""
    Write-Host "Gateway status:" -ForegroundColor Cyan
    docker logs mft-market-data-gateway --tail 10 2>&1
    
} catch {
    Write-Host ""
    Write-Host "[ERROR] Failed to generate token!" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    
    if ($_.Exception.Response) {
        $reader = New-Object System.IO.StreamReader($_.Exception.Response.GetResponseStream())
        $errorBody = $reader.ReadToEnd()
        Write-Host "Response: $errorBody" -ForegroundColor Red
    }
}

