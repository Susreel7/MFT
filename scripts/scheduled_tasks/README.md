# MFT Trading System - Scheduled Tasks

This directory contains configuration files for setting up automated data collection, validation, and export tasks.

## Overview

| Task | Schedule | Description |
|------|----------|-------------|
| Data Collection | Mon-Fri 9:00 AM | Collects live market data during trading hours |
| Data Validation | Mon-Fri 4:30 PM | Validates data quality after market close |
| Daily Summary | Mon-Fri 4:00 PM | Generates daily data summary report |
| Weekly Export | Saturday 2:00 AM | Exports week's data to Parquet format |

## Windows Setup

### Prerequisites
- Python 3.9+ installed
- MFT project configured with `config/credentials.yaml`
- Administrator access (for creating scheduled tasks)

### Installation

1. **Open PowerShell as Administrator**

2. **Run the setup script:**
   ```powershell
   cd C:\Users\susreels\Desktop\MFT
   .\scripts\scheduled_tasks\setup_windows_tasks.ps1
   ```

3. **Verify tasks were created:**
   ```powershell
   Get-ScheduledTask -TaskPath "\MFT Trading System\"
   ```

### Customization

If Python is not in PATH or project is in a different location:
```powershell
.\setup_windows_tasks.ps1 -PythonPath "C:\Python311\python.exe" -ProjectPath "D:\Trading\MFT"
```

### Removing Tasks

```powershell
.\setup_windows_tasks.ps1 -Remove
```

### Manual Task Management

Open Task Scheduler GUI:
```
taskschd.msc
```

Navigate to: `Task Scheduler Library > MFT Trading System`

## Linux/macOS Setup

### Prerequisites
- Python 3.9+ installed (preferably in a virtual environment)
- MFT project configured
- Cron daemon running

### Installation

1. **Edit the crontab example:**
   ```bash
   cp scripts/scheduled_tasks/crontab.example ~/mft_crontab
   nano ~/mft_crontab
   ```

2. **Update paths:**
   - `MFT_HOME`: Path to your MFT project
   - `PYTHON`: Path to Python (use virtualenv if applicable)
   - `LOG_DIR`: Path for log files

3. **Install the crontab:**
   ```bash
   crontab ~/mft_crontab
   ```

4. **Verify:**
   ```bash
   crontab -l
   ```

### Timezone Considerations

Indian market hours (IST = UTC+5:30):
- Pre-market: 9:00 AM IST (3:30 AM UTC)
- Market Open: 9:15 AM IST (3:45 AM UTC)
- Market Close: 3:30 PM IST (10:00 AM UTC)
- Post-market: 4:00 PM IST (10:30 AM UTC)

If your server is in UTC, adjust cron times accordingly:
```bash
# IST 9:00 AM = UTC 3:30 AM
30 3 * * 1-5 /path/to/data_collector.py --continuous
```

### Checking Logs

```bash
# View cron execution logs
grep CRON /var/log/syslog  # Ubuntu/Debian
cat /var/log/cron          # CentOS/RHEL

# View task-specific logs
tail -f $LOG_DIR/data_collection.log
```

## Task Details

### 1. Data Collection (`data_collector.py`)

Collects live market data from Zerodha Kite and stores in TimescaleDB.

**Options:**
```bash
python scripts/data_collector.py --help

# Run once (snapshot)
python scripts/data_collector.py

# Run continuously during market hours
python scripts/data_collector.py --continuous

# Run for specific duration (minutes)
python scripts/data_collector.py --continuous --duration 60

# Dry run (test without saving)
python scripts/data_collector.py --dry-run
```

### 2. Data Validation (`validate_data.py`)

Checks data quality, finds gaps, and generates reports.

**Options:**
```bash
python scripts/validate_data.py --help

# Run all validations
python scripts/validate_data.py

# Check specific issues
python scripts/validate_data.py --check gaps
python scripts/validate_data.py --check quality
python scripts/validate_data.py --check consistency

# Generate detailed report
python scripts/validate_data.py --report ./reports/

# Validate specific instrument
python scripts/validate_data.py --instrument 256265
```

### 3. Data Export (`export_data.py`)

Exports market data to various formats for offline analysis.

**Options:**
```bash
python scripts/export_data.py --help

# Export to CSV
python scripts/export_data.py --format csv --output ./exports/

# Export to Parquet (recommended for large datasets)
python scripts/export_data.py --format parquet --output ./exports/

# Export specific date range
python scripts/export_data.py --start 2024-01-01 --end 2024-12-31

# Export with compression
python scripts/export_data.py --compress

# Generate summary only
python scripts/export_data.py --summary

# List available instruments
python scripts/export_data.py --list-instruments
```

## Monitoring

### Checking Task Status (Windows)

```powershell
# List all MFT tasks
Get-ScheduledTask -TaskPath "\MFT Trading System\"

# Get task info
Get-ScheduledTaskInfo -TaskName "MFT_DataCollection" -TaskPath "\MFT Trading System\"

# View last run result
(Get-ScheduledTaskInfo -TaskName "MFT_DataCollection" -TaskPath "\MFT Trading System\").LastTaskResult
```

### Log Files

All tasks write logs to `logs/` directory:

| Log File | Description |
|----------|-------------|
| `data_collector_YYYYMMDD.log` | Data collection logs |
| `validation.log` | Validation results |
| `daily_summary.log` | Daily summaries |
| `weekly_export.log` | Export logs |

### Common Issues

1. **Task fails to start**
   - Check Python path is correct
   - Verify project path exists
   - Check credentials.yaml is configured

2. **No data collected**
   - Market may be closed
   - Check Zerodha API credentials
   - Verify network connectivity

3. **Database connection errors**
   - Ensure Docker containers are running
   - Check database credentials in credentials.yaml

4. **Permission errors (Windows)**
   - Run PowerShell as Administrator
   - Check user has write access to project directory

5. **Cron not running (Linux)**
   - Check cron service: `systemctl status cron`
   - Verify crontab syntax: `crontab -l`
   - Check cron logs for errors

## Alerts & Notifications

### Email Alerts (Linux)

Set `MAILTO` in crontab to receive error notifications:
```bash
MAILTO=your_email@example.com
```

### Telegram Alerts

The data collector can send alerts via Telegram. Configure in `config/credentials.yaml`:
```yaml
telegram:
  enabled: true
  bot_token: "your_bot_token"
  chat_ids:
    critical: "your_chat_id"
```

## Backup Recommendations

1. **Daily**: Validation reports saved automatically
2. **Weekly**: Parquet exports for offline analysis
3. **Monthly**: Archive old data to cold storage

Consider setting up additional backup tasks for:
- Database dumps
- Configuration files
- Trading logs

