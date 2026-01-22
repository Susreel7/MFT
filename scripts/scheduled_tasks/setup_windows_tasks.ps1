# =============================================================================
# MFT Trading System - Windows Task Scheduler Setup
# =============================================================================
#
# This script creates scheduled tasks for:
# 1. Live market data collection during trading hours
# 2. Daily data validation
# 3. Weekly data export
#
# Run as Administrator:
#   .\setup_windows_tasks.ps1
#
# To remove tasks:
#   .\setup_windows_tasks.ps1 -Remove
#
# =============================================================================

param(
    [switch]$Remove,
    [string]$PythonPath = "python",
    [string]$ProjectPath = (Split-Path -Parent (Split-Path -Parent $PSScriptRoot))
)

$ErrorActionPreference = "Stop"

# Task configurations
$TaskPrefix = "MFT_"
$TaskFolder = "\MFT Trading System\"

# Ensure task folder exists
function Ensure-TaskFolder {
    try {
        $scheduler = New-Object -ComObject Schedule.Service
        $scheduler.Connect()
        $rootFolder = $scheduler.GetFolder("\")
        
        try {
            $rootFolder.GetFolder("MFT Trading System")
        }
        catch {
            $rootFolder.CreateFolder("MFT Trading System")
            Write-Host "[OK] Created task folder: $TaskFolder" -ForegroundColor Green
        }
    }
    catch {
        Write-Warning "Could not create task folder. Tasks will be created in root."
        $script:TaskFolder = "\"
    }
}

# =============================================================================
# Task 1: Market Data Collection
# =============================================================================
# Runs during market hours (9:00 AM - 4:00 PM IST, Mon-Fri)

function Create-DataCollectionTask {
    $taskName = "${TaskPrefix}DataCollection"
    $taskPath = $TaskFolder
    
    Write-Host "`n[*] Creating Market Data Collection task..." -ForegroundColor Cyan
    
    # Remove existing task
    Unregister-ScheduledTask -TaskName $taskName -TaskPath $taskPath -Confirm:$false -ErrorAction SilentlyContinue
    
    # Task action
    $action = New-ScheduledTaskAction `
        -Execute $PythonPath `
        -Argument "scripts/data_collector.py --continuous --duration 390" `
        -WorkingDirectory $ProjectPath
    
    # Trigger: Every weekday at 9:00 AM
    $trigger = New-ScheduledTaskTrigger `
        -Weekly `
        -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday `
        -At "09:00"
    
    # Settings
    $settings = New-ScheduledTaskSettingsSet `
        -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries `
        -StartWhenAvailable `
        -RunOnlyIfNetworkAvailable `
        -ExecutionTimeLimit (New-TimeSpan -Hours 8) `
        -RestartCount 3 `
        -RestartInterval (New-TimeSpan -Minutes 5)
    
    # Principal (run with highest privileges)
    $principal = New-ScheduledTaskPrincipal `
        -UserId "$env:USERDOMAIN\$env:USERNAME" `
        -LogonType Interactive `
        -RunLevel Limited
    
    # Register task
    $task = Register-ScheduledTask `
        -TaskName $taskName `
        -TaskPath $taskPath `
        -Action $action `
        -Trigger $trigger `
        -Settings $settings `
        -Principal $principal `
        -Description "Collects live market data during trading hours (9 AM - 3:30 PM IST)"
    
    Write-Host "[OK] Created: $taskName" -ForegroundColor Green
    Write-Host "    Schedule: Mon-Fri at 9:00 AM" -ForegroundColor Gray
    Write-Host "    Duration: ~6.5 hours (until market close)" -ForegroundColor Gray
}

# =============================================================================
# Task 2: Data Validation
# =============================================================================
# Runs daily after market close

function Create-DataValidationTask {
    $taskName = "${TaskPrefix}DataValidation"
    $taskPath = $TaskFolder
    
    Write-Host "`n[*] Creating Data Validation task..." -ForegroundColor Cyan
    
    # Remove existing task
    Unregister-ScheduledTask -TaskName $taskName -TaskPath $taskPath -Confirm:$false -ErrorAction SilentlyContinue
    
    # Task action
    $action = New-ScheduledTaskAction `
        -Execute $PythonPath `
        -Argument "scripts/validate_data.py --report ./reports/validation/" `
        -WorkingDirectory $ProjectPath
    
    # Trigger: Every weekday at 4:30 PM (after market close)
    $trigger = New-ScheduledTaskTrigger `
        -Weekly `
        -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday `
        -At "16:30"
    
    # Settings
    $settings = New-ScheduledTaskSettingsSet `
        -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries `
        -StartWhenAvailable `
        -RunOnlyIfNetworkAvailable `
        -ExecutionTimeLimit (New-TimeSpan -Hours 1)
    
    # Principal
    $principal = New-ScheduledTaskPrincipal `
        -UserId "$env:USERDOMAIN\$env:USERNAME" `
        -LogonType Interactive `
        -RunLevel Limited
    
    # Register task
    $task = Register-ScheduledTask `
        -TaskName $taskName `
        -TaskPath $taskPath `
        -Action $action `
        -Trigger $trigger `
        -Settings $settings `
        -Principal $principal `
        -Description "Validates market data quality after trading hours"
    
    Write-Host "[OK] Created: $taskName" -ForegroundColor Green
    Write-Host "    Schedule: Mon-Fri at 4:30 PM" -ForegroundColor Gray
}

# =============================================================================
# Task 3: Weekly Data Export
# =============================================================================
# Exports data to Parquet format weekly

function Create-WeeklyExportTask {
    $taskName = "${TaskPrefix}WeeklyExport"
    $taskPath = $TaskFolder
    
    Write-Host "`n[*] Creating Weekly Export task..." -ForegroundColor Cyan
    
    # Remove existing task
    Unregister-ScheduledTask -TaskName $taskName -TaskPath $taskPath -Confirm:$false -ErrorAction SilentlyContinue
    
    # Task action - export last 7 days to Parquet
    $action = New-ScheduledTaskAction `
        -Execute $PythonPath `
        -Argument "scripts/export_data.py --format parquet --output ./exports/weekly/ --data-type both --compress" `
        -WorkingDirectory $ProjectPath
    
    # Trigger: Every Saturday at 2:00 AM
    $trigger = New-ScheduledTaskTrigger `
        -Weekly `
        -DaysOfWeek Saturday `
        -At "02:00"
    
    # Settings
    $settings = New-ScheduledTaskSettingsSet `
        -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries `
        -StartWhenAvailable `
        -ExecutionTimeLimit (New-TimeSpan -Hours 2)
    
    # Principal
    $principal = New-ScheduledTaskPrincipal `
        -UserId "$env:USERDOMAIN\$env:USERNAME" `
        -LogonType Interactive `
        -RunLevel Limited
    
    # Register task
    $task = Register-ScheduledTask `
        -TaskName $taskName `
        -TaskPath $taskPath `
        -Action $action `
        -Trigger $trigger `
        -Settings $settings `
        -Principal $principal `
        -Description "Weekly export of market data to Parquet format"
    
    Write-Host "[OK] Created: $taskName" -ForegroundColor Green
    Write-Host "    Schedule: Saturday at 2:00 AM" -ForegroundColor Gray
}

# =============================================================================
# Task 4: Daily Summary Report
# =============================================================================
# Generates daily trading summary

function Create-DailySummaryTask {
    $taskName = "${TaskPrefix}DailySummary"
    $taskPath = $TaskFolder
    
    Write-Host "`n[*] Creating Daily Summary task..." -ForegroundColor Cyan
    
    # Remove existing task
    Unregister-ScheduledTask -TaskName $taskName -TaskPath $taskPath -Confirm:$false -ErrorAction SilentlyContinue
    
    # Task action
    $action = New-ScheduledTaskAction `
        -Execute $PythonPath `
        -Argument "scripts/export_data.py --summary --output ./reports/daily/" `
        -WorkingDirectory $ProjectPath
    
    # Trigger: Every weekday at 4:00 PM
    $trigger = New-ScheduledTaskTrigger `
        -Weekly `
        -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday `
        -At "16:00"
    
    # Settings
    $settings = New-ScheduledTaskSettingsSet `
        -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries `
        -StartWhenAvailable `
        -ExecutionTimeLimit (New-TimeSpan -Minutes 30)
    
    # Principal
    $principal = New-ScheduledTaskPrincipal `
        -UserId "$env:USERDOMAIN\$env:USERNAME" `
        -LogonType Interactive `
        -RunLevel Limited
    
    # Register task
    $task = Register-ScheduledTask `
        -TaskName $taskName `
        -TaskPath $taskPath `
        -Action $action `
        -Trigger $trigger `
        -Settings $settings `
        -Principal $principal `
        -Description "Generates daily data summary report"
    
    Write-Host "[OK] Created: $taskName" -ForegroundColor Green
    Write-Host "    Schedule: Mon-Fri at 4:00 PM" -ForegroundColor Gray
}

# =============================================================================
# Remove all tasks
# =============================================================================

function Remove-AllTasks {
    Write-Host "`n[*] Removing all MFT scheduled tasks..." -ForegroundColor Yellow
    
    $tasks = @(
        "${TaskPrefix}DataCollection",
        "${TaskPrefix}DataValidation",
        "${TaskPrefix}WeeklyExport",
        "${TaskPrefix}DailySummary"
    )
    
    foreach ($taskName in $tasks) {
        try {
            Unregister-ScheduledTask -TaskName $taskName -TaskPath $TaskFolder -Confirm:$false -ErrorAction SilentlyContinue
            Write-Host "[OK] Removed: $taskName" -ForegroundColor Green
        }
        catch {
            Write-Host "[--] Task not found: $taskName" -ForegroundColor Gray
        }
    }
    
    # Try to remove the folder
    try {
        $scheduler = New-Object -ComObject Schedule.Service
        $scheduler.Connect()
        $rootFolder = $scheduler.GetFolder("\")
        $rootFolder.DeleteFolder("MFT Trading System", 0)
        Write-Host "[OK] Removed task folder" -ForegroundColor Green
    }
    catch {
        # Folder may not be empty or may not exist
    }
}

# =============================================================================
# List all tasks
# =============================================================================

function List-Tasks {
    Write-Host "`n[*] MFT Trading System Scheduled Tasks:" -ForegroundColor Cyan
    Write-Host "=" * 60
    
    $tasks = Get-ScheduledTask -TaskPath $TaskFolder -ErrorAction SilentlyContinue
    
    if ($tasks) {
        foreach ($task in $tasks) {
            $info = Get-ScheduledTaskInfo -TaskName $task.TaskName -TaskPath $task.TaskPath
            Write-Host "`n  Task: $($task.TaskName)" -ForegroundColor White
            Write-Host "    State: $($task.State)"
            Write-Host "    Last Run: $($info.LastRunTime)"
            Write-Host "    Next Run: $($info.NextRunTime)"
            Write-Host "    Last Result: $($info.LastTaskResult)"
        }
    }
    else {
        Write-Host "  No tasks found." -ForegroundColor Gray
    }
    
    Write-Host "`n" + "=" * 60
}

# =============================================================================
# Main
# =============================================================================

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  MFT Trading System - Windows Task Scheduler Setup" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  Project Path: $ProjectPath"
Write-Host "  Python: $PythonPath"
Write-Host "============================================================`n" -ForegroundColor Cyan

if ($Remove) {
    Remove-AllTasks
    Write-Host "`n[DONE] All tasks removed." -ForegroundColor Green
}
else {
    # Verify Python is available
    try {
        $pythonVersion = & $PythonPath --version 2>&1
        Write-Host "[OK] Python: $pythonVersion" -ForegroundColor Green
    }
    catch {
        Write-Host "[ERROR] Python not found at: $PythonPath" -ForegroundColor Red
        Write-Host "        Use -PythonPath to specify Python location" -ForegroundColor Yellow
        exit 1
    }
    
    # Verify project path
    if (-not (Test-Path "$ProjectPath\scripts\data_collector.py")) {
        Write-Host "[ERROR] Scripts not found at: $ProjectPath" -ForegroundColor Red
        Write-Host "        Use -ProjectPath to specify project location" -ForegroundColor Yellow
        exit 1
    }
    
    # Create task folder
    Ensure-TaskFolder
    
    # Create all tasks
    Create-DataCollectionTask
    Create-DataValidationTask
    Create-WeeklyExportTask
    Create-DailySummaryTask
    
    Write-Host "`n" + "=" * 60 -ForegroundColor Green
    Write-Host "  All tasks created successfully!" -ForegroundColor Green
    Write-Host "=" * 60 -ForegroundColor Green
    
    # List created tasks
    List-Tasks
}

Write-Host "`n[TIP] Use Task Scheduler GUI (taskschd.msc) to view/modify tasks" -ForegroundColor Cyan
Write-Host "[TIP] Check logs at: $ProjectPath\logs\" -ForegroundColor Cyan

