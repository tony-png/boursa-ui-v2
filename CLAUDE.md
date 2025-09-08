# Boursa UI v2 - Stock Trading Application

## Project Overview
Custom stock trading application frontend that consumes EXTERNAL APIs for real-time market data and order management via the endpoints listed below.

## Quick Start
```bash
# Install dependencies and run
uv run python -m uvicorn app.main:app --port 3000 --reload

# Check external APIs
curl http://localhost:8000/health
curl http://localhost:8000/stock/AAPL
```

## Architecture
- **Frontend**: This FastAPI application (port 3000)
- **Data API**: External TWS Stock Data API (port 8000)
- **Orders API**: External TWS Orders API v2 (port 8001)

## External API Integration

### Market Data (localhost:8000)
- `GET /stock/{symbol}` - Single stock price
- `GET /stocks?symbols=AAPL,MSFT` - Multiple stocks (max 20)
- `GET /health` - Connection status

### Order Management (localhost:8001)
- `GET /api/v1/orders/all` - All orders
- `POST /api/v1/orders` - Create order
- `PUT /api/v1/orders/{order_id}` - Modify order
- `DELETE /api/v1/orders/{order_id}` - Cancel order
- `GET /api/v1/positions` - Current positions
- `GET /api/v1/account` - Account summary

### Emergency Controls (Orders API)
- `POST /emergency/breaker/trigger` - Stop all new orders
- `GET /rate-limits/status` - Rate limit monitoring

## Development Commands
```bash
# Run with hot reload
uv run python -m uvicorn app.main:app --port 3000 --reload

# Run tests
uv run pytest

# Lint and format
uv run ruff check
uv run ruff format
```

## Prerequisites
- External TWS APIs running on localhost:8000

## Configuration
- Frontend port: 3000
- External APIs: localhost:8000
- Max symbols per request: 20

## Important Notes
- Frontend consumes EXTERNAL APIs - do not recreate backend services
- Always verify external API health before trading operations
- Emergency breaker system provides trading safety controls
- All market data and orders are real-time via TWS integration
- Always write failing test first. Follow good TDD development processes.
- Follow proper FastAPI project structure - avoid one big monolithic file.
