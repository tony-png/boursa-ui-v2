import sqlite3
import json
from datetime import datetime
from typing import List, Dict, Optional
from contextlib import contextmanager
import os

DB_PATH = "boursa_alerts.db"

@contextmanager
def get_db():
    """Context manager for database connections"""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()

def init_db():
    """Initialize the database with tables"""
    with get_db() as conn:
        conn.execute('''
            CREATE TABLE IF NOT EXISTS price_alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL,
                symbol TEXT NOT NULL,
                target_price REAL NOT NULL,
                condition TEXT CHECK(condition IN ('above', 'below')) NOT NULL,
                active BOOLEAN DEFAULT 1,
                triggered_at TIMESTAMP,
                trigger_count INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Create index for efficient queries
        conn.execute('''
            CREATE INDEX IF NOT EXISTS idx_active_alerts 
            ON price_alerts(username, active)
        ''')
        
        conn.commit()

def create_alert(username: str, symbol: str, target_price: float, condition: str) -> int:
    """Create a new price alert"""
    with get_db() as conn:
        cursor = conn.execute('''
            INSERT INTO price_alerts (username, symbol, target_price, condition)
            VALUES (?, ?, ?, ?)
        ''', (username, symbol.upper(), target_price, condition))
        conn.commit()
        return cursor.lastrowid

def get_user_alerts(username: str, active_only: bool = False) -> List[Dict]:
    """Get all alerts for a user"""
    with get_db() as conn:
        query = '''
            SELECT * FROM price_alerts 
            WHERE username = ?
        '''
        params = [username]
        
        if active_only:
            query += ' AND active = 1'
        
        query += ' ORDER BY created_at DESC'
        
        cursor = conn.execute(query, params)
        return [dict(row) for row in cursor.fetchall()]

def get_active_alerts_by_symbols(symbols: List[str]) -> List[Dict]:
    """Get all active alerts for given symbols"""
    if not symbols:
        return []
    
    with get_db() as conn:
        placeholders = ','.join('?' * len(symbols))
        cursor = conn.execute(f'''
            SELECT * FROM price_alerts 
            WHERE symbol IN ({placeholders}) AND active = 1
        ''', symbols)
        return [dict(row) for row in cursor.fetchall()]

def toggle_alert(alert_id: int, username: str) -> bool:
    """Toggle alert active status"""
    with get_db() as conn:
        cursor = conn.execute('''
            UPDATE price_alerts 
            SET active = NOT active, updated_at = CURRENT_TIMESTAMP
            WHERE id = ? AND username = ?
        ''', (alert_id, username))
        conn.commit()
        return cursor.rowcount > 0

def delete_alert(alert_id: int, username: str) -> bool:
    """Delete an alert"""
    with get_db() as conn:
        cursor = conn.execute('''
            DELETE FROM price_alerts 
            WHERE id = ? AND username = ?
        ''', (alert_id, username))
        conn.commit()
        return cursor.rowcount > 0

def mark_alert_triggered(alert_id: int):
    """Mark an alert as triggered"""
    with get_db() as conn:
        conn.execute('''
            UPDATE price_alerts 
            SET triggered_at = CURRENT_TIMESTAMP,
                trigger_count = trigger_count + 1,
                active = 0,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        ''', (alert_id,))
        conn.commit()

def get_all_active_alerts() -> List[Dict]:
    """Get all active alerts for monitoring"""
    with get_db() as conn:
        cursor = conn.execute('''
            SELECT * FROM price_alerts 
            WHERE active = 1
            ORDER BY symbol
        ''')
        return [dict(row) for row in cursor.fetchall()]

def reset_triggered_alert(alert_id: int, username: str) -> bool:
    """Reset a triggered alert to active"""
    with get_db() as conn:
        cursor = conn.execute('''
            UPDATE price_alerts 
            SET active = 1, 
                triggered_at = NULL,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ? AND username = ?
        ''', (alert_id, username))
        conn.commit()
        return cursor.rowcount > 0