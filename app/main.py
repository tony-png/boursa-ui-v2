from fastapi import FastAPI, Request, Depends, HTTPException, status, Form
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from starlette.middleware.sessions import SessionMiddleware
import httpx
import os
from typing import List, Optional
from contextlib import asynccontextmanager
from app.database import init_db, create_alert, get_user_alerts, toggle_alert, delete_alert, reset_triggered_alert
from app.price_monitor import start_price_monitoring, stop_price_monitoring

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    init_db()
    start_price_monitoring()
    yield
    # Shutdown
    stop_price_monitoring()

app = FastAPI(title="Boursa Trading UI", lifespan=lifespan)

# Add session middleware for authentication
app.add_middleware(SessionMiddleware, secret_key="your-secret-key-change-in-production")

# Mount static files and templates
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")

# External API configuration
EXTERNAL_API_BASE = "http://localhost:8001"
STOCK_API_BASE = "http://localhost:8000"

# Helper functions for stock data
async def get_stock_data(symbols: List[str]) -> List[dict]:
    """Fetch stock data from external API"""
    if not symbols:
        return []
    
    try:
        async with httpx.AsyncClient() as client:
            # Use the multiple stocks endpoint
            symbols_param = ",".join(symbols)
            response = await client.get(f"{STOCK_API_BASE}/stocks?symbols={symbols_param}")
            
            if response.status_code == 200:
                response_data = response.json()
                
                # Handle the new API structure: {"success": true, "data": {"AAPL": {"data": {...}}, ...}}
                if isinstance(response_data, dict) and "data" in response_data:
                    stock_list = []
                    stocks_data = response_data.get("data", {})
                    
                    for symbol, stock_wrapper in stocks_data.items():
                        if isinstance(stock_wrapper, dict) and "data" in stock_wrapper:
                            stock_info = stock_wrapper["data"]
                            if isinstance(stock_info, dict):
                                # Map the API fields to our expected format
                                mapped_stock = {
                                    "symbol": stock_info.get("symbol", symbol),
                                    "price": stock_info.get("market_price", stock_info.get("last_price", 0.0)),  # Use mid price (market_price)
                                    "bid": stock_info.get("bid", 0.0),
                                    "ask": stock_info.get("ask", 0.0)
                                }
                                stock_list.append(mapped_stock)
                    
                    return validate_stock_data(stock_list)
                
                # Fallback: Handle legacy response formats for backward compatibility
                elif isinstance(response_data, list):
                    # Expected format: [{"symbol": "AAPL", "price": 175.43, ...}, ...]
                    return validate_stock_data(response_data)
                elif isinstance(response_data, dict) and "data" not in response_data:
                    # Handle dict format: {"AAPL": {"price": 175.43, ...}, ...}
                    stock_list = []
                    for symbol, stock_info in response_data.items():
                        if isinstance(stock_info, dict):
                            stock_info["symbol"] = symbol
                            stock_list.append(stock_info)
                    return validate_stock_data(stock_list)
                else:
                    # Unexpected format
                    return []
            else:
                # API error - return mock data for testing
                return get_mock_stock_data(symbols)
    except Exception as e:
        # Network error or other exception - return mock data for testing
        return get_mock_stock_data(symbols)

def get_mock_stock_data(symbols: List[str]) -> List[dict]:
    """Return mock stock data for testing when external API is not available"""
    if not symbols:
        return []
    
    mock_data = []
    base_prices = {"AAPL": 226.95, "MSFT": 501.10, "GOOGL": 2750.80, "TSLA": 890.45, "AMZN": 3350.22}
    
    for symbol in symbols:
        base_price = base_prices.get(symbol, 100.00)
        bid = base_price - 0.02
        ask = base_price + 0.02
        mock_data.append({
            "symbol": symbol,
            "price": base_price,
            "bid": bid,
            "ask": ask
        })
    
    return mock_data

def validate_stock_data(stock_list: List[dict]) -> List[dict]:
    """Validate and clean stock data to ensure required fields exist"""
    validated_stocks = []
    
    for stock in stock_list:
        if isinstance(stock, dict) and "symbol" in stock:
            # Ensure all required fields exist with defaults
            validated_stock = {
                "symbol": stock.get("symbol", "UNKNOWN"),
                "price": float(stock.get("price", 0.0)),
                "bid": float(stock.get("bid", 0.0)),
                "ask": float(stock.get("ask", 0.0))
            }
            validated_stocks.append(validated_stock)
    
    return validated_stocks

# Simple auth dependency
def get_current_user(request: Request):
    if not request.session.get("authenticated"):
        raise HTTPException(status_code=401, detail="Not authenticated")
    return request.session.get("username")

@app.get("/", response_class=HTMLResponse)
async def root(request: Request):
    if request.session.get("authenticated"):
        return RedirectResponse(url="/dashboard", status_code=302)
    return templates.TemplateResponse("login.html", {"request": request})

@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse("login.html", {"request": request})

@app.post("/login")
async def login(request: Request):
    form = await request.form()
    username = form.get("username")
    password = form.get("password")
    
    # Simple hardcoded authentication
    if username == "test" and password == "test":
        request.session["authenticated"] = True
        request.session["username"] = username
        return RedirectResponse(url="/dashboard", status_code=302)
    else:
        return templates.TemplateResponse("login.html", {
            "request": request, 
            "error": "Invalid credentials"
        })

@app.get("/logout")
async def logout(request: Request):
    request.session.clear()
    return RedirectResponse(url="/", status_code=302)

@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard(request: Request, current_user: str = Depends(get_current_user)):
    # Initialize default symbols if not in session
    if "symbols" not in request.session:
        request.session["symbols"] = ["AAPL", "MSFT", "GOOGL"]
    
    symbols = request.session.get("symbols", [])
    
    try:
        # Fetch account data from external API
        async with httpx.AsyncClient() as client:
            response = await client.get(f"{EXTERNAL_API_BASE}/api/v1/account")
            if response.status_code == 200:
                account_data = response.json()
                # Extract account value from the response
                account_values = account_data.get("account_values", {})
                
                # Get the specific values from the account data
                net_liquidation = account_values.get("NetLiquidation", {}).get("value", "N/A")
                total_cash = account_values.get("TotalCashValue", {}).get("value", "N/A")
                buying_power = account_values.get("BuyingPower", {}).get("value", 
                              account_values.get("AvailableFunds", {}).get("value", "N/A"))
                
                # Fetch stock data for tracked symbols
                stock_data = await get_stock_data(symbols)
                
                # Fetch user's alerts
                alerts = get_user_alerts(current_user)
                    
                return templates.TemplateResponse("dashboard.html", {
                    "request": request,
                    "username": current_user,
                    "account_value": net_liquidation,
                    "cash_value": total_cash,
                    "buying_power": buying_power,
                    "api_connected": True,
                    "symbols": symbols,
                    "stock_data": stock_data,
                    "alerts": alerts
                })
            else:
                # API error - no data available
                stock_data = await get_stock_data(symbols)
                alerts = get_user_alerts(current_user)
                return templates.TemplateResponse("dashboard.html", {
                    "request": request,
                    "username": current_user,
                    "account_value": "N/A",
                    "cash_value": "N/A",
                    "buying_power": "N/A",
                    "api_connected": False,
                    "error": f"Orders API not available (Status: {response.status_code}).",
                    "symbols": symbols,
                    "stock_data": stock_data,
                    "alerts": alerts
                })
    except Exception as e:
        # Connection error - no data available
        stock_data = await get_stock_data(symbols)
        alerts = get_user_alerts(current_user)
        return templates.TemplateResponse("dashboard.html", {
            "request": request,
            "username": current_user,
            "account_value": "N/A",
            "cash_value": "N/A",
            "buying_power": "N/A",
            "api_connected": False,
            "error": f"Orders API unavailable. (Error: {str(e)})",
            "symbols": symbols,
            "stock_data": stock_data,
            "alerts": alerts
        })

# API routes for symbol management
@app.post("/api/add-symbol")
async def add_symbol(request: Request, symbol: str = Form(...), current_user: str = Depends(get_current_user)):
    """Add a symbol to the user's watchlist"""
    symbol = symbol.upper().strip()
    if not symbol:
        raise HTTPException(status_code=400, detail="Symbol cannot be empty")
    
    symbols = request.session.get("symbols", []).copy()
    if symbol not in symbols:
        symbols.append(symbol)
        request.session["symbols"] = symbols
        request.session.update()
    
    return RedirectResponse(url="/dashboard", status_code=302)

@app.post("/api/remove-symbol")
async def remove_symbol(request: Request, symbol: str = Form(...), current_user: str = Depends(get_current_user)):
    """Remove a symbol from the user's watchlist"""
    symbol = symbol.upper().strip()
    symbols = request.session.get("symbols", []).copy()
    if symbol in symbols:
        symbols.remove(symbol)
        request.session["symbols"] = symbols
        request.session.update()
    
    return RedirectResponse(url="/dashboard", status_code=302)

@app.get("/api/stocks")
async def get_stocks_api(request: Request, current_user: str = Depends(get_current_user)):
    """Get stock data for user's tracked symbols"""
    symbols = request.session.get("symbols", [])
    stock_data = await get_stock_data(symbols)
    return JSONResponse(content=stock_data)

@app.post("/api/orders")
async def place_order(request: Request, current_user: str = Depends(get_current_user)):
    """Place a new order via the external TWS Orders API"""
    try:
        # Get the order data from the request body
        order_data = await request.json()
        
        # Forward the order to the external TWS Orders API
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{EXTERNAL_API_BASE}/api/v1/orders",
                json=order_data,
                headers={"Content-Type": "application/json"}
            )
            
            if response.status_code == 201:
                # Order successfully placed
                result = response.json()
                return JSONResponse(content=result, status_code=201)
            elif response.status_code == 503:
                # Emergency breaker or TWS disconnected
                error_detail = response.json()
                return JSONResponse(
                    content={
                        "error": True,
                        "message": "Trading system unavailable",
                        "detail": error_detail
                    },
                    status_code=503
                )
            elif response.status_code == 429:
                # Rate limited
                return JSONResponse(
                    content={
                        "error": True,
                        "message": "Too many requests - please wait and try again",
                        "detail": {"suggestions": ["Wait a few seconds before placing another order"]}
                    },
                    status_code=429
                )
            else:
                # Other error (validation, etc.)
                error_detail = response.json()
                return JSONResponse(
                    content={
                        "error": True,
                        "message": "Order validation failed",
                        "detail": error_detail
                    },
                    status_code=response.status_code
                )
                
    except httpx.RequestError as e:
        return JSONResponse(
            content={
                "error": True,
                "message": "Connection error to trading system",
                "detail": {"suggestions": ["Check if TWS Orders API is running", "Try again in a few moments"]}
            },
            status_code=503
        )
    except Exception as e:
        return JSONResponse(
            content={
                "error": True,
                "message": f"Unexpected error: {str(e)}",
                "detail": {"suggestions": ["Check your order parameters", "Contact support if issue persists"]}
            },
            status_code=500
        )

@app.get("/api/dashboard-data")
async def get_dashboard_data(request: Request, current_user: str = Depends(get_current_user)):
    """Get all dashboard data as JSON"""
    symbols = request.session.get("symbols", [])
    
    try:
        # Fetch account data from external API
        async with httpx.AsyncClient() as client:
            response = await client.get(f"{EXTERNAL_API_BASE}/api/v1/account")
            if response.status_code == 200:
                account_data = response.json()
                account_values = account_data.get("account_values", {})
                
                net_liquidation = account_values.get("NetLiquidation", {}).get("value", "N/A")
                total_cash = account_values.get("TotalCashValue", {}).get("value", "N/A")
                buying_power = account_values.get("BuyingPower", {}).get("value", 
                              account_values.get("AvailableFunds", {}).get("value", "N/A"))
                api_connected = True
                error = None
            else:
                net_liquidation = "N/A"
                total_cash = "N/A"
                buying_power = "N/A"
                api_connected = False
                error = f"Orders API not available (Status: {response.status_code})."
    except Exception as e:
        net_liquidation = "N/A"
        total_cash = "N/A"
        buying_power = "N/A"
        api_connected = False
        error = f"Orders API unavailable. (Error: {str(e)})"
    
    # Fetch stock data
    stock_data = await get_stock_data(symbols)
    
    # Fetch alerts
    alerts = get_user_alerts(current_user)
    
    return JSONResponse(content={
        "account_value": net_liquidation,
        "cash_value": total_cash,
        "buying_power": buying_power,
        "api_connected": api_connected,
        "error": error,
        "stock_data": stock_data,
        "alerts": alerts,
        "last_updated": __import__('datetime').datetime.now().isoformat()
    })

# Price Alerts API endpoints
@app.post("/api/alerts")
async def create_price_alert(
    request: Request, 
    symbol: str = Form(...),
    target_price: float = Form(...),
    condition: str = Form(...),
    current_user: str = Depends(get_current_user)
):
    """Create a new price alert"""
    # Validate inputs
    if not symbol or not symbol.strip():
        raise HTTPException(status_code=400, detail="Symbol is required")
    
    symbol = symbol.strip().upper()
    
    if target_price <= 0:
        raise HTTPException(status_code=400, detail="Target price must be greater than 0")
    
    if condition not in ["above", "below"]:
        raise HTTPException(status_code=400, detail="Condition must be 'above' or 'below'")
    
    try:
        alert_id = create_alert(current_user, symbol, target_price, condition)
        return RedirectResponse(url="/dashboard", status_code=302)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to create alert: {str(e)}")

@app.get("/api/alerts")
async def get_alerts_api(request: Request, current_user: str = Depends(get_current_user)):
    """Get all alerts for the current user"""
    try:
        alerts = get_user_alerts(current_user)
        return JSONResponse(content={"success": True, "alerts": alerts})
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get alerts: {str(e)}")


@app.post("/api/alerts/{alert_id}/toggle")
async def toggle_alert_api(
    alert_id: int, 
    request: Request, 
    current_user: str = Depends(get_current_user)
):
    """Toggle alert active status"""
    try:
        success = toggle_alert(alert_id, current_user)
        if success:
            return RedirectResponse(url="/dashboard", status_code=302)
        else:
            raise HTTPException(status_code=404, detail="Alert not found")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to toggle alert: {str(e)}")

@app.delete("/api/alerts/{alert_id}")
async def delete_alert_api(
    alert_id: int, 
    request: Request, 
    current_user: str = Depends(get_current_user)
):
    """Delete an alert"""
    try:
        success = delete_alert(alert_id, current_user)
        if success:
            return JSONResponse(content={"success": True})
        else:
            raise HTTPException(status_code=404, detail="Alert not found")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to delete alert: {str(e)}")

@app.post("/api/alerts/{alert_id}/reset")
async def reset_alert_api(
    alert_id: int,
    request: Request,
    current_user: str = Depends(get_current_user)
):
    """Reset a triggered alert to active"""
    try:
        success = reset_triggered_alert(alert_id, current_user)
        if success:
            return RedirectResponse(url="/dashboard", status_code=302)
        else:
            raise HTTPException(status_code=404, detail="Alert not found")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to reset alert: {str(e)}")

@app.get("/health")
async def health_check():
    return {"status": "healthy", "message": "Boursa UI is running"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=3000)