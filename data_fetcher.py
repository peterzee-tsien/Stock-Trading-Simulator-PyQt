import yfinance as yf
import pandas as pd

class DataFetcher:
    """Fetches market data and forex rates using yfinance."""

    @staticmethod
    def get_history(ticker_symbol: str, period: str = "1y"):
        """Fetches historical price data including extended hours for short periods."""
        try:
            ticker = yf.Ticker(ticker_symbol)
            intervals = {
                '1d': '5m',
                '5d': '15m',
                '1mo': '1d',
                '3mo': '1d',
                '1y': '1d',
                '5y': '1wk',
                'max': '1mo'
            }
            interval = intervals.get(period, '1d')
            # Include pre/post market data for 1d and 5d views
            prepost = period in ['1d', '5d']
            history = ticker.history(period=period, interval=interval, prepost=prepost)
            return history
        except Exception as e:
            print(f"Error fetching history for {ticker_symbol}: {e}")
            return pd.DataFrame()

    @staticmethod
    def get_stock_info(ticker_symbol: str):
        """Fetches current price, basic info, and extended hours data."""
        try:
            ticker = yf.Ticker(ticker_symbol)
            info = ticker.info
            
            if not info or 'shortName' not in info:
                return None, "Invalid Ticker or No Data Found"
            
            currency = info.get("currency", "USD")
            if ticker_symbol.upper().endswith(".TO") or ticker_symbol.upper().endswith(".V"):
                currency = "CAD"
            elif currency not in ["USD", "CAD"]:
                currency = "USD"

            # Check for extended market prices
            regular_price = info.get("regularMarketPrice", info.get("currentPrice", 0))
            pre_price = info.get("preMarketPrice")
            post_price = info.get("postMarketPrice")
            
            ext_price = None
            ext_label = None
            
            # Simple logic: if post_price exists and is different from regular, use it. 
            # If pre_price exists and it's morning, use it.
            if post_price and post_price != regular_price:
                ext_price = post_price
                ext_label = "After-hours"
            elif pre_price and pre_price != regular_price:
                ext_price = pre_price
                ext_label = "Pre-market"

            current_price = regular_price
            if current_price == 0:
                hist = ticker.history(period="1d")
                if not hist.empty:
                    current_price = hist['Close'].iloc[-1]

            return {
                "name": info.get("shortName", ticker_symbol),
                "current_price": current_price,
                "ext_price": ext_price,
                "ext_label": ext_label,
                "currency": currency,
                "symbol": ticker_symbol.upper(),
                "market_cap": info.get("marketCap", 0),
                "pe_ratio": info.get("trailingPE", 0),
                "eps": info.get("trailingEps", 0),
                "div_yield": info.get("dividendYield", 0),
                "fifty_two_week_low": info.get("fiftyTwoWeekLow", 0),
                "fifty_two_week_high": info.get("fiftyTwoWeekHigh", 0)
            }, None

        except Exception as e:
            return None, f"Error fetching data: {str(e)}"

    @staticmethod
    def get_exchange_rate(pair="CADUSD=X"):
        """Fetches the latest exchange rate. 
        CADUSD=X -> 1 CAD in USD
        USDCAD=X -> 1 USD in CAD
        """
        try:
            ticker = yf.Ticker(pair)
            hist = ticker.history(period="1d")
            if not hist.empty:
                return hist['Close'].iloc[-1]
            return 1.0 # Fallback
        except Exception as e:
            print(f"Error fetching forex {pair}: {e}")
            return 1.0 # Fallback

    @staticmethod
    def get_batch_prices(tickers: list):
        """Fetches the latest closing prices for a list of tickers in a single request."""
        if not tickers:
            return {}
        try:
            # yf.download is much faster and counts as fewer requests than individual Ticker objects
            data = yf.download(tickers, period="1d", interval="1m", progress=False, group_by='ticker')
            prices = {}
            for ticker in tickers:
                try:
                    if len(tickers) == 1:
                        # yfinance returns a different structure for a single ticker
                        prices[ticker] = data['Close'].iloc[-1]
                    else:
                        prices[ticker] = data[ticker]['Close'].iloc[-1]
                except Exception:
                    continue
            return prices
        except Exception as e:
            print(f"Error in batch download: {e}")
            return {}

    @staticmethod
    def get_dividends(ticker_symbol: str):
        """Fetches dividend history."""
        try:
            ticker = yf.Ticker(ticker_symbol)
            return ticker.dividends
        except Exception as e:
            print(f"Error fetching dividends for {ticker_symbol}: {e}")
            return pd.Series()
