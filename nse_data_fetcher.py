"""
NSE Data Fetcher Module
Fetches historical data from NSE India archives (Bhav Copy + Delivery Data)
Supports both single ticker and batch (multi-ticker) modes
"""

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import pandas as pd
from datetime import datetime, timedelta
import time
import logging
import io
import threading
from collections import OrderedDict, Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List, Dict

logger = logging.getLogger(__name__)   # configured by the entry point (main.py)


def _make_session():
    """Session with retry/backoff for transient network failures.

    Every network call in this module previously failed permanently on the
    first timeout/connection error/5xx response, even though these are
    common and often transient against NSE's servers - a single flaky
    request could fail an entire ticker (or a whole day's bhav copy) that
    would have succeeded on a retry a second later.
    """
    session = requests.Session()
    try:
        retry = Retry(
            total=3,
            backoff_factor=0.5,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=['GET'],
        )
    except TypeError:
        # Older urllib3 (<1.26) uses method_whitelist instead of allowed_methods
        retry = Retry(
            total=3,
            backoff_factor=0.5,
            status_forcelist=[429, 500, 502, 503, 504],
            method_whitelist=['GET'],
        )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount('https://', adapter)
    session.mount('http://', adapter)
    return session


class NSEDataFetcher:
    """Fetch data from NSE India archives"""

    def __init__(self):
        self.base_url = "https://www.nseindia.com"
        self.archives_url = "https://archives.nseindia.com"
        # `session` is a per-thread property (see below) — worker threads must
        # not share one requests.Session.
        self._thread_local = threading.local()
        # Guards the bhav-copy LRU below, which several worker threads mutate.
        self._cache_lock = threading.Lock()
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept': '*/*',
            'Accept-Language': 'en-US,en;q=0.9',
            'Connection': 'keep-alive',
        }
        # Cache bhav copy data to avoid re-fetching. Bounded LRU (not a plain
        # dict) - a multi-year initial backfill can pull in ~250 dates/year,
        # each holding a full-market bhav copy (~2000 rows) in memory for the
        # life of the process; an unbounded dict would keep growing for the
        # whole run with no eviction.
        #
        # SIZING MATTERS: the run scans the same date list once per ticker
        # batch, in the same order. If capacity is even one short of the number
        # of dates, LRU degenerates to a 100% miss rate — a sequential scan of
        # N+1 items through an N-slot LRU evicts each entry just before it is
        # next needed. A 730-day window is 501 trading dates, so a 500-slot
        # cache would re-download the entire history for all 22 batches
        # (~11,000 bhav copies instead of ~501). Keep this comfortably above
        # the trading-date count for the largest window in use.
        self._bhavcopy_cache_max = 700
        self.cache = OrderedDict()
        self._empty_dates = set()     # dates that returned nothing this run (see _get_or_fetch_bhavcopy)

        # NSE Trading Holidays (update annually)
        # Source: https://www.nseindia.com/regulations/trading-holidays
        # Official NSE circular (Dec 2024). Muhurat-session days are listed: their
        # one-hour bhav copy is not a normal session.
        self.trading_holidays_2025 = {
            datetime(2025, 2, 26),   # Mahashivratri
            datetime(2025, 3, 14),   # Holi
            datetime(2025, 3, 31),   # Id-Ul-Fitr (Eid)
            datetime(2025, 4, 10),   # Mahavir Jayanti
            datetime(2025, 4, 14),   # Dr. Ambedkar Jayanti
            datetime(2025, 4, 18),   # Good Friday
            datetime(2025, 5, 1),    # Maharashtra Day
            datetime(2025, 8, 15),   # Independence Day
            datetime(2025, 8, 27),   # Ganesh Chaturthi
            datetime(2025, 10, 2),   # Gandhi Jayanti / Dussehra
            datetime(2025, 10, 21),  # Diwali Laxmi Pujan (Muhurat)
            datetime(2025, 10, 22),  # Diwali Balipratipada
            datetime(2025, 11, 5),   # Guru Nanak Jayanti
            datetime(2025, 12, 25),  # Christmas
        }

        # Official NSE circular NSE/CD/71962 (Dec 2025) + 15-Jan election closure.
        self.trading_holidays_2026 = {
            datetime(2026, 1, 15),   # Maharashtra municipal elections
            datetime(2026, 1, 26),   # Republic Day
            datetime(2026, 3, 3),    # Holi
            datetime(2026, 3, 26),   # Shri Ram Navami
            datetime(2026, 3, 31),   # Shri Mahavir Jayanti
            datetime(2026, 4, 3),    # Good Friday
            datetime(2026, 4, 14),   # Dr. Ambedkar Jayanti
            datetime(2026, 5, 1),    # Maharashtra Day
            datetime(2026, 5, 28),   # Bakri Id
            datetime(2026, 6, 26),   # Muharram
            datetime(2026, 9, 14),   # Ganesh Chaturthi
            datetime(2026, 10, 2),   # Gandhi Jayanti
            datetime(2026, 10, 20),  # Dussehra
            datetime(2026, 11, 10),  # Diwali Balipratipada
            datetime(2026, 11, 24),  # Guru Nanak Jayanti
            datetime(2026, 12, 25),  # Christmas
        }

        # 2027 NSE Trading Holidays
        # PROVISIONAL fallback (nse_holidays.json overrides it). Only near-certain
        # dates: a date wrongly marked as a holiday is never fetched, while a
        # missing holiday only costs one wasted request.
        self.trading_holidays_2027 = {
            datetime(2027, 1, 26),   # Republic Day
            datetime(2027, 3, 26),   # Good Friday
            datetime(2027, 4, 14),   # Dr. Ambedkar Jayanti
            datetime(2027, 10, 29),  # Diwali (Laxmi Pujan)
        }

        # Combined holidays for all supported years
        self.trading_holidays = (self.trading_holidays_2025
                                 | self.trading_holidays_2026
                                 | self.trading_holidays_2027)
        self._holiday_calendar_years = {2025, 2026, 2027}

        # Editable list: nse_holidays.json (add next year there each December, no code change).
        try:
            import json as _json, os as _os
            _p = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), 'nse_holidays.json')
            if _os.path.exists(_p):
                with open(_p) as _f:
                    _h = _json.load(_f)
                for _y, _days in _h.items():
                    if not str(_y).isdigit():
                        continue
                    _yr = int(_y)
                    # the json is the source of truth for any year it lists
                    self.trading_holidays = {d for d in self.trading_holidays if d.year != _yr}
                    for _d in _days:
                        try:
                            self.trading_holidays.add(datetime.strptime(_d.strip(), '%Y-%m-%d'))
                        except ValueError:
                            logger.warning(f"nse_holidays.json: ignoring bad date {_d!r} (use YYYY-MM-DD)")
                    self._holiday_calendar_years.add(_yr)
        except Exception as _e:
            logger.warning(f"nse_holidays.json could not be read ({_e}) - using built-in holidays")
        self._warned_missing_holiday_years = set()

        # Weekends (Saturday=5, Sunday=6 are non-trading days)
        self.non_trading_weekdays = {5, 6}

    def get_stock_data(self, symbol, from_date=None, to_date=None):
        """
        Fetch historical stock data from NSE

        Args:
            symbol: Stock symbol (e.g., 'RELIANCE')
            from_date: Start date (datetime object or string 'DD-MM-YYYY')
            to_date: End date (datetime object or string 'DD-MM-YYYY')

        Returns:
            DataFrame with columns: date, close, traded_quantity, delivery_quantity
        """
        if to_date is None:
            to_date = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        if from_date is None:
            from_date = to_date - timedelta(days=365)

        # Convert to datetime objects if strings
        if isinstance(from_date, str):
            from_date = datetime.strptime(from_date, "%d-%m-%Y")
        if isinstance(to_date, str):
            to_date = datetime.strptime(to_date, "%d-%m-%Y")

        logger.info(f"Fetching data for {symbol} from {from_date.date()} to {to_date.date()}")

        # Get list of trading dates to fetch
        dates_to_fetch = self._get_trading_dates(from_date, to_date)
        logger.debug(f"_get_trading_dates() returned {len(dates_to_fetch)} dates")
        logger.debug(f"First date: {dates_to_fetch[0].date() if dates_to_fetch else 'None'}")
        logger.debug(f"Last date: {dates_to_fetch[-1].date() if dates_to_fetch else 'None'}")

        all_data = []

        for date in dates_to_fetch:
            logger.debug(f"Processing date: {date.date()}")
            try:
                # Fetch bhav copy for this date (with caching)
                bhav_df = self._get_or_fetch_bhavcopy(date)

                if not bhav_df.empty:
                    # Filter for the specific symbol
                    stock_data = bhav_df[bhav_df['SYMBOL'] == symbol]
                    if not stock_data.empty:
                        all_data.append(stock_data)

            except Exception as e:
                logger.debug(f"No data for {date.date()}: {str(e)}")
                continue

        if all_data:
            combined_df = pd.concat(all_data, ignore_index=True)

            # Standardize column names
            df_processed = pd.DataFrame({
                'date': pd.to_datetime(combined_df['DATE1']).dt.normalize(),
                'close': pd.to_numeric(combined_df['CLOSE_PRICE'], errors='coerce'),
                'high': pd.to_numeric(combined_df.get('HIGH_PRICE', combined_df.get('CLOSE_PRICE')), errors='coerce'),
                'low': pd.to_numeric(combined_df.get('LOW_PRICE', combined_df.get('CLOSE_PRICE')), errors='coerce'),
                'traded_quantity': pd.to_numeric(combined_df['TTL_TRD_QNTY'], errors='coerce'),
                'delivery_quantity': pd.to_numeric(combined_df['DELIV_QTY'], errors='coerce')
            })

            df_processed = df_processed.sort_values('date').reset_index(drop=True)
            logger.info(f"Successfully fetched {len(df_processed)} trading days for {symbol}")
            return df_processed
        else:
            logger.warning(f"No data found for {symbol}")
            return pd.DataFrame()

    def _get_or_fetch_bhavcopy(self, date):
        """Get bhav copy from cache or fetch if not cached.

        THREAD SAFETY: this runs under ThreadPoolExecutor(max_workers=4) from
        main._process_single_ticker. OrderedDict.move_to_end() and popitem()
        are not atomic — a reproducible KeyError shows up under concurrent
        access (measured: 1 failure per ~32,000 operations across 8 threads).
        The lock is only held around the dict operations, never across the
        network fetch, so concurrency is preserved where it matters.
        """
        date_key = date.strftime("%Y%m%d")

        with self._cache_lock:
            if date_key in self.cache:
                self.cache.move_to_end(date_key)
                return self.cache[date_key]
            if date_key in self._empty_dates:
                return pd.DataFrame()

        # Fetch OUTSIDE the lock — this is the slow part and must stay parallel.
        df = self._fetch_combined_bhavcopy(date)

        if df.empty:
            # Holiday, not yet published, or blocked: remember for THIS run so the other
            # ~1,000 tickers don't each re-request it. The next run tries again.
            with self._cache_lock:
                self._empty_dates.add(date_key)
        if not df.empty:
            with self._cache_lock:
                # Another thread may have inserted the same date while we were
                # fetching; setting it again is harmless and keeps LRU order.
                self.cache[date_key] = df
                while len(self.cache) > self._bhavcopy_cache_max:
                    self.cache.popitem(last=False)

        return df

    @property
    def session(self):
        """Per-thread requests.Session.

        A single Session shared across worker threads means a shared cookie
        jar and connection pool, which requests does not guarantee to be
        thread-safe. The three API fetchers already build their own sessions
        for exactly this reason; this makes the bhav-copy path consistent.
        """
        s = getattr(self._thread_local, 'session', None)
        if s is None:
            s = _make_session()
            self._thread_local.session = s
        return s

    def _fetch_combined_bhavcopy(self, date):
        """
        Fetch and combine bhav copy with delivery data for a specific date

        Returns DataFrame with columns: SYMBOL, DATE1, CLOSE, TOTTRDQTY, DELIVQTY
        """
        try:
            date_str = date.strftime("%d%m%Y")

            # Step 1: Fetch main bhav copy (price and volume data)
            bhav_url = f"{self.archives_url}/products/content/sec_bhavdata_full_{date_str}.csv"

            logger.debug(f"Fetching bhav copy for {date.date()}...")
            response = self.session.get(bhav_url, headers=self.headers, timeout=15)

            if response.status_code != 200:
                return pd.DataFrame()

            # Parse bhav copy CSV
            bhav_df = pd.read_csv(io.StringIO(response.text), skipinitialspace=True)

            # Normalize column names (remove extra spaces)
            bhav_df.columns = bhav_df.columns.str.strip()

            # Filter for EQ series only
            if 'SERIES' in bhav_df.columns:
                bhav_df = bhav_df[bhav_df['SERIES'] == 'EQ']

            # Step 2: Check if DELIV_QTY exists in bhav copy, else fetch from delivery file
            if 'DELIV_QTY' not in bhav_df.columns:
                delivery_url = f"{self.archives_url}/archives/equities/mto/MTO_{date_str}.DAT"

                time.sleep(0.2)  # Small delay between requests
                del_response = self.session.get(delivery_url, headers=self.headers, timeout=15)

                if del_response.status_code == 200:
                    # Parse delivery data
                    delivery_df = self._parse_delivery_file(del_response.text)

                    # Merge delivery data with bhav copy
                    bhav_df = bhav_df.merge(delivery_df, on='SYMBOL', how='left')
                else:
                    # No delivery data available, set to 0
                    bhav_df['DELIV_QTY'] = 0

            # The file's OWN trade date must match the date we asked for. On some
            # holidays NSE answers the URL with the previous session's file; stamping
            # it with the requested date created copied "phantom" bars (seen on
            # 15-Jan, 26-Mar, 28-May, 26-Jun, 14-Sep, 10-Nov-2026 and 25-Dec-2024).
            if 'DATE1' in bhav_df.columns and len(bhav_df):
                file_dates = pd.to_datetime(bhav_df['DATE1'].astype(str).str.strip(),
                                            format='%d-%b-%Y', errors='coerce').dropna().unique()
                if not len(file_dates):
                    # NSE changed the date format: fail SAFE (skip the day) rather than let
                    # copied holiday files back in. Fix the format string above.
                    logger.warning(f"{date.date()}: bhav copy DATE1 '{bhav_df['DATE1'].iloc[0]}' "
                                   f"not in the expected DD-Mon-YYYY format - day skipped")
                    return pd.DataFrame()
                if len(file_dates) and pd.Timestamp(date).normalize() not in set(pd.to_datetime(file_dates)):
                    logger.info(f"{date.date()}: NSE returned the file for "
                                f"{pd.Timestamp(file_dates[0]).date()} - treated as a holiday")
                    return pd.DataFrame()
            bhav_df['DATE1'] = date

            # Select and rename columns we need. (PREV_CLOSE is not restated on a
            # split ex-date - AJMERA 14-Jan-2026 - so splits come from corp_actions.py.)
            required_cols = {
                'SYMBOL': 'SYMBOL',
                'CLOSE_PRICE': 'CLOSE_PRICE',
                'HIGH_PRICE': 'HIGH_PRICE',
                'LOW_PRICE': 'LOW_PRICE',
                'TTL_TRD_QNTY': 'TTL_TRD_QNTY',
                'DELIV_QTY': 'DELIV_QTY',
                'DATE1': 'DATE1'
            }

            # Check which columns exist
            available_cols = {}
            for src, dst in required_cols.items():
                if src in bhav_df.columns:
                    available_cols[src] = dst

            result_df = bhav_df[list(available_cols.keys())].copy()
            result_df.columns = list(available_cols.values())

            # Fill missing DELIV_QTY with 0
            if 'DELIV_QTY' not in result_df.columns:
                result_df['DELIV_QTY'] = 0
            else:
                result_df['DELIV_QTY'] = result_df['DELIV_QTY'].fillna(0)

            logger.debug(f"✓ Fetched {len(result_df)} stocks for {date.date()}")
            return result_df

        except Exception as e:
            # This is a whole-day bhav-copy fetch failure (affects every ticker
            # for that date), not a per-symbol miss - worth surfacing above
            # debug level so a systematic NSE outage/format change is visible
            # in the default INFO-level log instead of silently producing a
            # day of missing data across the entire universe.
            logger.warning(f"Error fetching combined bhavcopy for {date.date()}: {str(e)}")
            return pd.DataFrame()

    def _parse_delivery_file(self, content):
        """
        Parse NSE delivery data file (.DAT format)

        Format: Each line is comma-separated with delivery quantities
        """
        lines = content.strip().split('\n')
        data = []

        for line in lines:
            try:
                # Split by comma
                parts = [p.strip() for p in line.split(',')]

                # Format varies, but typically:
                # Record Type, Symbol, Series, QtyTraded, DelivQty, DelivPer
                if len(parts) >= 5:
                    # Try different column positions
                    if parts[0].upper() == '20':  # Equity delivery record type
                        symbol = parts[1].upper()
                        # Delivery quantity is typically in column 4 or 6
                        try:
                            deliv_qty = float(parts[4]) if parts[4] else 0
                        except (ValueError, IndexError):
                            try:
                                deliv_qty = float(parts[6]) if len(parts) > 6 and parts[6] else 0
                            except (ValueError, IndexError):
                                deliv_qty = 0

                        data.append({'SYMBOL': symbol, 'DELIV_QTY': deliv_qty})

            except Exception:
                continue

        return pd.DataFrame(data)

    def _get_trading_dates(self, from_date, to_date):
        """
        Generate list of actual trading dates (excluding weekends and NSE holidays)
        """
        dates = []
        current_date = from_date

        # The holiday calendar is hand-maintained per calendar year (see
        # __init__). Silently treating an unlisted year as "no holidays"
        # would make every trading-day count/window past 2026 slightly
        # wrong without any indication why - warn once per missing year so
        # it's visible instead of a subtle off-by-a-few-days discrepancy.
        for year in range(from_date.year, to_date.year + 1):
            if year not in self._holiday_calendar_years and year not in self._warned_missing_holiday_years:
                self._warned_missing_holiday_years.add(year)
                logger.warning(
                    f"No NSE trading holiday calendar defined for {year} - "
                    f"trading date calculations for that year will not exclude holidays"
                )

        while current_date <= to_date:
            # Skip weekends (Saturday=5, Sunday=6)
            if current_date.weekday() not in self.non_trading_weekdays:
                # Skip NSE trading holidays (compare date objects without time)
                current_date_only = datetime(current_date.year, current_date.month, current_date.day)
                if current_date_only not in self.trading_holidays:
                    # Normalize to date-only — prevents time-of-day from
                    # polluting caching/deduplication when from_date is
                    # constructed via datetime.now()
                    dates.append(datetime(current_date.year, current_date.month, current_date.day))
            current_date += timedelta(days=1)

        return dates

    def fetch_nifty_data(self, from_date=None, to_date=None):
        """
        Fetch NIFTY 50 proxy data using NIFTYBEES ETF from bhav copy.
        NIFTYBEES tracks NIFTY 50 closely and is available in daily bhav copy data.

        Args:
            from_date: Start date (datetime or string 'DD-MM-YYYY')
            to_date: End date (datetime or string 'DD-MM-YYYY')

        Returns:
            DataFrame with date and close columns, or empty DataFrame on failure
        """
        logger.info("Fetching NIFTY 50 proxy (NIFTYBEES) data...")
        nifty_df = self.get_stock_data('NIFTYBEES', from_date=from_date, to_date=to_date)
        if not nifty_df.empty:
            # Keep only date and close for RS calculation
            nifty_df = nifty_df[['date', 'close']].copy()
            logger.info(f"NIFTY proxy (NIFTYBEES): {len(nifty_df)} days")
        else:
            logger.warning("Could not fetch NIFTYBEES data for NIFTY proxy")
        return nifty_df

    def fetch_52week_batch(self, tickers: List[str]) -> Dict[str, Dict]:
        """
        Fetch authoritative 52-week high/low data AND fundamental data from NSE quote API.

        Args:
            tickers: List of stock symbols

        Returns:
            Dict mapping ticker -> {52w_high, 52w_low, 52w_high_date, 52w_low_date,
                                     pe_ratio, sector_pe}
        """
        logger.info(f"Fetching 52-week + fundamental data from NSE quote API for {len(tickers)} tickers...")

        # Use a dedicated session (not self.session) to avoid cookie conflicts
        # when run in parallel - every API fetcher here builds its own session for the same
        # reason. Sharing self.session across ThreadPoolExecutor workers here
        # was a data race on the session's cookie jar.
        quote_session = _make_session()
        try:
            quote_session.get(self.base_url, headers=self.headers, timeout=10)
        except Exception as e:
            logger.warning(f"Could not establish NSE session for 52W fetch: {e}")
            return {}

        results = {}

        # Why-it-failed tally. Every per-symbol failure used to go to
        # logger.debug, which is off at the default INFO level — so a run where
        # all 1061 tickers failed printed "0/1061 succeeded" and nothing else,
        # with 1061 exceptions caught and discarded. The reason has to survive
        # to the summary line or there is no way to diagnose it.
        failures = Counter()

        def _fetch_single_quote(symbol):
            try:
                time.sleep(0.2)  # Rate limiting: 200ms between requests
                url = f"{self.base_url}/api/quote-equity?symbol={symbol}"
                response = quote_session.get(url, headers=self.headers, timeout=10)
                if response.status_code != 200:
                    failures[f"HTTP {response.status_code}"] += 1
                if response.status_code == 200:
                    data = response.json()
                    week_52 = data.get('priceInfo', {}).get('weekHighLow', {})
                    if week_52 and 'min' in week_52 and 'max' in week_52:
                        result = {
                            '52w_high': week_52['max'],
                            '52w_low': week_52['min'],
                            '52w_high_date': week_52.get('maxDate', ''),
                            '52w_low_date': week_52.get('minDate', ''),
                        }

                        # Extract PE ratio and related fundamentals from metadata
                        metadata = data.get('metadata', {})
                        result['pe_ratio'] = metadata.get('pdSymbolPe', None)
                        result['sector_pe'] = metadata.get('pdSectorPe', None)

                        # Try numeric conversion
                        for key in ['pe_ratio', 'sector_pe']:
                            if result[key] is not None:
                                try:
                                    result[key] = float(result[key])
                                except (ValueError, TypeError):
                                    result[key] = None

                        return symbol, result
                    failures['200 but no weekHighLow in payload'] += 1
                return symbol, None
            except Exception as e:
                failures[type(e).__name__] += 1
                logger.debug(f"Quote fetch failed for {symbol}: {e}")
                return symbol, None

        # Step 2: Threaded fetch with conservative concurrency
        with ThreadPoolExecutor(max_workers=5) as executor:
            futures = {executor.submit(_fetch_single_quote, t): t for t in tickers}
            for future in as_completed(futures):
                try:
                    symbol, data = future.result()
                    if data:
                        results[symbol] = data
                except Exception as e:
                    failures[f"future:{type(e).__name__}"] += 1

        self._log_fetch_outcome("Quote", len(results), len(tickers), failures)
        return results

    def fetch_52week_batch_yahoo(self, tickers: List[str]) -> Dict[str, Dict]:
        """
        Fetch 52-week high/low from Yahoo Finance chart API.
        Free, no auth required, works outside India.

        Uses: query1.finance.yahoo.com/v8/finance/chart/{SYM}.NS

        Args:
            tickers: List of stock symbols (NSE tickers without .NS suffix)

        Returns:
            Dict mapping ticker -> {52w_high, 52w_low, 52w_high_date, 52w_low_date}
            PE and sector_pe will be absent (Yahoo's PE fields require a crumb).
        """
        logger.info(f"Fetching 52-week high/low from Yahoo Finance for {len(tickers)} tickers...")

        yahoo_session = _make_session()
        yahoo_session.headers.update({
            'User-Agent': ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                           'AppleWebKit/537.36 (KHTML, like Gecko) '
                           'Chrome/131.0.0.0 Safari/537.36'),
        })

        results = {}
        failures = Counter()

        def _fetch_single_yahoo(symbol):
            try:
                time.sleep(0.15)  # Rate limiting
                url = (f"https://query1.finance.yahoo.com/v8/finance/chart/"
                       f"{symbol}.NS?range=1y&interval=1d")
                response = yahoo_session.get(url, timeout=10)
                if response.status_code != 200:
                    failures[f"HTTP {response.status_code}"] += 1
                    return symbol, None

                data = response.json()
                chart = data.get('chart', {}).get('result', [])
                if not chart:
                    failures['empty result'] += 1
                    return symbol, None

                meta = chart[0].get('meta', {})
                high = meta.get('fiftyTwoWeekHigh')
                low = meta.get('fiftyTwoWeekLow')

                if high is None or low is None:
                    failures['missing 52W fields'] += 1
                    return symbol, None

                # Yahoo timestamps are epoch seconds; convert to date string
                result = {
                    '52w_high': float(high),
                    '52w_low': float(low),
                    '52w_high_date': '',
                    '52w_low_date': '',
                }

                # Try to extract 52W date from the timestamp series
                try:
                    timestamps = chart[0].get('timestamp', [])
                    quotes = chart[0].get('indicators', {}).get('quote', [{}])[0]
                    highs = quotes.get('high', [])
                    lows = quotes.get('low', [])

                    if timestamps and highs:
                        # Find the index of 52W high and its timestamp
                        # Round to 2dp to match the float precision
                        high_rounded = round(float(high), 2)
                        low_rounded = round(float(low), 2)

                        for i, (t, h) in enumerate(zip(timestamps, highs)):
                            if h is not None and round(h, 2) == high_rounded:
                                from datetime import datetime
                                result['52w_high_date'] = datetime.fromtimestamp(
                                    t).strftime('%d-%b-%Y')
                                break

                        for i, (t, l) in enumerate(zip(timestamps, lows)):
                            if l is not None and round(l, 2) == low_rounded:
                                from datetime import datetime
                                result['52w_low_date'] = datetime.fromtimestamp(
                                    t).strftime('%d-%b-%Y')
                                break
                except Exception:
                    pass  # Date extraction is best-effort

                return symbol, result

            except Exception as e:
                failures[type(e).__name__] += 1
                return symbol, None

        with ThreadPoolExecutor(max_workers=5) as executor:
            futures = {executor.submit(_fetch_single_yahoo, t): t for t in tickers}
            for future in as_completed(futures):
                try:
                    symbol, data = future.result()
                    if data:
                        results[symbol] = data
                except Exception as e:
                    failures[f"future:{type(e).__name__}"] += 1

        self._log_fetch_outcome("Yahoo 52W", len(results), len(tickers), failures)
        return results

    @staticmethod
    def _log_fetch_outcome(label, n_ok, n_total, failures):
        """Report a batch fetch result, including WHY it failed.

        Logged at WARNING (not INFO) when nothing succeeded, so a total
        blackout cannot scroll past unnoticed in a long run.
        """
        msg = f"{label} data fetched: {n_ok}/{n_total} tickers succeeded"
        if failures:
            top = ', '.join(f"{c}x {r}" for r, c in failures.most_common(4))
            msg += f" | failures: {top}"
        if n_ok == 0 and n_total > 0:
            logger.warning(f"{msg}  <-- NOTHING succeeded; the dependent columns will be blank")
        elif n_ok < n_total * 0.5:
            logger.warning(msg)
        else:
            logger.info(msg)

    def get_stock_data_batch(self, symbols: List[str], from_date=None, to_date=None) -> Dict[str, pd.DataFrame]:
        """
        Fetch historical stock data for multiple symbols in batch mode (OPTIMIZED)
        This method fetches each date's bhav copy once and extracts all symbols from it

        Args:
            symbols: List of stock symbols (e.g., ['RELIANCE', 'TCS', 'INFY'])
            from_date: Start date (datetime object or string 'DD-MM-YYYY')
            to_date: End date (datetime object or string 'DD-MM-YYYY')

        Returns:
            Dictionary mapping symbol -> DataFrame with columns: date, close, traded_quantity, delivery_quantity
        """
        if to_date is None:
            to_date = datetime.now()
        if from_date is None:
            from_date = to_date - timedelta(days=365)

        # Convert to datetime objects if strings
        if isinstance(from_date, str):
            from_date = datetime.strptime(from_date, "%d-%m-%Y")
        if isinstance(to_date, str):
            to_date = datetime.strptime(to_date, "%d-%m-%Y")

        logger.info(f"Batch fetching data for {len(symbols)} symbols from {from_date.date()} to {to_date.date()}")

        # Get list of trading dates to fetch
        dates_to_fetch = self._get_trading_dates(from_date, to_date)
        logger.info(f"Need to fetch {len(dates_to_fetch)} trading days")

        # Initialize result dictionary
        result_data = {symbol: [] for symbol in symbols}

        # Fetch bhav copy for each date (these are already cached in self.cache)
        symbols_set = set(symbols)
        for idx, date in enumerate(dates_to_fetch, 1):
            if idx % 10 == 0 or idx == 1:
                logger.info(f"Fetching date {idx}/{len(dates_to_fetch)}: {date.date()}")

            date_key = date.strftime("%Y%m%d")
            was_cached = date_key in self.cache

            try:
                # Fetch bhav copy for this date (with caching)
                bhav_df = self._get_or_fetch_bhavcopy(date)

                if not bhav_df.empty:
                    # Group once per date instead of re-scanning the full
                    # bhav_df (all ~2000 NSE symbols) once per requested
                    # symbol - the old `bhav_df[bhav_df['SYMBOL'] == symbol]`
                    # loop was O(dates * symbols * rows_per_date), which
                    # dominated runtime for large ticker universes.
                    for symbol, stock_data in bhav_df[bhav_df['SYMBOL'].isin(symbols_set)].groupby('SYMBOL'):
                        result_data[symbol].append(stock_data)

                # Small delay to be nice to NSE servers (only when actually fetching,
                # i.e. this date wasn't already in the cache before this call)
                if not was_cached:
                    time.sleep(0.1)

            except Exception as e:
                logger.debug(f"No data for {date.date()}: {str(e)}")
                continue

        # Process results into DataFrames
        processed_results = {}
        for symbol in symbols:
            if result_data[symbol]:
                combined_df = pd.concat(result_data[symbol], ignore_index=True)

                # Standardize column names
                df_processed = pd.DataFrame({
                    'date': pd.to_datetime(combined_df['DATE1']).dt.normalize(),
                    'close': pd.to_numeric(combined_df['CLOSE_PRICE'], errors='coerce'),
                    'high': pd.to_numeric(combined_df.get('HIGH_PRICE', combined_df.get('CLOSE_PRICE')), errors='coerce'),
                    'low': pd.to_numeric(combined_df.get('LOW_PRICE', combined_df.get('CLOSE_PRICE')), errors='coerce'),
                    'traded_quantity': pd.to_numeric(combined_df['TTL_TRD_QNTY'], errors='coerce'),
                    'delivery_quantity': pd.to_numeric(combined_df['DELIV_QTY'], errors='coerce')
                })

                df_processed = df_processed.sort_values('date').reset_index(drop=True)
                processed_results[symbol] = df_processed
                logger.info(f"✓ {symbol}: {len(df_processed)} trading days")
            else:
                logger.warning(f"✗ {symbol}: No data found")
                processed_results[symbol] = pd.DataFrame()

        return processed_results

    # ══════════════════════════════════════════════════════════════════
    #  Index history (Nifty 500 etc.) — for VC Stage Analysis RS
    # ══════════════════════════════════════════════════════════════════

    _INDEX_URLS = (
        "https://nsearchives.nseindia.com/content/indices/ind_close_all_{d}.csv",
        "https://archives.nseindia.com/content/indices/ind_close_all_{d}.csv",
    )
    # Yahoo symbols for the fallback path
    _YAHOO_INDEX = {'Nifty 500': '^CRSLDX', 'Nifty 50': '^NSEI'}

    def _fetch_index_close_file(self, date):
        """One day's ind_close_all CSV -> DataFrame[index, close] (empty on miss)."""
        ds = date.strftime("%d%m%Y")
        for tmpl in self._INDEX_URLS:
            try:
                r = self.session.get(tmpl.format(d=ds), headers=self.headers, timeout=15)
                if r.status_code != 200 or not r.text.startswith('Index Name'):
                    continue
                f = pd.read_csv(io.StringIO(r.text))
                f.columns = f.columns.str.strip()
                if 'Index Date' in f.columns:     # same phantom-day guard as the bhav copy
                    fd = pd.to_datetime(f['Index Date'].astype(str).str.strip(),
                                        dayfirst=True, errors='coerce').dropna()
                    if len(fd) and pd.Timestamp(date).normalize() not in set(fd.dt.normalize()):
                        logger.info(f"Index file for {date:%d-%b-%Y} carries {fd.iloc[0]:%d-%b-%Y} "
                                    f"(holiday copy) - skipped")
                        return pd.DataFrame()
                out = pd.DataFrame({
                    'index': f['Index Name'].astype(str).str.strip(),
                    'close': pd.to_numeric(f['Closing Index Value'], errors='coerce'),
                })
                out['date'] = pd.Timestamp(date).normalize()
                return out.dropna(subset=['close'])
            except Exception as e:
                logger.debug(f"index file {ds} via {tmpl[:30]}: {e}")
        return pd.DataFrame()

    def fetch_index_history(self, index_name='Nifty 500', from_date=None, to_date=None,
                            cache_file='data_cache/index_closes.csv', max_workers=4):
        """Daily closes for an NSE index, from NSE's daily `ind_close_all` file.

        ALL indices in each day's file are stored in `cache_file` (long format:
        date,index,close), so later runs only download new days and sector
        indices are available for free. First backfill is ~500 small files.

        Falls back to Yahoo (^CRSLDX for Nifty 500) when NSE returns nothing.
        Returns DataFrame[date, close] (empty on total failure).
        """
        import os
        to_date = to_date or datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        from_date = from_date or (to_date - timedelta(days=730))

        cached = pd.DataFrame(columns=['date', 'index', 'close'])
        if os.path.exists(cache_file):
            try:
                cached = pd.read_csv(cache_file, parse_dates=['date'])
            except Exception as e:
                logger.warning(f"Index cache unreadable ({e}) — rebuilding")

        have = set(pd.to_datetime(cached['date']).dt.normalize()) if len(cached) else set()
        want = [d for d in self._get_trading_dates(from_date, to_date) if pd.Timestamp(d) not in have]
        if want:
            logger.info(f"Index history: fetching {len(want)} day(s) of ind_close_all")
            frames = []
            with ThreadPoolExecutor(max_workers=max_workers) as ex:
                for f in ex.map(self._fetch_index_close_file, want):
                    if f is not None and not f.empty:
                        frames.append(f)
            if frames:
                cached = pd.concat(([cached] if len(cached) else []) + frames, ignore_index=True)
                cached['date'] = pd.to_datetime(cached['date']).dt.normalize()
                cached = cached.drop_duplicates(['date', 'index'], keep='last').sort_values(['date', 'index'])
                try:
                    os.makedirs(os.path.dirname(cache_file) or '.', exist_ok=True)
                    tmp = cache_file + '.tmp'
                    cached.to_csv(tmp, index=False)
                    os.replace(tmp, cache_file)
                except Exception as e:
                    logger.warning(f"Could not write index cache: {e}")
            logger.info(f"Index history: {len(frames)}/{len(want)} new day(s) retrieved")
            got = {pd.Timestamp(f['date'].iloc[0]).normalize() for f in frames}
            miss = [d for d in want if pd.Timestamp(d) not in got]
            if miss:
                logger.info("Index history: no file from NSE for " + ", ".join(
                    f"{d:%d-%b-%Y}" for d in miss[:12]) + (" ..." if len(miss) > 12 else "")
                    + " - an unlisted holiday or not published yet; these are asked for again next "
                      "run (add real holidays to nse_holidays.json to stop that).")

        out = pd.DataFrame()
        if len(cached):
            m = cached[cached['index'].str.lower() == index_name.lower()]
            m = m[(m['date'] >= pd.Timestamp(from_date)) & (m['date'] <= pd.Timestamp(to_date))]
            out = m[['date', 'close']].sort_values('date').reset_index(drop=True)

        # Need ~65 weeks for 30W SMA + 30W RS + slope; fall back if short
        if len(out) < 320:
            y = self._fetch_index_yahoo(index_name, from_date, to_date)
            if len(y) > len(out):
                logger.info(f"{index_name}: using Yahoo fallback ({len(y)} days; NSE gave {len(out)})")
                out = y
        if out.empty:
            logger.error(f"{index_name} history unavailable from NSE and Yahoo — "
                         f"RS vs {index_name} will be N/A")
        return out

    def _fetch_index_yahoo(self, index_name, from_date, to_date):
        sym = self._YAHOO_INDEX.get(index_name)
        if not sym:
            return pd.DataFrame()
        try:
            s = _make_session()
            s.headers.update({'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                                            'AppleWebKit/537.36 Chrome/131.0 Safari/537.36'})
            p1, p2 = int(pd.Timestamp(from_date).timestamp()), int(pd.Timestamp(to_date).timestamp()) + 86400
            url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(sym)}"
                   f"?period1={p1}&period2={p2}&interval=1d")
            r = s.get(url, timeout=15)
            if r.status_code != 200:
                return pd.DataFrame()
            res = r.json()['chart']['result'][0]
            closes = res['indicators']['quote'][0]['close']
            df = pd.DataFrame({
                # Yahoo stamps Indian bars at 09:15 IST; convert before normalising
                'date': pd.to_datetime(res['timestamp'], unit='s', utc=True)
                          .tz_convert('Asia/Kolkata').tz_localize(None).normalize(),
                'close': pd.to_numeric(closes, errors='coerce'),
            }).dropna()
            return df.drop_duplicates('date', keep='last').reset_index(drop=True)
        except Exception as e:
            logger.debug(f"Yahoo {sym}: {e}")
            return pd.DataFrame()
