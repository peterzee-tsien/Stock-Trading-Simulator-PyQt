import sys
import numpy as np
import pandas as pd
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLineEdit, QPushButton, QLabel, QFrame, QGridLayout, QGroupBox,
    QProgressBar, QMessageBox, QButtonGroup, QTableWidget, QTableWidgetItem,
    QHeaderView, QComboBox, QDoubleSpinBox, QSpinBox, QTabWidget, QInputDialog
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QTimer
from PyQt6.QtGui import QFont, QColor
import copy
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure
import matplotlib.dates as mdates
import traceback

from data_fetcher import DataFetcher
from portfolio_manager import PortfolioManager

class StockInfoThread(QThread):
    result_ready = pyqtSignal(object, object) # info, error
    def __init__(self, ticker):
        super().__init__()
        self.ticker = ticker
    def run(self):
        try:
            info, err = DataFetcher.get_stock_info(self.ticker)
            self.result_ready.emit(info, err)
        except Exception as e:
            self.result_ready.emit(None, str(e))

class ChartThread(QThread):
    result_ready = pyqtSignal(object, str) # history, error
    def __init__(self, ticker, period):
        super().__init__()
        self.ticker = ticker
        self.period = period
    def run(self):
        try:
            history = DataFetcher.get_history(self.ticker, self.period)
            if history.empty:
                self.result_ready.emit(None, "Failed to fetch historical data.")
            else:
                self.result_ready.emit(history, None)
        except Exception as e:
            self.result_ready.emit(None, str(e))

class PortfolioChartThread(QThread):
    result_ready = pyqtSignal(object) 
    def __init__(self, holdings, cash_cad, cash_usd, period):
        super().__init__()
        self.holdings = copy.deepcopy(holdings)
        self.cash_cad = cash_cad
        self.cash_usd = cash_usd
        self.period = period
    @staticmethod
    def _normalize_index(index, intraday):
        idx = pd.DatetimeIndex(index)
        if intraday:
            if idx.tz is not None:
                return idx.tz_convert('UTC').tz_localize(None)
            return idx
        if idx.tz is not None:
            idx = idx.tz_localize(None)
        return idx.normalize()
    def run(self):
        try:
            intraday = self.period in ['1d', '5d']
            df_total = pd.DataFrame()
            fx_history = DataFetcher.get_history("CADUSD=X", self.period)
            if not fx_history.empty and 'Close' in fx_history:
                fx_close = fx_history['Close'].replace(0, np.nan).dropna()
                if not fx_close.empty:
                    usd_to_cad = 1.0 / fx_close
                    usd_to_cad.index = self._normalize_index(usd_to_cad.index, intraday)
                    usd_to_cad = usd_to_cad[~usd_to_cad.index.duplicated(keep='last')]
                else:
                    usd_to_cad = None
            else:
                usd_to_cad = None
            base_index = None
            for ticker, data in self.holdings.items():
                hist = DataFetcher.get_history(ticker, self.period)
                if hist.empty or 'Close' not in hist: continue
                hist_close = hist['Close'].copy()
                hist_close.index = self._normalize_index(hist_close.index, intraday)
                hist_close = hist_close[~hist_close.index.duplicated(keep='last')]
                if base_index is None:
                    base_index = hist_close.index
                    df_total = pd.DataFrame(index=base_index)
                    df_total['Total_CAD'] = 0.0
                    df_total['Total_USD'] = 0.0
                aligned_close = hist_close.reindex(base_index).ffill().bfill()
                value = aligned_close * data['quantity']
                if usd_to_cad is not None:
                    aligned_fx = usd_to_cad.reindex(base_index).ffill().bfill()
                    if aligned_fx.isna().all():
                        aligned_fx = pd.Series(1.35, index=base_index)
                else:
                    aligned_fx = pd.Series(1.35, index=base_index)
                if data['currency'] == "CAD":
                    df_total['Total_CAD'] += value
                    df_total['Total_USD'] += value / aligned_fx
                else:
                    df_total['Total_USD'] += value
                    df_total['Total_CAD'] += value * aligned_fx
            if base_index is not None:
                if usd_to_cad is not None:
                    aligned_fx = usd_to_cad.reindex(base_index).ffill().bfill()
                    if aligned_fx.isna().all():
                        aligned_fx = pd.Series(1.35, index=base_index)
                else:
                    aligned_fx = pd.Series(1.35, index=base_index)
                df_total['Total_CAD'] += self.cash_cad + (self.cash_usd * aligned_fx)
                df_total['Total_USD'] += self.cash_usd + (self.cash_cad / aligned_fx)
                self.result_ready.emit(df_total)
            else:
                self.result_ready.emit(None)
        except Exception:
            self.result_ready.emit(None)

class RefreshPortfolioThread(QThread):
    result_ready = pyqtSignal(dict) 
    def __init__(self, tickers):
        super().__init__()
        self.tickers = tickers
    def run(self):
        try:
            # Optimize: Use batch fetching instead of one-by-one to avoid rate limits
            prices = DataFetcher.get_batch_prices(self.tickers)
            self.result_ready.emit(prices)
        except Exception as e:
            print(f"Refresh error: {e}")
            self.result_ready.emit({})

class DividendThread(QThread):
    result_ready = pyqtSignal(dict)
    def __init__(self, tickers):
        super().__init__()
        self.tickers = list(tickers)
    def run(self):
        dividends_map = {}
        for ticker in self.tickers:
            try:
                dividends_map[ticker] = DataFetcher.get_dividends(ticker)
            except Exception:
                continue
        self.result_ready.emit(dividends_map)

class ForexThread(QThread):
    result_ready = pyqtSignal(float, float) 
    def run(self):
        try:
            cad_usd = DataFetcher.get_exchange_rate("CADUSD=X")
            usd_cad = DataFetcher.get_exchange_rate("USDCAD=X")
            if cad_usd is not None and usd_cad is not None:
                self.result_ready.emit(cad_usd, usd_cad)
        except Exception:
            pass

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Stock Trading Simulator")
        self.resize(1200, 800)
        self.active_threads = []
        self.portfolio = PortfolioManager()
        self.current_stock_info = None
        self.current_history = None
        self.portfolio_history = None
        self.latest_prices = {}
        self.chart_mode = "stock"
        self.current_period = "1y"
        self.display_currency = "CAD"
        self.usd_to_cad_rate = 1.35 
        self.cad_to_usd_rate = 0.74 
        
        self.init_ui()
        QTimer.singleShot(500, self.initial_load)
        self.refresh_timer = QTimer()
        self.refresh_timer.timeout.connect(self.auto_refresh_portfolio)
        self.refresh_timer.start(60000)

    def track_thread(self, thread):
        self.active_threads.append(thread)
        # Now that custom signals are renamed to result_ready, 
        # thread.finished correctly refers to the built-in arg-less signal.
        thread.finished.connect(lambda t=thread: self.active_threads.remove(t) if t in self.active_threads else None)
        return thread

    def closeEvent(self, event):
        for thread in list(self.active_threads):
            if thread.isRunning():
                thread.quit()
                thread.wait(500)
        event.accept()

    def initial_load(self):
        self.update_fx_rates()
        self.load_profiles_into_ui()

    def init_ui(self):
        main_widget = QWidget()
        self.setCentralWidget(main_widget)
        main_layout = QHBoxLayout(main_widget)
        self.setStyleSheet("""
            QMainWindow, QWidget { background-color: #FFFFFF; color: #1A1A1A; font-family: "Inter", sans-serif; }
            QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox { background-color: #F5F5F5; border: 1px solid #EAEAEA; border-radius: 12px; padding: 8px 15px; }
            QPushButton { background-color: #1A1A1A; color: #FFFFFF; border: none; border-radius: 16px; padding: 10px 20px; font-weight: 600; }
            QPushButton:hover { background-color: #333333; }
            QPushButton#btn_sell, QPushButton#btn_withdraw, QPushButton#btn_new_prof { background-color: #F5F5F5; color: #1A1A1A; border: 1px solid #EAEAEA; }
            QGroupBox { border: 1px solid #EAEAEA; border-radius: 16px; margin-top: 1.5ex; padding-top: 15px; font-weight: 600; }
            QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left; padding: 0 5px; left: 15px; top: 5px; color: #555555; }
            QTableWidget { border: 1px solid #EAEAEA; border-radius: 8px; background-color: #FFFFFF; gridline-color: #F5F5F5; }
            QHeaderView::section { background-color: #F5F5F5; padding: 8px; border: none; font-weight: bold; color: #555555; }
        """)
        self.left_panel = QWidget()
        self.left_panel.setFixedWidth(400)
        left_layout = QVBoxLayout(self.left_panel)
        prof_group = QGroupBox("User Profile")
        prof_layout = QHBoxLayout(prof_group)
        self.combo_profile = QComboBox()
        self.combo_profile.currentTextChanged.connect(self.on_profile_changed)
        self.btn_new_profile = QPushButton("New")
        self.btn_new_profile.setObjectName("btn_new_prof")
        self.btn_new_profile.clicked.connect(self.create_new_profile)
        prof_layout.addWidget(self.combo_profile)
        prof_layout.addWidget(self.btn_new_profile)
        val_group = QWidget()
        val_layout = QVBoxLayout(val_group)
        header_layout = QHBoxLayout()
        header_layout.addWidget(QLabel("<b>Total Portfolio Value</b>"))
        self.combo_currency = QComboBox()
        self.combo_currency.addItems(["CAD", "USD"])
        self.combo_currency.currentTextChanged.connect(self.change_display_currency)
        header_layout.addWidget(self.combo_currency)
        val_layout.addLayout(header_layout)
        self.lbl_total_value = QLabel("$0.00")
        self.lbl_total_value.setFont(QFont("Arial", 28, QFont.Weight.Bold))
        val_layout.addWidget(self.lbl_total_value)
        self.btn_view_port_chart = QPushButton("View Portfolio Chart")
        self.btn_view_port_chart.clicked.connect(self.load_portfolio_chart)
        val_layout.addWidget(self.btn_view_port_chart)
        cash_group = QGroupBox("Cash Management")
        cash_layout = QGridLayout(cash_group)
        self.lbl_cash_cad = QLabel("CAD: $0.00")
        self.lbl_cash_usd = QLabel("USD: $0.00")
        cash_layout.addWidget(self.lbl_cash_cad, 0, 0)
        cash_layout.addWidget(self.lbl_cash_usd, 0, 1)
        self.spin_cash_op = QDoubleSpinBox()
        self.spin_cash_op.setMaximum(100000000)
        self.combo_cash_curr = QComboBox()
        self.combo_cash_curr.addItems(["CAD", "USD"])
        self.btn_deposit = QPushButton("Deposit")
        self.btn_deposit.clicked.connect(self.handle_deposit)
        self.btn_withdraw = QPushButton("Withdraw")
        self.btn_withdraw.setObjectName("btn_withdraw")
        self.btn_withdraw.clicked.connect(self.handle_withdraw)
        op_layout = QHBoxLayout()
        op_layout.addWidget(self.spin_cash_op)
        op_layout.addWidget(self.combo_cash_curr)
        btn_op_layout = QHBoxLayout()
        btn_op_layout.addWidget(self.btn_deposit)
        btn_op_layout.addWidget(self.btn_withdraw)
        cash_layout.addLayout(op_layout, 1, 0, 1, 2)
        cash_layout.addLayout(btn_op_layout, 2, 0, 1, 2)
        holdings_group = QGroupBox("Holdings")
        holdings_layout = QVBoxLayout(holdings_group)
        self.table_holdings = QTableWidget(0, 6)
        self.table_holdings.setHorizontalHeaderLabels(["Ticker", "Qty", "Avg Cost", "Value", "Gain", "Curr"])
        self.table_holdings.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table_holdings.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table_holdings.cellDoubleClicked.connect(self.on_holding_double_click)
        holdings_layout.addWidget(self.table_holdings)
        left_layout.addWidget(prof_group)
        left_layout.addWidget(val_group)
        left_layout.addWidget(cash_group)
        left_layout.addWidget(holdings_group)
        self.right_panel = QWidget()
        right_layout = QVBoxLayout(self.right_panel)
        search_layout = QHBoxLayout()
        self.ticker_input = QLineEdit()
        self.ticker_input.setPlaceholderText("Search Ticker")
        self.ticker_input.returnPressed.connect(self.search_stock)
        self.search_btn = QPushButton("Search")
        self.search_btn.clicked.connect(self.search_stock)
        search_layout.addWidget(self.ticker_input)
        search_layout.addWidget(self.search_btn)
        self.trade_group = QGroupBox("Stock Info & Trading")
        trade_layout = QGridLayout(self.trade_group)
        self.lbl_stock_name = QLabel("Name: N/A")
        self.lbl_stock_name.setFont(QFont("Arial", 16, QFont.Weight.Bold))
        self.lbl_stock_price = QLabel("Price: $0.00")
        trade_layout.addWidget(self.lbl_stock_name, 0, 0, 1, 2)
        trade_layout.addWidget(self.lbl_stock_price, 1, 0, 1, 2)
        self.spin_qty = QDoubleSpinBox()
        self.spin_qty.setMinimum(0.0001); self.spin_qty.setDecimals(4); self.spin_qty.setMaximum(1000000)
        self.spin_qty.valueChanged.connect(self.update_trade_preview)
        self.btn_buy = QPushButton("Buy"); self.btn_buy.clicked.connect(self.handle_buy)
        self.btn_sell = QPushButton("Sell"); self.btn_sell.setObjectName("btn_sell"); self.btn_sell.clicked.connect(self.handle_sell)
        action_layout = QHBoxLayout()
        action_layout.addWidget(QLabel("Qty:")); action_layout.addWidget(self.spin_qty)
        action_layout.addWidget(self.btn_buy); action_layout.addWidget(self.btn_sell)
        self.lbl_trade_preview = QLabel("Total: $0.00")
        trade_layout.addLayout(action_layout, 2, 0, 1, 2)
        trade_layout.addWidget(self.lbl_trade_preview, 3, 0, 1, 2)
        self.trade_group.setEnabled(False)
        self.fundamentals_group = QGroupBox("Key Fundamentals")
        fund_layout = QGridLayout(self.fundamentals_group)
        self.lbl_mkt_cap = QLabel("Market Cap: N/A"); self.lbl_pe = QLabel("PE: N/A")
        self.lbl_eps = QLabel("EPS: N/A"); self.lbl_div_yield = QLabel("Div Yield: N/A")
        self.lbl_52w_range = QLabel("52W Range: N/A")
        fund_layout.addWidget(self.lbl_mkt_cap, 0, 0); fund_layout.addWidget(self.lbl_pe, 0, 1)
        fund_layout.addWidget(self.lbl_eps, 1, 0); fund_layout.addWidget(self.lbl_div_yield, 1, 1)
        fund_layout.addWidget(self.lbl_52w_range, 2, 0, 1, 2)
        self.fundamentals_group.hide()
        chart_group = QWidget(); chart_layout = QVBoxLayout(chart_group)
        self.timeframe_layout = QHBoxLayout(); self.timeframe_group = QButtonGroup(self)
        timeframes = [("1D", "1d"), ("1W", "5d"), ("1M", "1mo"), ("1Y", "1y"), ("MAX", "max")]
        for label, period in timeframes:
            btn = QPushButton(label); btn.setCheckable(True); self.timeframe_group.addButton(btn); self.timeframe_layout.addWidget(btn)
            if period == "1y": btn.setChecked(True)
            btn.clicked.connect(lambda checked, p=period: self.change_timeframe(p))
        chart_layout.addLayout(self.timeframe_layout)
        self.figure = Figure(); self.canvas = FigureCanvas(self.figure); self.ax = self.figure.add_subplot(111)
        chart_layout.addWidget(self.canvas)
        self.annot = self.ax.annotate("", xy=(0,0), xytext=(20,20), textcoords="offset points", bbox=dict(boxstyle="round", fc="white"), arrowprops=dict(arrowstyle="->"))
        self.annot.set_visible(False); self.canvas.mpl_connect("motion_notify_event", self.hover)
        right_layout.addLayout(search_layout); right_layout.addWidget(self.trade_group); right_layout.addWidget(self.fundamentals_group); right_layout.addWidget(chart_group)
        main_layout.addWidget(self.left_panel); main_layout.addWidget(self.right_panel)
        self.progress = QProgressBar(self); self.progress.setRange(0, 0); self.progress.hide()

    def load_profiles_into_ui(self):
        self.combo_profile.blockSignals(True); self.combo_profile.clear()
        profiles = self.portfolio.get_profiles()
        for p in profiles: self.combo_profile.addItem(p["name"], p["id"])
        self.combo_profile.blockSignals(False)
        if profiles: self.on_profile_changed(profiles[0]["name"])
        else: self.refresh_portfolio_ui()

    def create_new_profile(self):
        name, ok = QInputDialog.getText(self, "New Profile", "Name:")
        if ok and name:
            clean_name = name.strip()
            success, msg = self.portfolio.create_profile(clean_name)
            if success:
                self.load_profiles_into_ui()
                self.combo_profile.setCurrentText(clean_name)
            else:
                QMessageBox.warning(self, "Profile Error", msg)

    def on_profile_changed(self, name):
        if not name: return
        self.portfolio.load_profile(name)
        self.latest_prices = {}
        self.refresh_portfolio_ui(); self.check_dividends()

    def update_fx_rates(self):
        worker = self.track_thread(ForexThread())
        worker.result_ready.connect(self.on_fx_fetched); worker.start()
    def on_fx_fetched(self, cu, uc):
        self.cad_to_usd_rate = cu; self.usd_to_cad_rate = uc
        self.refresh_portfolio_ui()

    def auto_refresh_portfolio(self):
        self.update_fx_rates(); self.check_dividends()
        if not self.portfolio.holdings: return
        worker = self.track_thread(RefreshPortfolioThread(list(self.portfolio.holdings.keys())))
        worker.result_ready.connect(self.on_auto_refresh_finished); worker.start()

    def on_auto_refresh_finished(self, prices):
        for ticker, price in prices.items():
            if price is not None and np.isfinite(price):
                self.latest_prices[ticker] = float(price)
        self.refresh_portfolio_ui()

    def check_dividends(self):
        if self.portfolio.current_profile_id is not None and self.portfolio.holdings:
            worker = self.track_thread(DividendThread(self.portfolio.holdings.keys()))
            worker.result_ready.connect(self.on_dividends_processed); worker.start()
    def on_dividends_processed(self, dividends_map):
        if not dividends_map:
            return
        msgs = self.portfolio.process_dividends(lambda tk: dividends_map.get(tk, pd.Series(dtype=float)))
        if msgs:
            self.refresh_portfolio_ui()
            QMessageBox.information(self, "Dividends", "\n".join(msgs))

    def refresh_portfolio_ui(self):
        if self.portfolio.current_profile_id is None: return
        self.lbl_cash_cad.setText(f"CAD: ${self.portfolio.cash_cad:,.2f}")
        self.lbl_cash_usd.setText(f"USD: ${self.portfolio.cash_usd:,.2f}")
        self.table_holdings.setRowCount(0)
        total_cad = self.portfolio.cash_cad; total_usd = self.portfolio.cash_usd
        for i, (tk, d) in enumerate(self.portfolio.holdings.items()):
            avg_cost = d['avg_cost']
            qty = d['quantity']
            price = self.latest_prices.get(tk, avg_cost)
            if price is None or not np.isfinite(price):
                price = avg_cost
            mkt_val = qty * price
            gain = ((price - avg_cost) / avg_cost * 100) if avg_cost > 0 else 0.0
            self.table_holdings.insertRow(i)
            self.table_holdings.setItem(i, 0, QTableWidgetItem(tk))
            self.table_holdings.setItem(i, 1, QTableWidgetItem(f"{qty:.4f}"))
            self.table_holdings.setItem(i, 2, QTableWidgetItem(f"${avg_cost:,.2f}"))
            self.table_holdings.setItem(i, 3, QTableWidgetItem(f"${mkt_val:,.2f}"))
            item_gain = QTableWidgetItem(f"{gain:+.2f}%")
            item_gain.setForeground(QColor("#00C805" if gain >= 0 else "#FF5000"))
            self.table_holdings.setItem(i, 4, item_gain)
            self.table_holdings.setItem(i, 5, QTableWidgetItem(d['currency']))
            if d['currency'] == 'CAD': total_cad += mkt_val
            else: total_usd += mkt_val
        val = total_cad + (total_usd * self.usd_to_cad_rate) if self.display_currency == "CAD" else total_usd + (total_cad * self.cad_to_usd_rate)
        self.lbl_total_value.setText(f"${val:,.2f} {self.display_currency}")

    def change_display_currency(self, t):
        self.display_currency = t
        self.refresh_portfolio_ui()
        if self.chart_mode == "portfolio":
            self.draw_portfolio_chart()
    def handle_deposit(self):
        success, msg = self.portfolio.deposit(self.spin_cash_op.value(), self.combo_cash_curr.currentText())
        if success:
            self.refresh_portfolio_ui(); self.spin_cash_op.setValue(0)
        else:
            QMessageBox.warning(self, "Deposit Error", msg)
    def handle_withdraw(self):
        success, msg = self.portfolio.withdraw(self.spin_cash_op.value(), self.combo_cash_curr.currentText())
        if success:
            self.refresh_portfolio_ui(); self.spin_cash_op.setValue(0)
        else:
            QMessageBox.warning(self, "Withdraw Error", msg)
    def on_holding_double_click(self, r, c):
        it = self.table_holdings.item(r, 0)
        if it: self.ticker_input.setText(it.text()); self.search_stock()

    def search_stock(self):
        tk = self.ticker_input.text().strip().upper()
        if not tk:
            return
        if self.portfolio.current_profile_id is None:
            QMessageBox.information(self, "No Profile", "Please create or select a profile first.")
            return
        self.search_btn.setEnabled(False); self.chart_mode = "stock"
        worker = self.track_thread(StockInfoThread(tk))
        worker.result_ready.connect(self.on_info_fetched); worker.start()
        self.load_chart(tk, self.current_period)

    def on_info_fetched(self, info, err):
        self.search_btn.setEnabled(True)
        if err or not info:
            QMessageBox.warning(self, "Error", err or "Invalid Ticker or No Data Found")
            return
        self.current_stock_info = info; self.trade_group.setEnabled(True)
        self.lbl_stock_name.setText(f"{info['name']} ({info['symbol']})")
        current_price = info.get('current_price') or 0
        pt = f"Price: ${current_price:.2f} {info['currency']}"
        if info.get('ext_price') is not None: pt += f" ({info['ext_label']}: ${info['ext_price']:.2f})"
        self.lbl_stock_price.setText(pt); self.fundamentals_group.show()
        mc = info.get('market_cap') or 0
        mc_s = f"${mc/1e12:.1f}T" if mc > 1e12 else f"${mc/1e9:.1f}B" if mc > 1e9 else f"${mc/1e6:.1f}M" if mc > 0 else "N/A"
        pe = info.get('pe_ratio')
        pe_s = f"{pe:.2f}" if isinstance(pe, (int, float)) and np.isfinite(pe) else "N/A"
        eps = info.get('eps') or 0
        div_yield = info.get('div_yield') or 0
        low_52w = info.get('fifty_two_week_low') or 0
        high_52w = info.get('fifty_two_week_high') or 0
        self.lbl_mkt_cap.setText(f"Cap: {mc_s}"); self.lbl_pe.setText(f"PE: {pe_s}")
        self.lbl_eps.setText(f"EPS: ${eps:.2f}"); self.lbl_div_yield.setText(f"Div: {div_yield*100:.2f}%")
        self.lbl_52w_range.setText(f"52W: ${low_52w:.2f} - ${high_52w:.2f}")
        self.update_trade_preview()

    def update_trade_preview(self):
        if self.current_stock_info:
            tot = self.spin_qty.value() * self.current_stock_info['current_price']; curr = self.current_stock_info['currency']
            self.lbl_trade_preview.setText(f"Total: ${tot:,.2f} {curr} (~${tot*self.usd_to_cad_rate if curr=='USD' else tot*self.cad_to_usd_rate:,.2f} {'CAD' if curr=='USD' else 'USD'})")

    def handle_buy(self):
        if self.current_stock_info:
            success, msg = self.portfolio.buy_stock(
                self.current_stock_info['symbol'],
                self.spin_qty.value(),
                self.current_stock_info['current_price'],
                self.current_stock_info['currency'],
                self.cad_to_usd_rate,
                self.usd_to_cad_rate
            )
            if success:
                self.latest_prices[self.current_stock_info['symbol']] = self.current_stock_info['current_price']
                self.refresh_portfolio_ui()
            else:
                QMessageBox.warning(self, "Buy Error", msg)
    def handle_sell(self):
        if self.current_stock_info:
            success, msg = self.portfolio.sell_stock(
                self.current_stock_info['symbol'],
                self.spin_qty.value(),
                self.current_stock_info['current_price']
            )
            if success:
                self.refresh_portfolio_ui()
            else:
                QMessageBox.warning(self, "Sell Error", msg)

    def load_chart(self, tk, p):
        worker = self.track_thread(ChartThread(tk, p))
        worker.result_ready.connect(self.on_chart_fetched); worker.start()
    def on_chart_fetched(self, h, e):
        if not e: self.current_history = h; self.draw_stock_chart()
    def change_timeframe(self, p):
        self.current_period = p
        if self.chart_mode == "stock" and self.current_stock_info: self.load_chart(self.current_stock_info['symbol'], p)
        elif self.chart_mode == "portfolio": self.load_portfolio_chart()

    def _create_annot(self):
        self.annot = self.ax.annotate(
            "", xy=(0, 0), xytext=(20, 20), textcoords="offset points",
            bbox=dict(boxstyle="round", fc="white"),
            arrowprops=dict(arrowstyle="->")
        )
        self.annot.set_visible(False)

    def draw_stock_chart(self):
        if self.current_history is None or self.current_history.empty or self.current_stock_info is None: return
        self.ax.clear(); self.ax.plot(self.current_history.index, self.current_history['Close'], color='#1A1A1A')
        self.ax.set_title(f"{self.current_stock_info['symbol']} - {self.current_period.upper()}")
        self._create_annot(); self.format_xaxis(); self.canvas.draw()

    def load_portfolio_chart(self):
        self.chart_mode = "portfolio"
        worker = self.track_thread(PortfolioChartThread(self.portfolio.holdings, self.portfolio.cash_cad, self.portfolio.cash_usd, self.current_period))
        worker.result_ready.connect(self.on_port_chart_fetched); worker.start()
    def on_port_chart_fetched(self, df):
        if df is not None: self.portfolio_history = df; self.draw_portfolio_chart()
    def draw_portfolio_chart(self):
        if self.portfolio_history is None or self.portfolio_history.empty: return
        self.ax.clear(); col = 'Total_CAD' if self.display_currency == "CAD" else 'Total_USD'
        self.ax.plot(self.portfolio_history.index, self.portfolio_history[col], color='#00C805')
        self.ax.set_title(f"Portfolio Value ({self.display_currency})")
        self._create_annot(); self.format_xaxis(); self.canvas.draw()

    def format_xaxis(self):
        if self.current_period == '1d':
            fmt = '%H:%M'
        elif self.current_period == '5d':
            fmt = '%b %d %H:%M'
        elif self.current_period in ['1mo', '3mo']:
            fmt = '%b %d'
        else:
            fmt = '%b %Y'
        self.ax.xaxis.set_major_formatter(mdates.DateFormatter(fmt))
        self.figure.autofmt_xdate()
    def hover(self, event):
        if event.inaxes == self.ax and event.xdata is not None:
            df = self.current_history if self.chart_mode == "stock" else self.portfolio_history
            if df is None or df.empty: return
            x_data = mdates.date2num(df.index)
            idx = (np.abs(x_data - event.xdata)).argmin()
            col = 'Close' if self.chart_mode == "stock" else ('Total_CAD' if self.display_currency == "CAD" else 'Total_USD')
            y_val = df.iloc[idx][col]
            if pd.isna(y_val):
                self.annot.set_visible(False); self.canvas.draw_idle()
                return
            self.annot.xy = (x_data[idx], y_val)
            date_fmt = '%Y-%m-%d %H:%M' if self.current_period in ['1d', '5d'] else '%Y-%m-%d'
            self.annot.set_text(f"{df.index[idx].strftime(date_fmt)}\n${y_val:,.2f}")
            self.annot.set_visible(True); self.canvas.draw_idle()
        else: self.annot.set_visible(False); self.canvas.draw_idle()

if __name__ == '__main__':
    try:
        app = QApplication(sys.argv)
        window = MainWindow()
        window.show()
        sys.exit(app.exec())
    except Exception:
        traceback.print_exc()
        input("Error...")
