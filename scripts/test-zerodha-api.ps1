# =============================================================================
# Zerodha Kite Connect API Test Script
# MFT Trading System
# =============================================================================
# 
# Usage:
#   .\scripts\test-zerodha-api.ps1                    # Uses config/credentials.yaml
#   .\scripts\test-zerodha-api.ps1 -RequestToken "xxx"  # Generate access token
#
# Credentials are loaded from: config/credentials.yaml
# =============================================================================

param(
    [string]$ApiKey = "",        # Auto-loaded from credentials.yaml
    [string]$ApiSecret = "",     # Auto-loaded from credentials.yaml
    [string]$AccessToken = "",   # Generated access token (after login)
    [string]$RequestToken = "",  # From login redirect (temporary)
    [string]$CredentialsFile = "config/credentials.yaml"
)

# Load credentials from YAML file if not provided
function Load-Credentials {
    param([string]$FilePath)
    
    if (-not (Test-Path $FilePath)) {
        return $null
    }
    
    $content = Get-Content $FilePath -Raw
    $creds = @{}
    
    # Simple YAML parsing for our format
    if ($content -match 'api_key:\s*"([^"]+)"') {
        $creds.ApiKey = $Matches[1]
    }
    if ($content -match 'api_secret:\s*"([^"]+)"') {
        $creds.ApiSecret = $Matches[1]
    }
    if ($content -match 'access_token:\s*"([^"]*)"') {
        $creds.AccessToken = $Matches[1]
    }
    if ($content -match 'user_id:\s*"([^"]*)"') {
        $creds.UserId = $Matches[1]
    }
    
    return $creds
}

# Try to load from credentials file
$loadedCreds = Load-Credentials -FilePath $CredentialsFile
if ($loadedCreds) {
    if ([string]::IsNullOrEmpty($ApiKey) -and $loadedCreds.ApiKey) {
        $ApiKey = $loadedCreds.ApiKey
    }
    if ([string]::IsNullOrEmpty($ApiSecret) -and $loadedCreds.ApiSecret) {
        $ApiSecret = $loadedCreds.ApiSecret
    }
    if ([string]::IsNullOrEmpty($AccessToken) -and $loadedCreds.AccessToken) {
        $AccessToken = $loadedCreds.AccessToken
    }
}

# Colors
function Write-Info { param($msg) Write-Host "[INFO] $msg" -ForegroundColor Cyan }
function Write-Success { param($msg) Write-Host "[SUCCESS] $msg" -ForegroundColor Green }
function Write-Warning { param($msg) Write-Host "[WARNING] $msg" -ForegroundColor Yellow }
function Write-Error { param($msg) Write-Host "[ERROR] $msg" -ForegroundColor Red }

$BASE_URL = "https://api.kite.trade"
$KITE_VERSION = "3"

Write-Host ""
Write-Host "=============================================="
Write-Host "   Zerodha Kite Connect API Tester"
Write-Host "   MFT Trading System"
Write-Host "=============================================="
Write-Host ""

# Check if credentials are provided
if ([string]::IsNullOrEmpty($ApiKey)) {
    Write-Error "API Key is required!"
    Write-Host ""
    Write-Host "Usage:"
    Write-Host "  .\test-zerodha-api.ps1 -ApiKey 'your_key' -AccessToken 'your_token'"
    Write-Host ""
    Write-Host "To get started:"
    Write-Host "  1. Visit: https://developers.kite.trade/"
    Write-Host "  2. Create an app to get API Key and API Secret"
    Write-Host "  3. Login via: https://kite.zerodha.com/connect/login?api_key=YOUR_API_KEY&v=3"
    Write-Host "  4. Use the request_token from redirect to generate access_token"
    Write-Host ""
    exit 1
}

# Common headers for authenticated requests
function Get-AuthHeaders {
    return @{
        "X-Kite-Version" = $KITE_VERSION
        "Authorization" = "token $ApiKey`:$AccessToken"
    }
}

# =============================================================================
# STEP 1: Generate Access Token (if request_token is provided)
# =============================================================================
if (-not [string]::IsNullOrEmpty($RequestToken) -and -not [string]::IsNullOrEmpty($ApiSecret)) {
    Write-Info "Step 1: Generating Access Token from Request Token..."
    
    # Generate checksum: SHA256(api_key + request_token + api_secret)
    $checksumString = "$ApiKey$RequestToken$ApiSecret"
    $sha256 = [System.Security.Cryptography.SHA256]::Create()
    $bytes = [System.Text.Encoding]::UTF8.GetBytes($checksumString)
    $hash = $sha256.ComputeHash($bytes)
    $checksum = [BitConverter]::ToString($hash).Replace("-", "").ToLower()
    
    try {
        $body = @{
            api_key = $ApiKey
            request_token = $RequestToken
            checksum = $checksum
        }
        
        $response = Invoke-RestMethod -Uri "$BASE_URL/session/token" `
            -Method POST `
            -Headers @{ "X-Kite-Version" = $KITE_VERSION } `
            -Body $body
        
        Write-Success "Access Token generated successfully!"
        Write-Host "  User ID: $($response.data.user_id)"
        Write-Host "  Access Token: $($response.data.access_token)"
        Write-Host ""
        Write-Host "Save this access token and use it for subsequent API calls."
        Write-Host ""
        
        $AccessToken = $response.data.access_token
    }
    catch {
        Write-Error "Failed to generate access token: $($_.Exception.Message)"
        if ($_.ErrorDetails.Message) {
            Write-Host "  API Response: $($_.ErrorDetails.Message)"
        }
        exit 1
    }
}

# Check if we have access token for subsequent tests
if ([string]::IsNullOrEmpty($AccessToken)) {
    Write-Warning "No access token provided. Only showing login URL."
    Write-Host ""
    Write-Host "Login URL (open in browser):"
    Write-Host "  https://kite.zerodha.com/connect/login?api_key=$ApiKey&v=3"
    Write-Host ""
    Write-Host "After login, you'll be redirected with a request_token."
    Write-Host "Run this script again with:"
    Write-Host "  .\test-zerodha-api.ps1 -ApiKey '$ApiKey' -ApiSecret 'YOUR_SECRET' -RequestToken 'TOKEN_FROM_REDIRECT'"
    Write-Host ""
    exit 0
}

$headers = Get-AuthHeaders

# =============================================================================
# TEST 1: Get User Profile
# =============================================================================
Write-Info "Test 1: Getting User Profile..."
try {
    $response = Invoke-RestMethod -Uri "$BASE_URL/user/profile" `
        -Method GET `
        -Headers $headers
    
    Write-Success "User Profile retrieved!"
    Write-Host "  User ID: $($response.data.user_id)"
    Write-Host "  User Name: $($response.data.user_name)"
    Write-Host "  Email: $($response.data.email)"
    Write-Host "  Broker: $($response.data.broker)"
    Write-Host "  Exchanges: $($response.data.exchanges -join ', ')"
    Write-Host "  Products: $($response.data.products -join ', ')"
}
catch {
    Write-Error "Failed to get profile: $($_.Exception.Message)"
}
Write-Host ""

# =============================================================================
# TEST 2: Get User Margins
# =============================================================================
Write-Info "Test 2: Getting User Margins..."
try {
    $response = Invoke-RestMethod -Uri "$BASE_URL/user/margins" `
        -Method GET `
        -Headers $headers
    
    Write-Success "Margins retrieved!"
    
    if ($response.data.equity) {
        Write-Host "  [EQUITY]"
        Write-Host "    Available: Rs. $($response.data.equity.available.live_balance)"
        Write-Host "    Used: Rs. $($response.data.equity.utilised.debits)"
        Write-Host "    Net: Rs. $($response.data.equity.net)"
    }
    
    if ($response.data.commodity) {
        Write-Host "  [COMMODITY]"
        Write-Host "    Available: Rs. $($response.data.commodity.available.live_balance)"
        Write-Host "    Net: Rs. $($response.data.commodity.net)"
    }
}
catch {
    Write-Error "Failed to get margins: $($_.Exception.Message)"
}
Write-Host ""

# =============================================================================
# TEST 3: Get Open Orders
# =============================================================================
Write-Info "Test 3: Getting Open Orders..."
try {
    $response = Invoke-RestMethod -Uri "$BASE_URL/orders" `
        -Method GET `
        -Headers $headers
    
    Write-Success "Orders retrieved!"
    $orderCount = if ($response.data) { $response.data.Count } else { 0 }
    Write-Host "  Total orders today: $orderCount"
    
    if ($orderCount -gt 0) {
        Write-Host ""
        Write-Host "  Recent Orders:"
        $response.data | Select-Object -First 5 | ForEach-Object {
            Write-Host "    [$($_.status)] $($_.tradingsymbol) - $($_.transaction_type) $($_.quantity) @ $($_.price)"
        }
    }
}
catch {
    Write-Error "Failed to get orders: $($_.Exception.Message)"
}
Write-Host ""

# =============================================================================
# TEST 4: Get Positions
# =============================================================================
Write-Info "Test 4: Getting Positions..."
try {
    $response = Invoke-RestMethod -Uri "$BASE_URL/portfolio/positions" `
        -Method GET `
        -Headers $headers
    
    Write-Success "Positions retrieved!"
    
    $dayPositions = if ($response.data.day) { $response.data.day.Count } else { 0 }
    $netPositions = if ($response.data.net) { $response.data.net.Count } else { 0 }
    
    Write-Host "  Day positions: $dayPositions"
    Write-Host "  Net positions: $netPositions"
    
    if ($netPositions -gt 0) {
        Write-Host ""
        Write-Host "  Open Positions:"
        $response.data.net | Where-Object { $_.quantity -ne 0 } | ForEach-Object {
            $pnl = $_.pnl
            $pnlColor = if ($pnl -ge 0) { "Green" } else { "Red" }
            Write-Host "    $($_.tradingsymbol): $($_.quantity) qty, P&L: " -NoNewline
            Write-Host "Rs. $pnl" -ForegroundColor $pnlColor
        }
    }
}
catch {
    Write-Error "Failed to get positions: $($_.Exception.Message)"
}
Write-Host ""

# =============================================================================
# TEST 5: Get Holdings
# =============================================================================
Write-Info "Test 5: Getting Holdings..."
try {
    $response = Invoke-RestMethod -Uri "$BASE_URL/portfolio/holdings" `
        -Method GET `
        -Headers $headers
    
    Write-Success "Holdings retrieved!"
    $holdingCount = if ($response.data) { $response.data.Count } else { 0 }
    Write-Host "  Total holdings: $holdingCount"
    
    if ($holdingCount -gt 0) {
        Write-Host ""
        Write-Host "  Holdings:"
        $response.data | Select-Object -First 10 | ForEach-Object {
            $pnl = $_.pnl
            $pnlColor = if ($pnl -ge 0) { "Green" } else { "Red" }
            Write-Host "    $($_.tradingsymbol): $($_.quantity) qty @ Rs. $($_.average_price), P&L: " -NoNewline
            Write-Host "Rs. $pnl" -ForegroundColor $pnlColor
        }
    }
}
catch {
    Write-Error "Failed to get holdings: $($_.Exception.Message)"
}
Write-Host ""

# =============================================================================
# TEST 6: Get Market Quote (NIFTY 50)
# =============================================================================
Write-Info "Test 6: Getting Market Quote (NIFTY 50)..."
try {
    # NIFTY 50 Index instrument token
    $instruments = "NSE:NIFTY 50"
    $response = Invoke-RestMethod -Uri "$BASE_URL/quote?i=$instruments" `
        -Method GET `
        -Headers $headers
    
    Write-Success "Quote retrieved!"
    $nifty = $response.data."NSE:NIFTY 50"
    if ($nifty) {
        Write-Host "  Symbol: NIFTY 50"
        Write-Host "  Last Price: Rs. $($nifty.last_price)"
        Write-Host "  Change: $($nifty.net_change) ($($nifty.ohlc.open) open)"
        Write-Host "  Day Range: Rs. $($nifty.ohlc.low) - Rs. $($nifty.ohlc.high)"
        Write-Host "  Volume: $($nifty.volume)"
    }
}
catch {
    Write-Error "Failed to get quote: $($_.Exception.Message)"
}
Write-Host ""

# =============================================================================
# TEST 7: Get OHLC Data
# =============================================================================
Write-Info "Test 7: Getting OHLC Data (NIFTY, BANKNIFTY)..."
try {
    $instruments = "NSE:NIFTY 50,NSE:NIFTY BANK"
    $response = Invoke-RestMethod -Uri "$BASE_URL/quote/ohlc?i=$instruments" `
        -Method GET `
        -Headers $headers
    
    Write-Success "OHLC data retrieved!"
    
    foreach ($key in $response.data.PSObject.Properties.Name) {
        $ohlc = $response.data.$key
        Write-Host "  $key"
        Write-Host "    Open: Rs. $($ohlc.ohlc.open)"
        Write-Host "    High: Rs. $($ohlc.ohlc.high)"
        Write-Host "    Low: Rs. $($ohlc.ohlc.low)"
        Write-Host "    Close: Rs. $($ohlc.ohlc.close)"
        Write-Host "    Last: Rs. $($ohlc.last_price)"
        Write-Host ""
    }
}
catch {
    Write-Error "Failed to get OHLC: $($_.Exception.Message)"
}

# =============================================================================
# TEST 8: Get LTP (Last Traded Price)
# =============================================================================
Write-Info "Test 8: Getting LTP for multiple instruments..."
try {
    $instruments = "NSE:NIFTY 50,NSE:NIFTY BANK,NSE:INFY,NSE:TCS"
    $response = Invoke-RestMethod -Uri "$BASE_URL/quote/ltp?i=$instruments" `
        -Method GET `
        -Headers $headers
    
    Write-Success "LTP data retrieved!"
    
    foreach ($key in $response.data.PSObject.Properties.Name) {
        $ltp = $response.data.$key.last_price
        Write-Host "  $key`: Rs. $ltp"
    }
}
catch {
    Write-Error "Failed to get LTP: $($_.Exception.Message)"
}
Write-Host ""

# =============================================================================
# SUMMARY
# =============================================================================
Write-Host "=============================================="
Write-Host "   API Test Summary"
Write-Host "=============================================="
Write-Host ""
Write-Host "API Base URL: $BASE_URL"
Write-Host "API Version: $KITE_VERSION"
Write-Host ""
Write-Host "Available endpoints tested:"
Write-Host "  - GET /user/profile"
Write-Host "  - GET /user/margins"
Write-Host "  - GET /orders"
Write-Host "  - GET /portfolio/positions"
Write-Host "  - GET /portfolio/holdings"
Write-Host "  - GET /quote"
Write-Host "  - GET /quote/ohlc"
Write-Host "  - GET /quote/ltp"
Write-Host ""
Write-Host "For placing orders (paper trading first!):"
Write-Host "  POST /orders/regular"
Write-Host ""
Write-Host "For WebSocket market data:"
Write-Host "  wss://ws.kite.trade"
Write-Host ""


