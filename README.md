# Stock Trading Simulator

A professional-grade desktop stock trading simulator built with Python and PyQt6. Featuring a clean, Wealthsimple-inspired modern UI, it allows you to practice trading with real-time market data, manage multiple profiles, and simulate complex financial scenarios like fractional shares and dividend payouts.

## Key Features

*   **Modern Wealthsimple Aesthetic:** Clean light theme with interactive charts, pill-shaped buttons, and intuitive navigation.
*   **Multi-Profile Support:** Create and switch between multiple independent trading profiles (Safe, Aggressive, etc.) powered by a local SQLite database.
*   **Dual Currency (CAD & USD):** Maintain separate cash balances for CAD and USD. View your total portfolio value in either currency using live exchange rates.
*   **Smart Auto-Conversion:** Buy US stocks using your CAD balance (or vice-versa). The simulator automatically converts the shortfall using live Forex rates.
*   **Fractional Shares:** Buy and sell shares with high precision (up to 4 decimal places).
*   **Dividend Simulation:** Automatically tracks ex-dividend dates for your holdings and deposits cash payouts directly into your account.
*   **Extended Hours Trading:** View Pre-market and After-hours prices and charts for supported US equities.
*   **Interactive Portfolio Tracking:**
    *   **Interactive Charts:** Hover over price lines to see exact values and dates.
    *   **DCA Analytics:** Real-time Gain/Loss (%) and Market Value tracking for every holding.
    *   **Portfolio History:** Visualize the historical performance of your current holdings + cash combined.
*   **Key Fundamentals:** Instantly view Market Cap, PE Ratio (TTM), EPS (TTM), Dividend Yield, and 52-Week Range for any searched stock.
*   **Live Data:** Automatic 60-second refreshes keep your portfolio performance up-to-date with the latest market moves.

## Prerequisites

*   Python 3.8 or higher
*   Internet connection (for `yfinance` data)

## Installation & Running

### The Easy Way (Windows)
Simply double-click the **`setup_and_run.bat`** file in the project folder. This will automatically:
1. Create a Python virtual environment.
2. Install all necessary dependencies (`PyQt6`, `yfinance`, `matplotlib`, `pandas`, `numpy`).
3. Launch the application.

### Manual Installation
1.  Navigate to the project directory: `cd C:\Users\ppab8\stock_simulator`
2.  Create a virtual environment: `python -m venv venv`
3.  Activate it: `.\venv\Scripts\Activate.ps1` (PowerShell) or `source venv/bin/activate` (Linux/Mac)
4.  Install requirements: `pip install -r requirements.txt`
5.  Run: `python main_window.py`

## How to Use

1.  **Create a Profile:** Use the "User Profile" box at the top left to create your first trading profile.
2.  **Deposit Funds:** Add some virtual CAD or USD to your account in the "Cash Management" section.
3.  **Search & Trade:** Enter a ticker (e.g., `AAPL` or `SHOP.TO`) in the search bar. Check the fundamentals and chart, then enter a quantity to Buy or Sell.
4.  **Monitor Performance:** Watch your "Holdings" table for real-time Gain/Loss updates and use the "View Portfolio Chart" button to see your overall progress.

## Disclaimer

This application is a simulator for educational and entertainment purposes only. It uses real market data but does not perform real financial transactions. Always perform your own research before making real-world investment decisions.
