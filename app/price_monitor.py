import asyncio
import httpx
import logging
from datetime import datetime
from typing import List, Dict
from app.database import get_all_active_alerts, mark_alert_triggered

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

STOCK_API_BASE = "http://localhost:8000"

async def get_current_prices(symbols: List[str]) -> Dict[str, float]:
    """Fetch current prices for given symbols"""
    if not symbols:
        return {}
    
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            symbols_param = ",".join(symbols)
            response = await client.get(f"{STOCK_API_BASE}/stocks?symbols={symbols_param}")
            
            if response.status_code == 200:
                response_data = response.json()
                prices = {}
                
                # Handle the API response structure
                if isinstance(response_data, dict) and "data" in response_data:
                    stocks_data = response_data.get("data", {})
                    
                    for symbol, stock_wrapper in stocks_data.items():
                        if isinstance(stock_wrapper, dict) and "data" in stock_wrapper:
                            stock_info = stock_wrapper["data"]
                            if isinstance(stock_info, dict):
                                price = stock_info.get("last_price", 0.0)
                                if price > 0:
                                    prices[symbol] = float(price)
                
                return prices
            else:
                logger.warning(f"Stock API returned status {response.status_code}")
                return {}
    
    except Exception as e:
        logger.error(f"Error fetching prices: {str(e)}")
        return {}

def check_alert_condition(current_price: float, target_price: float, condition: str) -> bool:
    """Check if alert condition is met"""
    if condition == "above":
        return current_price >= target_price
    elif condition == "below":
        return current_price <= target_price
    return False

async def monitor_prices():
    """Main price monitoring function"""
    logger.info("Price monitoring started")
    
    while True:
        try:
            # Get all active alerts
            active_alerts = get_all_active_alerts()
            
            if not active_alerts:
                logger.debug("No active alerts to monitor")
                await asyncio.sleep(30)
                continue
            
            # Get unique symbols from alerts
            symbols = list(set(alert['symbol'] for alert in active_alerts))
            logger.info(f"Monitoring {len(symbols)} symbols for {len(active_alerts)} alerts")
            
            # Fetch current prices
            current_prices = await get_current_prices(symbols)
            
            if not current_prices:
                logger.warning("No prices received from API")
                await asyncio.sleep(30)
                continue
            
            # Check each alert
            triggered_count = 0
            for alert in active_alerts:
                symbol = alert['symbol']
                target_price = alert['target_price']
                condition = alert['condition']
                alert_id = alert['id']
                
                if symbol in current_prices:
                    current_price = current_prices[symbol]
                    
                    if check_alert_condition(current_price, target_price, condition):
                        logger.info(f"Alert triggered! {symbol}: ${current_price:.2f} {condition} ${target_price:.2f}")
                        
                        # Mark alert as triggered
                        mark_alert_triggered(alert_id)
                        triggered_count += 1
                        
                        # Here's where you would add notification logic later
                        # For now, just log the triggered alert
                        logger.info(f"Alert {alert_id} marked as triggered")
                else:
                    logger.warning(f"No price data available for {symbol}")
            
            if triggered_count > 0:
                logger.info(f"Triggered {triggered_count} alerts this cycle")
            
        except Exception as e:
            logger.error(f"Error in price monitoring cycle: {str(e)}")
        
        # Wait 30 seconds before next check
        await asyncio.sleep(30)

# Global variable to hold the monitoring task
_monitoring_task = None

def start_price_monitoring():
    """Start the price monitoring background task"""
    global _monitoring_task
    if _monitoring_task is None or _monitoring_task.done():
        _monitoring_task = asyncio.create_task(monitor_prices())
        logger.info("Price monitoring task started")
    else:
        logger.info("Price monitoring task already running")

def stop_price_monitoring():
    """Stop the price monitoring background task"""
    global _monitoring_task
    if _monitoring_task and not _monitoring_task.done():
        _monitoring_task.cancel()
        logger.info("Price monitoring task stopped")
    _monitoring_task = None