import sqlite3
import math
from contextlib import closing
import pandas as pd
from datetime import datetime, timezone

class PortfolioManager:
    """Manages cash balances, stock holdings, and SQLite persistence for multiple profiles."""
    
    DB_PATH = "simulator.db"

    def __init__(self):
        self.init_db()
        self.current_profile_id = None
        self.cash_cad = 0.0
        self.cash_usd = 0.0
        self.holdings = {} # format: {"AAPL": {"quantity": 10.0, "avg_cost": 150.0, "currency": "USD", "last_div_check": "..."}}

    def init_db(self):
        with closing(sqlite3.connect(self.DB_PATH)) as conn:
            cursor = conn.cursor()
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS profiles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT UNIQUE,
                    cash_cad REAL DEFAULT 0.0,
                    cash_usd REAL DEFAULT 0.0
                )
            ''')
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS holdings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    profile_id INTEGER,
                    ticker TEXT,
                    quantity REAL,
                    avg_cost REAL,
                    currency TEXT,
                    last_div_check TEXT,
                    FOREIGN KEY(profile_id) REFERENCES profiles(id),
                    UNIQUE(profile_id, ticker)
                )
            ''')
            
            # Migration: Add last_div_check column if it doesn't exist
            cursor.execute("PRAGMA table_info(holdings)")
            columns = [row[1] for row in cursor.fetchall()]
            if 'last_div_check' not in columns:
                cursor.execute("ALTER TABLE holdings ADD COLUMN last_div_check TEXT")
                
            conn.commit()

    def get_profiles(self):
        """Returns a list of dicts with profile id and name."""
        with closing(sqlite3.connect(self.DB_PATH)) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id, name FROM profiles")
            return [{"id": row[0], "name": row[1]} for row in cursor.fetchall()]

    def create_profile(self, name: str):
        """Creates a new profile. Returns (success, msg)."""
        if not name.strip():
            return False, "Profile name cannot be empty."
            
        try:
            with closing(sqlite3.connect(self.DB_PATH)) as conn:
                cursor = conn.cursor()
                cursor.execute("INSERT INTO profiles (name) VALUES (?)", (name.strip(),))
                conn.commit()
                return True, "Profile created."
        except sqlite3.IntegrityError:
            return False, "Profile name already exists."

    def load_profile(self, profile_name: str):
        """Loads a profile's data into memory."""
        with closing(sqlite3.connect(self.DB_PATH)) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id, cash_cad, cash_usd FROM profiles WHERE name=?", (profile_name,))
            row = cursor.fetchone()
            
            if row:
                self.current_profile_id = row[0]
                self.cash_cad = row[1]
                self.cash_usd = row[2]
                
                cursor.execute("SELECT ticker, quantity, avg_cost, currency, last_div_check FROM holdings WHERE profile_id=?", (self.current_profile_id,))
                self.holdings = {}
                for h in cursor.fetchall():
                    self.holdings[h[0]] = {
                        "quantity": h[1],
                        "avg_cost": h[2],
                        "currency": h[3],
                        "last_div_check": h[4] or datetime.now(timezone.utc).isoformat()
                    }
                return True
            return False

    def save_cash(self):
        if self.current_profile_id is None: return
        with closing(sqlite3.connect(self.DB_PATH)) as conn:
            cursor = conn.cursor()
            cursor.execute("UPDATE profiles SET cash_cad=?, cash_usd=? WHERE id=?", 
                           (self.cash_cad, self.cash_usd, self.current_profile_id))
            conn.commit()

    def save_holding(self, ticker: str):
        if self.current_profile_id is None: return
        data = self.holdings[ticker]
        with closing(sqlite3.connect(self.DB_PATH)) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id FROM holdings WHERE profile_id=? AND ticker=?", (self.current_profile_id, ticker))
            if cursor.fetchone():
                cursor.execute("UPDATE holdings SET quantity=?, avg_cost=?, currency=?, last_div_check=? WHERE profile_id=? AND ticker=?",
                               (data['quantity'], data['avg_cost'], data['currency'], data['last_div_check'], self.current_profile_id, ticker))
            else:
                cursor.execute("INSERT INTO holdings (profile_id, ticker, quantity, avg_cost, currency, last_div_check) VALUES (?, ?, ?, ?, ?, ?)",
                               (self.current_profile_id, ticker, data['quantity'], data['avg_cost'], data['currency'], data['last_div_check']))
            conn.commit()

    def remove_holding(self, ticker: str):
        if self.current_profile_id is None: return
        with closing(sqlite3.connect(self.DB_PATH)) as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM holdings WHERE profile_id=? AND ticker=?", (self.current_profile_id, ticker))
            conn.commit()

    def deposit(self, amount: float, currency: str):
        if self.current_profile_id is None:
            return False, "No profile loaded. Please create or select a profile."
        if amount <= 0:
            return False, "Deposit amount must be positive."
            
        if currency == "CAD":
            self.cash_cad += amount
        elif currency == "USD":
            self.cash_usd += amount
        else:
            return False, "Unsupported currency."
            
        self.save_cash()
        return True, f"Deposited ${amount:.2f} {currency}."

    def withdraw(self, amount: float, currency: str):
        if self.current_profile_id is None:
            return False, "No profile loaded."
        if amount <= 0:
            return False, "Withdraw amount must be positive."
            
        if currency == "CAD":
            if self.cash_cad < amount:
                return False, "Insufficient CAD balance."
            self.cash_cad -= amount
        elif currency == "USD":
            if self.cash_usd < amount:
                return False, "Insufficient USD balance."
            self.cash_usd -= amount
        else:
            return False, "Unsupported currency."
            
        self.save_cash()
        return True, f"Withdrew ${amount:.2f} {currency}."

    def buy_stock(self, ticker: str, quantity: float, price: float, currency: str, fx_cad_to_usd: float, fx_usd_to_cad: float):
        if self.current_profile_id is None:
            return False, "No profile loaded."
        if quantity <= 0:
            return False, "Quantity must be greater than 0."
        if not math.isfinite(price) or price <= 0:
            return False, "Price must be a positive number."
            
        total_cost = quantity * price
        
        # Check sufficient funds & auto-convert if necessary
        if currency == "CAD":
            if self.cash_cad >= total_cost:
                self.cash_cad -= total_cost
            else:
                if not math.isfinite(fx_cad_to_usd) or fx_cad_to_usd <= 0:
                    return False, "Invalid CAD to USD exchange rate."
                shortfall_cad = total_cost - self.cash_cad
                cost_in_usd = shortfall_cad * fx_cad_to_usd
                if self.cash_usd >= cost_in_usd:
                    self.cash_cad = 0
                    self.cash_usd -= cost_in_usd
                else:
                    return False, f"Insufficient funds across both CAD and USD.\nNeed ${total_cost:.2f} CAD."
                    
        elif currency == "USD":
            if self.cash_usd >= total_cost:
                self.cash_usd -= total_cost
            else:
                if not math.isfinite(fx_usd_to_cad) or fx_usd_to_cad <= 0:
                    return False, "Invalid USD to CAD exchange rate."
                shortfall_usd = total_cost - self.cash_usd
                cost_in_cad = shortfall_usd * fx_usd_to_cad
                if self.cash_cad >= cost_in_cad:
                    self.cash_usd = 0
                    self.cash_cad -= cost_in_cad
                else:
                    return False, f"Insufficient funds across both USD and CAD.\nNeed ${total_cost:.2f} USD."
        else:
            return False, "Unsupported currency."

        self.save_cash()

        # Update holdings
        if ticker in self.holdings:
            old_qty = self.holdings[ticker]["quantity"]
            old_avg = self.holdings[ticker]["avg_cost"]
            new_qty = old_qty + quantity
            new_avg = ((old_qty * old_avg) + total_cost) / new_qty
            
            self.holdings[ticker]["quantity"] = new_qty
            self.holdings[ticker]["avg_cost"] = new_avg
        else:
            self.holdings[ticker] = {
                "quantity": quantity,
                "avg_cost": price,
                "currency": currency,
                "last_div_check": datetime.now(timezone.utc).isoformat()
            }

        self.save_holding(ticker)
        return True, f"Successfully bought {quantity} shares of {ticker}."

    def sell_stock(self, ticker: str, quantity: float, price: float):
        if self.current_profile_id is None:
            return False, "No profile loaded."
        if quantity <= 0:
            return False, "Quantity must be greater than 0."
        if not math.isfinite(price) or price <= 0:
            return False, "Price must be a positive number."
            
        if ticker not in self.holdings or self.holdings[ticker]["quantity"] < (quantity - 1e-9):
            return False, "Insufficient shares to sell."

        currency = self.holdings[ticker]["currency"]
        total_revenue = quantity * price

        # Update holdings
        self.holdings[ticker]["quantity"] -= quantity
        if self.holdings[ticker]["quantity"] < 1e-9: # Effectively zero
            del self.holdings[ticker]
            self.remove_holding(ticker)
        else:
            self.save_holding(ticker)

        # Add funds back
        if currency == "CAD":
            self.cash_cad += total_revenue
        elif currency == "USD":
            self.cash_usd += total_revenue

        self.save_cash()
        return True, f"Successfully sold {quantity} shares of {ticker}."

    def process_dividends(self, fetch_dividends_func):
        if self.current_profile_id is None: return []
        
        payout_messages = []
        now = pd.Timestamp.now(tz='UTC')
        
        for ticker, data in list(self.holdings.items()):
            try:
                last_check = pd.to_datetime(data['last_div_check'])
                if last_check.tzinfo is None:
                    last_check = last_check.tz_localize('UTC')
                else:
                    last_check = last_check.tz_convert('UTC')

                dividends = fetch_dividends_func(ticker)
                if dividends is None or dividends.empty:
                    self.holdings[ticker]['last_div_check'] = now.isoformat()
                    self.save_holding(ticker)
                    continue
                
                div_dates = pd.DatetimeIndex(pd.to_datetime(dividends.index))
                if div_dates.tz is None:
                    div_dates = div_dates.tz_localize('UTC')
                else:
                    div_dates = div_dates.tz_convert('UTC')

                new_dividends = dividends[div_dates > last_check].dropna()
                if not new_dividends.empty:
                    total_div_per_share = float(new_dividends.sum())
                    payout = total_div_per_share * data['quantity']
                    if payout > 0:
                        currency = data['currency']
                        if currency == "CAD":
                            self.cash_cad += payout
                        else:
                            self.cash_usd += payout
                        payout_messages.append(f"Received ${payout:.2f} {currency} dividend from {ticker}.")
                
                self.holdings[ticker]['last_div_check'] = now.isoformat()
                self.save_holding(ticker)
            except Exception:
                continue
                
        if payout_messages:
            self.save_cash()
        return payout_messages
