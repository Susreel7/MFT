#!/usr/bin/env python3
"""
MFT Trading System - Data Export Utility

Export market data from TimescaleDB to CSV or Parquet format for offline analysis.

Usage:
    python export_data.py --format csv --output ./exports/          # Export all to CSV
    python export_data.py --format parquet --instrument NIFTY       # Export NIFTY to Parquet
    python export_data.py --start 2024-01-01 --end 2024-12-31       # Date range
    python export_data.py --interval 1min --compress                # Compressed 1min data
"""

import os
import sys
import gzip
import shutil
import argparse
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple

sys.path.insert(0, str(Path(__file__).parent.parent))

import yaml
import psycopg2
from psycopg2.extras import RealDictCursor

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s | %(levelname)-8s | %(message)s'
)
logger = logging.getLogger('DataExport')


# =============================================================================
# Configuration
# =============================================================================

class ExportConfig:
    """Export configuration settings."""
    
    # Supported export formats
    FORMATS = ['csv', 'parquet', 'json']
    
    # OHLC intervals
    INTERVALS = ['tick', '1min', '5min', '15min', '1hour', '1day']
    
    # Chunk size for large exports
    CHUNK_SIZE = 100000
    
    # Default date range
    DEFAULT_DAYS_BACK = 30


# =============================================================================
# Database Handler
# =============================================================================

class DataExporter:
    """Export market data from TimescaleDB."""
    
    def __init__(self, config_path: str = 'config/credentials.yaml'):
        self.config = self._load_config(config_path)
        self.conn = self._connect()
        self.stats = {
            'rows_exported': 0,
            'files_created': 0,
            'total_size_bytes': 0
        }
    
    def _load_config(self, path: str) -> Dict[str, Any]:
        """Load configuration from YAML file."""
        config_path = Path(path)
        if not config_path.is_absolute():
            config_path = Path(__file__).parent.parent / path
        
        if not config_path.exists():
            raise FileNotFoundError(f"Config file not found: {config_path}")
        
        with open(config_path, 'r') as f:
            return yaml.safe_load(f)
    
    def _connect(self) -> psycopg2.extensions.connection:
        """Connect to TimescaleDB."""
        db_config = self.config['databases']['timescaledb']
        conn = psycopg2.connect(
            host=db_config.get('host', 'localhost'),
            port=db_config.get('port', 5434),
            database=db_config.get('database', 'mft_timeseries'),
            user=db_config.get('username', 'mft_admin'),
            password=db_config.get('password', ''),
            connect_timeout=10
        )
        logger.info(f"Connected to TimescaleDB")
        return conn
    
    def get_available_instruments(self) -> List[Dict[str, Any]]:
        """Get list of available instruments in database."""
        with self.conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT DISTINCT 
                    instrument_token,
                    tradingsymbol,
                    MIN(time) as first_record,
                    MAX(time) as last_record,
                    COUNT(*) as record_count
                FROM market_ticks
                GROUP BY instrument_token, tradingsymbol
                ORDER BY tradingsymbol
            """)
            return cur.fetchall()
    
    def get_date_range(self, instrument_token: Optional[int] = None) -> Tuple[datetime, datetime]:
        """Get available date range for data."""
        query = "SELECT MIN(time), MAX(time) FROM market_ticks"
        params = []
        if instrument_token:
            query += " WHERE instrument_token = %s"
            params.append(instrument_token)
        
        with self.conn.cursor() as cur:
            cur.execute(query, params)
            result = cur.fetchone()
            return result[0], result[1] if result else (None, None)
    
    def export_ticks(
        self,
        output_path: Path,
        format: str = 'csv',
        instrument_token: Optional[int] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        compress: bool = False
    ) -> str:
        """
        Export tick data to file.
        
        Args:
            output_path: Output directory or file path
            format: Export format (csv, parquet, json)
            instrument_token: Filter by specific instrument
            start_date: Start of date range
            end_date: End of date range
            compress: Whether to gzip the output
        
        Returns:
            Path to exported file
        """
        # Build query
        query = """
            SELECT 
                time,
                instrument_token,
                tradingsymbol,
                last_price,
                last_quantity,
                volume,
                buy_quantity,
                sell_quantity,
                open,
                high,
                low,
                close,
                change,
                oi
            FROM market_ticks
            WHERE 1=1
        """
        params = []
        
        if instrument_token:
            query += " AND instrument_token = %s"
            params.append(instrument_token)
        
        if start_date:
            query += " AND time >= %s"
            params.append(start_date)
        
        if end_date:
            query += " AND time <= %s"
            params.append(end_date)
        
        query += " ORDER BY time ASC"
        
        # Determine output file
        output_path = Path(output_path)
        if output_path.is_dir():
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            instrument_suffix = f"_{instrument_token}" if instrument_token else "_all"
            filename = f"ticks{instrument_suffix}_{timestamp}.{format}"
            if compress:
                filename += '.gz'
            output_file = output_path / filename
        else:
            output_file = output_path
        
        output_file.parent.mkdir(parents=True, exist_ok=True)
        
        logger.info(f"Exporting ticks to {output_file}...")
        
        # Export based on format
        if format == 'csv':
            self._export_csv(query, params, output_file, compress)
        elif format == 'parquet':
            self._export_parquet(query, params, output_file)
        elif format == 'json':
            self._export_json(query, params, output_file, compress)
        else:
            raise ValueError(f"Unsupported format: {format}")
        
        self.stats['files_created'] += 1
        if output_file.exists():
            self.stats['total_size_bytes'] += output_file.stat().st_size
        
        return str(output_file)
    
    def export_ohlc(
        self,
        output_path: Path,
        interval: str = '1min',
        format: str = 'csv',
        instrument_token: Optional[int] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        compress: bool = False
    ) -> str:
        """
        Export OHLC data to file.
        
        Args:
            output_path: Output directory or file path
            interval: OHLC interval (1min, 5min, 15min, 1hour, 1day)
            format: Export format (csv, parquet, json)
            instrument_token: Filter by specific instrument
            start_date: Start of date range
            end_date: End of date range
            compress: Whether to gzip the output
        
        Returns:
            Path to exported file
        """
        # Build query
        query = """
            SELECT 
                time,
                instrument_token,
                tradingsymbol,
                interval,
                open,
                high,
                low,
                close,
                volume,
                oi
            FROM market_ohlc
            WHERE interval = %s
        """
        params = [interval]
        
        if instrument_token:
            query += " AND instrument_token = %s"
            params.append(instrument_token)
        
        if start_date:
            query += " AND time >= %s"
            params.append(start_date)
        
        if end_date:
            query += " AND time <= %s"
            params.append(end_date)
        
        query += " ORDER BY time ASC"
        
        # Determine output file
        output_path = Path(output_path)
        if output_path.is_dir():
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            instrument_suffix = f"_{instrument_token}" if instrument_token else "_all"
            filename = f"ohlc_{interval}{instrument_suffix}_{timestamp}.{format}"
            if compress:
                filename += '.gz'
            output_file = output_path / filename
        else:
            output_file = output_path
        
        output_file.parent.mkdir(parents=True, exist_ok=True)
        
        logger.info(f"Exporting {interval} OHLC to {output_file}...")
        
        # Export based on format
        if format == 'csv':
            self._export_csv(query, params, output_file, compress)
        elif format == 'parquet':
            self._export_parquet(query, params, output_file)
        elif format == 'json':
            self._export_json(query, params, output_file, compress)
        else:
            raise ValueError(f"Unsupported format: {format}")
        
        self.stats['files_created'] += 1
        if output_file.exists():
            self.stats['total_size_bytes'] += output_file.stat().st_size
        
        return str(output_file)
    
    def _export_csv(
        self,
        query: str,
        params: List,
        output_file: Path,
        compress: bool = False
    ):
        """Export query results to CSV."""
        import csv
        
        with self.conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(query, params)
            
            # Get column names
            columns = [desc[0] for desc in cur.description]
            
            # Write to file
            temp_file = output_file.with_suffix('.csv.tmp')
            
            with open(temp_file, 'w', newline='', encoding='utf-8') as f:
                writer = csv.DictWriter(f, fieldnames=columns)
                writer.writeheader()
                
                rows_written = 0
                while True:
                    rows = cur.fetchmany(ExportConfig.CHUNK_SIZE)
                    if not rows:
                        break
                    
                    for row in rows:
                        # Convert datetime to ISO format
                        if 'time' in row and row['time']:
                            row['time'] = row['time'].isoformat()
                        writer.writerow(row)
                        rows_written += 1
                    
                    logger.debug(f"Written {rows_written} rows...")
            
            self.stats['rows_exported'] += rows_written
            
            # Compress if requested
            if compress:
                with open(temp_file, 'rb') as f_in:
                    with gzip.open(output_file, 'wb') as f_out:
                        shutil.copyfileobj(f_in, f_out)
                temp_file.unlink()
            else:
                temp_file.rename(output_file)
            
            logger.info(f"Exported {rows_written} rows to {output_file}")
    
    def _export_parquet(self, query: str, params: List, output_file: Path):
        """Export query results to Parquet format."""
        try:
            import pandas as pd
            import pyarrow as pa
            import pyarrow.parquet as pq
        except ImportError:
            logger.error("Parquet export requires: pip install pandas pyarrow")
            raise
        
        with self.conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(query, params)
            columns = [desc[0] for desc in cur.description]
            
            # Read all data
            rows = cur.fetchall()
            self.stats['rows_exported'] += len(rows)
            
            if not rows:
                logger.warning("No data to export")
                return
            
            # Convert to DataFrame
            df = pd.DataFrame(rows, columns=columns)
            
            # Convert time column
            if 'time' in df.columns:
                df['time'] = pd.to_datetime(df['time'])
            
            # Write to Parquet
            table = pa.Table.from_pandas(df)
            pq.write_table(
                table,
                output_file,
                compression='snappy',
                use_dictionary=True
            )
            
            logger.info(f"Exported {len(rows)} rows to {output_file}")
    
    def _export_json(
        self,
        query: str,
        params: List,
        output_file: Path,
        compress: bool = False
    ):
        """Export query results to JSON format."""
        import json
        
        with self.conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(query, params)
            
            # Write to file
            temp_file = output_file.with_suffix('.json.tmp')
            
            rows_written = 0
            opener = gzip.open if compress else open
            mode = 'wt' if compress else 'w'
            
            with opener(temp_file, mode, encoding='utf-8') as f:
                f.write('[\n')
                first = True
                
                while True:
                    rows = cur.fetchmany(ExportConfig.CHUNK_SIZE)
                    if not rows:
                        break
                    
                    for row in rows:
                        if not first:
                            f.write(',\n')
                        first = False
                        
                        # Convert datetime
                        if 'time' in row and row['time']:
                            row['time'] = row['time'].isoformat()
                        
                        json.dump(dict(row), f)
                        rows_written += 1
                
                f.write('\n]')
            
            self.stats['rows_exported'] += rows_written
            
            # Rename to final
            if compress and not output_file.suffix == '.gz':
                output_file = output_file.with_suffix(output_file.suffix + '.gz')
            temp_file.rename(output_file)
            
            logger.info(f"Exported {rows_written} rows to {output_file}")
    
    def export_summary(
        self,
        output_path: Path,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None
    ) -> str:
        """
        Export data summary report.
        
        Returns summary statistics about available data.
        """
        output_path = Path(output_path)
        output_path.mkdir(parents=True, exist_ok=True)
        
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        output_file = output_path / f"data_summary_{timestamp}.txt"
        
        with self.conn.cursor(cursor_factory=RealDictCursor) as cur:
            # Get tick statistics
            cur.execute("""
                SELECT 
                    instrument_token,
                    tradingsymbol,
                    MIN(time) as first_tick,
                    MAX(time) as last_tick,
                    COUNT(*) as tick_count,
                    AVG(last_price) as avg_price,
                    MIN(last_price) as min_price,
                    MAX(last_price) as max_price,
                    SUM(volume) as total_volume
                FROM market_ticks
                WHERE time >= COALESCE(%s, '1970-01-01')
                  AND time <= COALESCE(%s, NOW())
                GROUP BY instrument_token, tradingsymbol
                ORDER BY tradingsymbol
            """, (start_date, end_date))
            
            tick_stats = cur.fetchall()
            
            # Get OHLC statistics
            cur.execute("""
                SELECT 
                    interval,
                    COUNT(*) as candle_count,
                    MIN(time) as first_candle,
                    MAX(time) as last_candle
                FROM market_ohlc
                WHERE time >= COALESCE(%s, '1970-01-01')
                  AND time <= COALESCE(%s, NOW())
                GROUP BY interval
                ORDER BY interval
            """, (start_date, end_date))
            
            ohlc_stats = cur.fetchall()
        
        # Write summary
        with open(output_file, 'w') as f:
            f.write("=" * 80 + "\n")
            f.write("  MFT Trading System - Data Summary Report\n")
            f.write("=" * 80 + "\n")
            f.write(f"  Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            if start_date:
                f.write(f"  Date Range: {start_date} to {end_date or 'now'}\n")
            f.write("=" * 80 + "\n\n")
            
            f.write("TICK DATA SUMMARY\n")
            f.write("-" * 80 + "\n")
            f.write(f"{'Symbol':<20} {'First':<20} {'Last':<20} {'Count':>12}\n")
            f.write("-" * 80 + "\n")
            
            total_ticks = 0
            for row in tick_stats:
                f.write(f"{row['tradingsymbol']:<20} "
                       f"{str(row['first_tick'])[:19]:<20} "
                       f"{str(row['last_tick'])[:19]:<20} "
                       f"{row['tick_count']:>12,}\n")
                total_ticks += row['tick_count']
            
            f.write("-" * 80 + "\n")
            f.write(f"{'TOTAL':<62} {total_ticks:>12,}\n\n")
            
            f.write("OHLC DATA SUMMARY\n")
            f.write("-" * 80 + "\n")
            f.write(f"{'Interval':<15} {'First':<25} {'Last':<25} {'Count':>12}\n")
            f.write("-" * 80 + "\n")
            
            for row in ohlc_stats:
                f.write(f"{row['interval']:<15} "
                       f"{str(row['first_candle'])[:24]:<25} "
                       f"{str(row['last_candle'])[:24]:<25} "
                       f"{row['candle_count']:>12,}\n")
            
            f.write("=" * 80 + "\n")
        
        logger.info(f"Summary exported to {output_file}")
        return str(output_file)
    
    def close(self):
        """Close database connection."""
        if self.conn:
            self.conn.close()
    
    def print_stats(self):
        """Print export statistics."""
        logger.info(f"""
============================================================
  Export Summary
============================================================
  Files Created: {self.stats['files_created']}
  Rows Exported: {self.stats['rows_exported']:,}
  Total Size: {self.stats['total_size_bytes'] / 1024 / 1024:.2f} MB
============================================================
        """)


# =============================================================================
# CLI Entry Point
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description='MFT Trading System - Data Export Utility',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s --format csv --output ./exports/       # Export all ticks to CSV
  %(prog)s --format parquet --output ./exports/   # Export to Parquet
  %(prog)s --interval 1min --output ./exports/    # Export 1-minute OHLC
  %(prog)s --instrument 256265 --compress         # Export specific instrument, compressed
  %(prog)s --start 2024-01-01 --end 2024-12-31    # Date range export
  %(prog)s --summary                              # Generate data summary
        """
    )
    
    parser.add_argument(
        '--format', '-f',
        choices=ExportConfig.FORMATS,
        default='csv',
        help='Export format (default: csv)'
    )
    parser.add_argument(
        '--output', '-o',
        type=str,
        default='./exports/',
        help='Output directory or file path'
    )
    parser.add_argument(
        '--data-type', '-t',
        choices=['ticks', 'ohlc', 'both'],
        default='ticks',
        help='Type of data to export'
    )
    parser.add_argument(
        '--interval', '-i',
        choices=ExportConfig.INTERVALS,
        default='1min',
        help='OHLC interval (for OHLC exports)'
    )
    parser.add_argument(
        '--instrument',
        type=int,
        help='Instrument token to export (exports all if not specified)'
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
        '--compress', '-z',
        action='store_true',
        help='Compress output (gzip)'
    )
    parser.add_argument(
        '--summary', '-s',
        action='store_true',
        help='Generate data summary report only'
    )
    parser.add_argument(
        '--list-instruments',
        action='store_true',
        help='List available instruments and exit'
    )
    parser.add_argument(
        '--config',
        type=str,
        default='config/credentials.yaml',
        help='Path to credentials config file'
    )
    
    args = parser.parse_args()
    
    # Parse dates
    start_date = datetime.strptime(args.start, '%Y-%m-%d') if args.start else None
    end_date = datetime.strptime(args.end, '%Y-%m-%d') if args.end else None
    
    # Create exporter
    exporter = DataExporter(config_path=args.config)
    
    try:
        # List instruments mode
        if args.list_instruments:
            instruments = exporter.get_available_instruments()
            if instruments:
                print("\nAvailable Instruments:")
                print("-" * 80)
                print(f"{'Token':<12} {'Symbol':<20} {'First Record':<25} {'Count':>12}")
                print("-" * 80)
                for inst in instruments:
                    print(f"{inst['instrument_token']:<12} "
                          f"{inst['tradingsymbol']:<20} "
                          f"{str(inst['first_record'])[:24]:<25} "
                          f"{inst['record_count']:>12,}")
            else:
                print("No data found in database")
            return
        
        # Summary mode
        if args.summary:
            exporter.export_summary(
                Path(args.output),
                start_date=start_date,
                end_date=end_date
            )
            return
        
        # Export data
        output_path = Path(args.output)
        
        if args.data_type in ['ticks', 'both']:
            exporter.export_ticks(
                output_path,
                format=args.format,
                instrument_token=args.instrument,
                start_date=start_date,
                end_date=end_date,
                compress=args.compress
            )
        
        if args.data_type in ['ohlc', 'both']:
            exporter.export_ohlc(
                output_path,
                interval=args.interval,
                format=args.format,
                instrument_token=args.instrument,
                start_date=start_date,
                end_date=end_date,
                compress=args.compress
            )
        
        exporter.print_stats()
        
    finally:
        exporter.close()


if __name__ == '__main__':
    main()

