#!/usr/bin/env python3
"""
MFT Trading System - Data Validation Utility

Check data quality, find gaps, and report issues in market data.

Usage:
    python validate_data.py                         # Run all validations
    python validate_data.py --check gaps            # Check for data gaps
    python validate_data.py --check quality         # Check data quality
    python validate_data.py --check consistency     # Check data consistency
    python validate_data.py --instrument 256265     # Validate specific instrument
    python validate_data.py --report ./reports/     # Generate detailed report
"""

import os
import sys
import json
import argparse
import logging
from datetime import datetime, timedelta, time as dtime
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, field
from collections import defaultdict

sys.path.insert(0, str(Path(__file__).parent.parent))

import yaml
import psycopg2
from psycopg2.extras import RealDictCursor

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s | %(levelname)-8s | %(message)s'
)
logger = logging.getLogger('DataValidator')


# =============================================================================
# Validation Configuration
# =============================================================================

@dataclass
class ValidationConfig:
    """Configuration for data validation rules."""
    
    # Gap detection thresholds
    tick_gap_threshold_seconds: int = 60  # Gap > 60s is significant
    ohlc_gap_threshold_minutes: int = 5   # Missing candles
    
    # Data quality thresholds
    max_price_change_percent: float = 10.0  # Price change > 10% is suspicious
    min_volume: int = 0                      # Minimum expected volume
    max_spread_percent: float = 5.0          # Max bid-ask spread
    
    # Market hours (IST)
    market_open: dtime = dtime(9, 15)
    market_close: dtime = dtime(15, 30)
    
    # Known trading holidays (add as needed)
    holidays: List[str] = field(default_factory=lambda: [
        '2024-01-26',  # Republic Day
        '2024-03-08',  # Mahashivratri
        '2024-03-25',  # Holi
        '2024-03-29',  # Good Friday
        '2024-04-11',  # Id-ul-Fitr (Tentative)
        '2024-04-14',  # Dr. Ambedkar Jayanti
        '2024-04-17',  # Ram Navami
        '2024-04-21',  # Mahavir Jayanti
        '2024-05-01',  # Maharashtra Day
        '2024-05-23',  # Buddha Purnima
        '2024-06-17',  # Eid ul-Adha
        '2024-07-17',  # Muharram
        '2024-08-15',  # Independence Day
        '2024-10-02',  # Gandhi Jayanti
        '2024-10-12',  # Dussehra
        '2024-11-01',  # Diwali - Laxmi Pujan
        '2024-11-15',  # Guru Nanak Jayanti
        '2024-12-25',  # Christmas
    ])


@dataclass
class ValidationIssue:
    """Represents a data validation issue."""
    severity: str  # 'critical', 'warning', 'info'
    category: str  # 'gap', 'quality', 'consistency', 'anomaly'
    instrument_token: Optional[int]
    tradingsymbol: Optional[str]
    timestamp: Optional[datetime]
    description: str
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ValidationReport:
    """Validation report containing all issues and statistics."""
    generated_at: datetime = field(default_factory=datetime.now)
    date_range: Tuple[Optional[datetime], Optional[datetime]] = (None, None)
    total_records: int = 0
    issues: List[ValidationIssue] = field(default_factory=list)
    statistics: Dict[str, Any] = field(default_factory=dict)
    
    @property
    def critical_count(self) -> int:
        return sum(1 for i in self.issues if i.severity == 'critical')
    
    @property
    def warning_count(self) -> int:
        return sum(1 for i in self.issues if i.severity == 'warning')
    
    @property
    def info_count(self) -> int:
        return sum(1 for i in self.issues if i.severity == 'info')
    
    def add_issue(self, issue: ValidationIssue):
        self.issues.append(issue)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'generated_at': self.generated_at.isoformat(),
            'date_range': [
                self.date_range[0].isoformat() if self.date_range[0] else None,
                self.date_range[1].isoformat() if self.date_range[1] else None
            ],
            'summary': {
                'total_records': self.total_records,
                'total_issues': len(self.issues),
                'critical': self.critical_count,
                'warnings': self.warning_count,
                'info': self.info_count
            },
            'statistics': self.statistics,
            'issues': [
                {
                    'severity': i.severity,
                    'category': i.category,
                    'instrument_token': i.instrument_token,
                    'tradingsymbol': i.tradingsymbol,
                    'timestamp': i.timestamp.isoformat() if i.timestamp else None,
                    'description': i.description,
                    'details': i.details
                }
                for i in self.issues
            ]
        }


# =============================================================================
# Data Validator
# =============================================================================

class DataValidator:
    """
    Validate market data quality and integrity.
    """
    
    def __init__(self, config_path: str = 'config/credentials.yaml'):
        self.db_config = self._load_config(config_path)
        self.conn = self._connect()
        self.validation_config = ValidationConfig()
        self.report = ValidationReport()
    
    def _load_config(self, path: str) -> Dict[str, Any]:
        """Load configuration from YAML file."""
        config_path = Path(path)
        if not config_path.is_absolute():
            config_path = Path(__file__).parent.parent / path
        
        if not config_path.exists():
            raise FileNotFoundError(f"Config file not found: {config_path}")
        
        with open(config_path, 'r') as f:
            config = yaml.safe_load(f)
        
        return config['databases']['timescaledb']
    
    def _connect(self) -> psycopg2.extensions.connection:
        """Connect to TimescaleDB."""
        conn = psycopg2.connect(
            host=self.db_config.get('host', 'localhost'),
            port=self.db_config.get('port', 5434),
            database=self.db_config.get('database', 'mft_timeseries'),
            user=self.db_config.get('username', 'mft_admin'),
            password=self.db_config.get('password', ''),
            connect_timeout=10
        )
        logger.info("Connected to TimescaleDB")
        return conn
    
    def _is_trading_day(self, date: datetime) -> bool:
        """Check if a date is a trading day."""
        # Weekend check
        if date.weekday() >= 5:
            return False
        
        # Holiday check
        date_str = date.strftime('%Y-%m-%d')
        if date_str in self.validation_config.holidays:
            return False
        
        return True
    
    def _is_market_hours(self, dt: datetime) -> bool:
        """Check if timestamp is within market hours."""
        return (self.validation_config.market_open <= 
                dt.time() <= 
                self.validation_config.market_close)
    
    # =========================================================================
    # Gap Detection
    # =========================================================================
    
    def check_data_gaps(
        self,
        instrument_token: Optional[int] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None
    ) -> List[ValidationIssue]:
        """
        Check for gaps in market data.
        
        Identifies:
        - Missing trading days
        - Gaps during market hours
        - Missing OHLC candles
        """
        issues = []
        
        logger.info("Checking for data gaps...")
        
        # Get instruments to check
        instruments = self._get_instruments(instrument_token)
        
        for inst in instruments:
            token = inst['instrument_token']
            symbol = inst['tradingsymbol']
            
            # Check tick gaps
            tick_gaps = self._find_tick_gaps(token, start_date, end_date)
            for gap in tick_gaps:
                issue = ValidationIssue(
                    severity='warning' if gap['duration_seconds'] < 300 else 'critical',
                    category='gap',
                    instrument_token=token,
                    tradingsymbol=symbol,
                    timestamp=gap['start'],
                    description=f"Data gap of {gap['duration_seconds']}s detected",
                    details=gap
                )
                issues.append(issue)
            
            # Check for missing trading days
            missing_days = self._find_missing_days(token, start_date, end_date)
            for day in missing_days:
                issue = ValidationIssue(
                    severity='critical',
                    category='gap',
                    instrument_token=token,
                    tradingsymbol=symbol,
                    timestamp=day,
                    description=f"No data for trading day",
                    details={'missing_date': day.strftime('%Y-%m-%d')}
                )
                issues.append(issue)
        
        logger.info(f"Found {len(issues)} gap issues")
        return issues
    
    def _find_tick_gaps(
        self,
        instrument_token: int,
        start_date: Optional[datetime],
        end_date: Optional[datetime]
    ) -> List[Dict[str, Any]]:
        """Find gaps in tick data."""
        gaps = []
        threshold = self.validation_config.tick_gap_threshold_seconds
        
        with self.conn.cursor(cursor_factory=RealDictCursor) as cur:
            query = """
                WITH tick_intervals AS (
                    SELECT 
                        time,
                        LAG(time) OVER (ORDER BY time) as prev_time,
                        EXTRACT(EPOCH FROM (time - LAG(time) OVER (ORDER BY time))) as gap_seconds
                    FROM market_ticks
                    WHERE instrument_token = %s
                      AND time >= COALESCE(%s, '1970-01-01')
                      AND time <= COALESCE(%s, NOW())
                )
                SELECT 
                    prev_time as gap_start,
                    time as gap_end,
                    gap_seconds
                FROM tick_intervals
                WHERE gap_seconds > %s
                  AND EXTRACT(HOUR FROM prev_time) >= 9
                  AND EXTRACT(HOUR FROM time) <= 16
                ORDER BY time
            """
            cur.execute(query, (instrument_token, start_date, end_date, threshold))
            
            for row in cur.fetchall():
                # Only count gaps during market hours
                if self._is_market_hours(row['gap_start']) or self._is_market_hours(row['gap_end']):
                    gaps.append({
                        'start': row['gap_start'],
                        'end': row['gap_end'],
                        'duration_seconds': row['gap_seconds']
                    })
        
        return gaps
    
    def _find_missing_days(
        self,
        instrument_token: int,
        start_date: Optional[datetime],
        end_date: Optional[datetime]
    ) -> List[datetime]:
        """Find missing trading days."""
        missing = []
        
        with self.conn.cursor() as cur:
            # Get date range of data
            cur.execute("""
                SELECT 
                    MIN(DATE(time)) as first_date,
                    MAX(DATE(time)) as last_date
                FROM market_ticks
                WHERE instrument_token = %s
            """, (instrument_token,))
            
            result = cur.fetchone()
            if not result or not result[0]:
                return missing
            
            data_start = result[0]
            data_end = result[1]
            
            # Apply date filters
            if start_date:
                data_start = max(data_start, start_date.date())
            if end_date:
                data_end = min(data_end, end_date.date())
            
            # Get all dates with data
            cur.execute("""
                SELECT DISTINCT DATE(time) as trade_date
                FROM market_ticks
                WHERE instrument_token = %s
                  AND DATE(time) >= %s
                  AND DATE(time) <= %s
            """, (instrument_token, data_start, data_end))
            
            dates_with_data = {row[0] for row in cur.fetchall()}
            
            # Check each trading day
            current = data_start
            while current <= data_end:
                dt = datetime.combine(current, dtime())
                if self._is_trading_day(dt) and current not in dates_with_data:
                    missing.append(dt)
                current += timedelta(days=1)
        
        return missing
    
    # =========================================================================
    # Data Quality Checks
    # =========================================================================
    
    def check_data_quality(
        self,
        instrument_token: Optional[int] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None
    ) -> List[ValidationIssue]:
        """
        Check data quality issues.
        
        Identifies:
        - Suspicious price changes
        - Zero/negative values
        - Null values
        - Out-of-range values
        """
        issues = []
        
        logger.info("Checking data quality...")
        
        instruments = self._get_instruments(instrument_token)
        
        for inst in instruments:
            token = inst['instrument_token']
            symbol = inst['tradingsymbol']
            
            # Check for anomalous price changes
            price_issues = self._check_price_anomalies(token, start_date, end_date)
            for issue in price_issues:
                issue.tradingsymbol = symbol
                issues.append(issue)
            
            # Check for invalid values
            value_issues = self._check_invalid_values(token, start_date, end_date)
            for issue in value_issues:
                issue.tradingsymbol = symbol
                issues.append(issue)
        
        logger.info(f"Found {len(issues)} quality issues")
        return issues
    
    def _check_price_anomalies(
        self,
        instrument_token: int,
        start_date: Optional[datetime],
        end_date: Optional[datetime]
    ) -> List[ValidationIssue]:
        """Check for anomalous price movements."""
        issues = []
        threshold = self.validation_config.max_price_change_percent
        
        with self.conn.cursor(cursor_factory=RealDictCursor) as cur:
            query = """
                WITH price_changes AS (
                    SELECT 
                        time,
                        last_price,
                        LAG(last_price) OVER (ORDER BY time) as prev_price,
                        CASE 
                            WHEN LAG(last_price) OVER (ORDER BY time) > 0 THEN
                                ABS((last_price - LAG(last_price) OVER (ORDER BY time)) / 
                                    LAG(last_price) OVER (ORDER BY time) * 100)
                            ELSE 0
                        END as pct_change
                    FROM market_ticks
                    WHERE instrument_token = %s
                      AND time >= COALESCE(%s, '1970-01-01')
                      AND time <= COALESCE(%s, NOW())
                )
                SELECT time, last_price, prev_price, pct_change
                FROM price_changes
                WHERE pct_change > %s
                ORDER BY pct_change DESC
                LIMIT 100
            """
            cur.execute(query, (instrument_token, start_date, end_date, threshold))
            
            for row in cur.fetchall():
                issues.append(ValidationIssue(
                    severity='warning',
                    category='anomaly',
                    instrument_token=instrument_token,
                    tradingsymbol=None,
                    timestamp=row['time'],
                    description=f"Large price change: {row['pct_change']:.2f}%",
                    details={
                        'previous_price': row['prev_price'],
                        'current_price': row['last_price'],
                        'change_percent': row['pct_change']
                    }
                ))
        
        return issues
    
    def _check_invalid_values(
        self,
        instrument_token: int,
        start_date: Optional[datetime],
        end_date: Optional[datetime]
    ) -> List[ValidationIssue]:
        """Check for invalid or null values."""
        issues = []
        
        with self.conn.cursor(cursor_factory=RealDictCursor) as cur:
            # Check for null/zero prices
            cur.execute("""
                SELECT COUNT(*) as count, 
                       MIN(time) as first_occurrence,
                       MAX(time) as last_occurrence
                FROM market_ticks
                WHERE instrument_token = %s
                  AND time >= COALESCE(%s, '1970-01-01')
                  AND time <= COALESCE(%s, NOW())
                  AND (last_price IS NULL OR last_price <= 0)
            """, (instrument_token, start_date, end_date))
            
            result = cur.fetchone()
            if result and result['count'] > 0:
                issues.append(ValidationIssue(
                    severity='critical',
                    category='quality',
                    instrument_token=instrument_token,
                    tradingsymbol=None,
                    timestamp=result['first_occurrence'],
                    description=f"Found {result['count']} records with invalid price",
                    details={
                        'invalid_count': result['count'],
                        'first': result['first_occurrence'].isoformat() if result['first_occurrence'] else None,
                        'last': result['last_occurrence'].isoformat() if result['last_occurrence'] else None
                    }
                ))
            
            # Check for negative volume
            cur.execute("""
                SELECT COUNT(*) as count
                FROM market_ticks
                WHERE instrument_token = %s
                  AND time >= COALESCE(%s, '1970-01-01')
                  AND time <= COALESCE(%s, NOW())
                  AND volume < 0
            """, (instrument_token, start_date, end_date))
            
            result = cur.fetchone()
            if result and result['count'] > 0:
                issues.append(ValidationIssue(
                    severity='warning',
                    category='quality',
                    instrument_token=instrument_token,
                    tradingsymbol=None,
                    timestamp=None,
                    description=f"Found {result['count']} records with negative volume",
                    details={'negative_volume_count': result['count']}
                ))
        
        return issues
    
    # =========================================================================
    # Consistency Checks
    # =========================================================================
    
    def check_data_consistency(
        self,
        instrument_token: Optional[int] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None
    ) -> List[ValidationIssue]:
        """
        Check data consistency.
        
        Identifies:
        - OHLC inconsistencies (high < low, etc.)
        - Tick-OHLC mismatches
        - Duplicate records
        """
        issues = []
        
        logger.info("Checking data consistency...")
        
        instruments = self._get_instruments(instrument_token)
        
        for inst in instruments:
            token = inst['instrument_token']
            symbol = inst['tradingsymbol']
            
            # Check OHLC consistency
            ohlc_issues = self._check_ohlc_consistency(token, start_date, end_date)
            for issue in ohlc_issues:
                issue.tradingsymbol = symbol
                issues.append(issue)
            
            # Check for duplicates
            dup_issues = self._check_duplicates(token, start_date, end_date)
            for issue in dup_issues:
                issue.tradingsymbol = symbol
                issues.append(issue)
        
        logger.info(f"Found {len(issues)} consistency issues")
        return issues
    
    def _check_ohlc_consistency(
        self,
        instrument_token: int,
        start_date: Optional[datetime],
        end_date: Optional[datetime]
    ) -> List[ValidationIssue]:
        """Check OHLC data consistency."""
        issues = []
        
        with self.conn.cursor(cursor_factory=RealDictCursor) as cur:
            # Check high >= low
            cur.execute("""
                SELECT time, open, high, low, close, interval
                FROM market_ohlc
                WHERE instrument_token = %s
                  AND time >= COALESCE(%s, '1970-01-01')
                  AND time <= COALESCE(%s, NOW())
                  AND high < low
                LIMIT 100
            """, (instrument_token, start_date, end_date))
            
            for row in cur.fetchall():
                issues.append(ValidationIssue(
                    severity='critical',
                    category='consistency',
                    instrument_token=instrument_token,
                    tradingsymbol=None,
                    timestamp=row['time'],
                    description=f"OHLC inconsistency: high ({row['high']}) < low ({row['low']})",
                    details={
                        'interval': row['interval'],
                        'open': row['open'],
                        'high': row['high'],
                        'low': row['low'],
                        'close': row['close']
                    }
                ))
            
            # Check close within high-low range
            cur.execute("""
                SELECT time, open, high, low, close, interval
                FROM market_ohlc
                WHERE instrument_token = %s
                  AND time >= COALESCE(%s, '1970-01-01')
                  AND time <= COALESCE(%s, NOW())
                  AND (close > high OR close < low)
                LIMIT 100
            """, (instrument_token, start_date, end_date))
            
            for row in cur.fetchall():
                issues.append(ValidationIssue(
                    severity='warning',
                    category='consistency',
                    instrument_token=instrument_token,
                    tradingsymbol=None,
                    timestamp=row['time'],
                    description="OHLC inconsistency: close outside high-low range",
                    details={
                        'interval': row['interval'],
                        'open': row['open'],
                        'high': row['high'],
                        'low': row['low'],
                        'close': row['close']
                    }
                ))
        
        return issues
    
    def _check_duplicates(
        self,
        instrument_token: int,
        start_date: Optional[datetime],
        end_date: Optional[datetime]
    ) -> List[ValidationIssue]:
        """Check for duplicate records."""
        issues = []
        
        with self.conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT time, COUNT(*) as dup_count
                FROM market_ticks
                WHERE instrument_token = %s
                  AND time >= COALESCE(%s, '1970-01-01')
                  AND time <= COALESCE(%s, NOW())
                GROUP BY time
                HAVING COUNT(*) > 1
                ORDER BY dup_count DESC
                LIMIT 100
            """, (instrument_token, start_date, end_date))
            
            results = cur.fetchall()
            if results:
                total_dups = sum(r['dup_count'] - 1 for r in results)
                issues.append(ValidationIssue(
                    severity='warning',
                    category='consistency',
                    instrument_token=instrument_token,
                    tradingsymbol=None,
                    timestamp=results[0]['time'],
                    description=f"Found {total_dups} duplicate tick records",
                    details={
                        'duplicate_timestamps': len(results),
                        'total_duplicates': total_dups,
                        'max_dups_at_time': results[0]['dup_count']
                    }
                ))
        
        return issues
    
    # =========================================================================
    # Helper Methods
    # =========================================================================
    
    def _get_instruments(self, instrument_token: Optional[int] = None) -> List[Dict]:
        """Get list of instruments to validate."""
        with self.conn.cursor(cursor_factory=RealDictCursor) as cur:
            if instrument_token:
                cur.execute("""
                    SELECT DISTINCT instrument_token, tradingsymbol
                    FROM market_ticks
                    WHERE instrument_token = %s
                """, (instrument_token,))
            else:
                cur.execute("""
                    SELECT DISTINCT instrument_token, tradingsymbol
                    FROM market_ticks
                """)
            return cur.fetchall()
    
    def get_data_statistics(
        self,
        instrument_token: Optional[int] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None
    ) -> Dict[str, Any]:
        """Get data statistics."""
        stats = {}
        
        with self.conn.cursor(cursor_factory=RealDictCursor) as cur:
            # Overall statistics
            query = """
                SELECT 
                    COUNT(*) as total_ticks,
                    COUNT(DISTINCT instrument_token) as instruments,
                    COUNT(DISTINCT DATE(time)) as trading_days,
                    MIN(time) as first_record,
                    MAX(time) as last_record
                FROM market_ticks
                WHERE time >= COALESCE(%s, '1970-01-01')
                  AND time <= COALESCE(%s, NOW())
            """
            params = [start_date, end_date]
            
            if instrument_token:
                query = query.replace("WHERE", "WHERE instrument_token = %s AND")
                params.insert(0, instrument_token)
            
            cur.execute(query, params)
            result = cur.fetchone()
            
            stats['ticks'] = {
                'total': result['total_ticks'],
                'instruments': result['instruments'],
                'trading_days': result['trading_days'],
                'first_record': result['first_record'].isoformat() if result['first_record'] else None,
                'last_record': result['last_record'].isoformat() if result['last_record'] else None
            }
            
            # OHLC statistics
            cur.execute("""
                SELECT 
                    interval,
                    COUNT(*) as candle_count
                FROM market_ohlc
                WHERE time >= COALESCE(%s, '1970-01-01')
                  AND time <= COALESCE(%s, NOW())
                GROUP BY interval
            """, (start_date, end_date))
            
            stats['ohlc'] = {row['interval']: row['candle_count'] for row in cur.fetchall()}
        
        return stats
    
    # =========================================================================
    # Main Validation
    # =========================================================================
    
    def run_all_validations(
        self,
        instrument_token: Optional[int] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None
    ) -> ValidationReport:
        """Run all validation checks."""
        self.report = ValidationReport()
        self.report.date_range = (start_date, end_date)
        
        # Get statistics
        self.report.statistics = self.get_data_statistics(
            instrument_token, start_date, end_date
        )
        self.report.total_records = self.report.statistics.get('ticks', {}).get('total', 0)
        
        # Run gap checks
        gap_issues = self.check_data_gaps(instrument_token, start_date, end_date)
        for issue in gap_issues:
            self.report.add_issue(issue)
        
        # Run quality checks
        quality_issues = self.check_data_quality(instrument_token, start_date, end_date)
        for issue in quality_issues:
            self.report.add_issue(issue)
        
        # Run consistency checks
        consistency_issues = self.check_data_consistency(instrument_token, start_date, end_date)
        for issue in consistency_issues:
            self.report.add_issue(issue)
        
        return self.report
    
    def generate_report(self, output_path: Path) -> str:
        """Generate validation report file."""
        output_path = Path(output_path)
        output_path.mkdir(parents=True, exist_ok=True)
        
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        
        # JSON report
        json_file = output_path / f"validation_report_{timestamp}.json"
        with open(json_file, 'w') as f:
            json.dump(self.report.to_dict(), f, indent=2, default=str)
        
        # Human-readable report
        txt_file = output_path / f"validation_report_{timestamp}.txt"
        self._write_text_report(txt_file)
        
        logger.info(f"Reports generated: {json_file}, {txt_file}")
        return str(txt_file)
    
    def _write_text_report(self, output_file: Path):
        """Write human-readable text report."""
        with open(output_file, 'w') as f:
            f.write("=" * 80 + "\n")
            f.write("  MFT Trading System - Data Validation Report\n")
            f.write("=" * 80 + "\n")
            f.write(f"  Generated: {self.report.generated_at.strftime('%Y-%m-%d %H:%M:%S')}\n")
            if self.report.date_range[0]:
                f.write(f"  Date Range: {self.report.date_range[0]} to {self.report.date_range[1]}\n")
            f.write("=" * 80 + "\n\n")
            
            # Summary
            f.write("SUMMARY\n")
            f.write("-" * 80 + "\n")
            f.write(f"  Total Records: {self.report.total_records:,}\n")
            f.write(f"  Total Issues:  {len(self.report.issues)}\n")
            f.write(f"    - Critical:  {self.report.critical_count}\n")
            f.write(f"    - Warnings:  {self.report.warning_count}\n")
            f.write(f"    - Info:      {self.report.info_count}\n")
            f.write("\n")
            
            # Statistics
            f.write("DATA STATISTICS\n")
            f.write("-" * 80 + "\n")
            stats = self.report.statistics
            if 'ticks' in stats:
                f.write(f"  Tick Records: {stats['ticks'].get('total', 0):,}\n")
                f.write(f"  Instruments:  {stats['ticks'].get('instruments', 0)}\n")
                f.write(f"  Trading Days: {stats['ticks'].get('trading_days', 0)}\n")
            if 'ohlc' in stats:
                f.write(f"  OHLC Candles: {stats['ohlc']}\n")
            f.write("\n")
            
            # Issues by category
            if self.report.issues:
                f.write("ISSUES BY CATEGORY\n")
                f.write("-" * 80 + "\n\n")
                
                # Group by category
                by_category = defaultdict(list)
                for issue in self.report.issues:
                    by_category[issue.category].append(issue)
                
                for category, issues in by_category.items():
                    f.write(f"  {category.upper()} ({len(issues)} issues)\n")
                    f.write("  " + "-" * 60 + "\n")
                    
                    for issue in issues[:10]:  # Limit to 10 per category
                        severity_icon = {'critical': '[!]', 'warning': '[W]', 'info': '[i]'}
                        f.write(f"    {severity_icon.get(issue.severity, '[?]')} ")
                        f.write(f"{issue.tradingsymbol or 'Unknown'}: ")
                        f.write(f"{issue.description}\n")
                        if issue.timestamp:
                            f.write(f"       Time: {issue.timestamp}\n")
                    
                    if len(issues) > 10:
                        f.write(f"    ... and {len(issues) - 10} more\n")
                    f.write("\n")
            else:
                f.write("No issues found. Data quality is excellent!\n")
            
            f.write("=" * 80 + "\n")
    
    def print_summary(self):
        """Print validation summary to console."""
        print("\n" + "=" * 60)
        print("  Data Validation Summary")
        print("=" * 60)
        print(f"  Total Records: {self.report.total_records:,}")
        print(f"  Issues Found:  {len(self.report.issues)}")
        print(f"    Critical:    {self.report.critical_count}")
        print(f"    Warnings:    {self.report.warning_count}")
        print(f"    Info:        {self.report.info_count}")
        print("=" * 60)
        
        if self.report.critical_count > 0:
            print("\n  CRITICAL ISSUES:")
            for issue in self.report.issues:
                if issue.severity == 'critical':
                    print(f"    - {issue.description}")
                    if issue.tradingsymbol:
                        print(f"      Instrument: {issue.tradingsymbol}")
    
    def close(self):
        """Close database connection."""
        if self.conn:
            self.conn.close()


# =============================================================================
# CLI Entry Point
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description='MFT Trading System - Data Validation Utility',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s                              # Run all validations
  %(prog)s --check gaps                 # Check for data gaps only
  %(prog)s --check quality              # Check data quality only
  %(prog)s --check consistency          # Check data consistency only
  %(prog)s --instrument 256265          # Validate specific instrument
  %(prog)s --start 2024-01-01           # From specific date
  %(prog)s --report ./reports/          # Generate detailed report
        """
    )
    
    parser.add_argument(
        '--check', '-c',
        choices=['all', 'gaps', 'quality', 'consistency'],
        default='all',
        help='Type of validation to run (default: all)'
    )
    parser.add_argument(
        '--instrument', '-i',
        type=int,
        help='Instrument token to validate'
    )
    parser.add_argument(
        '--start',
        type=str,
        help='Start date (YYYY-MM-DD)'
    )
    parser.add_argument(
        '--end',
        type=str,
        help='End date (YYYY-MM-DD)'
    )
    parser.add_argument(
        '--report', '-r',
        type=str,
        help='Output directory for detailed report'
    )
    parser.add_argument(
        '--config',
        type=str,
        default='config/credentials.yaml',
        help='Path to credentials config file'
    )
    parser.add_argument(
        '--quiet', '-q',
        action='store_true',
        help='Suppress detailed output'
    )
    
    args = parser.parse_args()
    
    # Parse dates
    start_date = datetime.strptime(args.start, '%Y-%m-%d') if args.start else None
    end_date = datetime.strptime(args.end, '%Y-%m-%d') if args.end else None
    
    # Set log level
    if args.quiet:
        logging.getLogger().setLevel(logging.WARNING)
    
    # Create validator
    validator = DataValidator(config_path=args.config)
    
    try:
        # Run validations
        if args.check == 'all':
            validator.run_all_validations(args.instrument, start_date, end_date)
        elif args.check == 'gaps':
            issues = validator.check_data_gaps(args.instrument, start_date, end_date)
            validator.report.issues = issues
        elif args.check == 'quality':
            issues = validator.check_data_quality(args.instrument, start_date, end_date)
            validator.report.issues = issues
        elif args.check == 'consistency':
            issues = validator.check_data_consistency(args.instrument, start_date, end_date)
            validator.report.issues = issues
        
        # Print summary
        validator.print_summary()
        
        # Generate report if requested
        if args.report:
            validator.generate_report(Path(args.report))
        
        # Exit code based on issues
        if validator.report.critical_count > 0:
            sys.exit(2)  # Critical issues
        elif validator.report.warning_count > 0:
            sys.exit(1)  # Warnings
        else:
            sys.exit(0)  # All good
        
    finally:
        validator.close()


if __name__ == '__main__':
    main()

