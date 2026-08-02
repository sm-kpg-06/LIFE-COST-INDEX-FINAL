"""
scraper.py — Live Data Fetcher for LifeCostIQ
==============================================
Fetches real-time cost-of-living statistics for Indian cities
and caches them in the local SQLite database.

Called automatically by app.py on startup (if data is stale/missing)
and via the /api/data/refresh endpoint for manual refresh.
"""

import sqlite3
import requests
from bs4 import BeautifulSoup
import re
import time
import logging
from datetime import datetime, timedelta

logger = logging.getLogger("scraper")

DB_NAME = "cost_of_living.db"

# ─── All Indian cities listed on the source dataset ────────────────────────
# Each entry: (Display Name, URL Slug)
INDIAN_CITIES = [
    ("Ahmedabad",            "Ahmedabad"),
    ("Bangalore",            "Bangalore"),
    ("Bhopal",               "Bhopal"),
    ("Bhubaneswar",          "Bhubaneswar"),
    ("Chandigarh",           "Chandigarh"),
    ("Chennai",              "Chennai"),
    ("Coimbatore",           "Coimbatore"),
    ("Dehradun",             "Dehradun"),
    ("Delhi",                "Delhi"),
    ("Gurgaon",              "Gurgaon"),
    ("Guwahati",             "Guwahati"),
    ("Hyderabad",            "Hyderabad"),
    ("Indore",               "Indore"),
    ("Jaipur",               "Jaipur"),
    ("Kochi",                "Kochi"),
    ("Kolkata",              "Kolkata"),
    ("Lucknow",              "Lucknow-Lakhnau"),
    ("Mumbai",               "Mumbai"),
    ("Navi Mumbai",          "Navi-Mumbai"),
    ("Noida",                "Noida"),
    ("Patna",                "Patna"),
    ("Pune",                 "Pune"),
    ("Rajkot",               "Rajkot"),
    ("Surat",                "Surat"),
    ("Thane",                "Thane"),
    ("Thiruvananthapuram",   "Thiruvananthapuram"),
    ("Vadodara",             "Vadodara"),
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

BASE_URL = "https://www.numbeo.com/cost-of-living/in/{city}"

LABEL_MAP = {
    "Meal, Inexpensive Restaurant":                              "restaurant_inexpensive",
    "Meal for 2 People, Mid-range Restaurant, Three-course":    "restaurant_mid_range",
    "McMeal at McDonalds (or Equivalent Combo Meal)":           "mcmeal",
    "Cappuccino (regular)":                                     "cappuccino",
    "Domestic Beer (0.5 liter draught)":                        "beer_domestic",
    "Imported Beer (0.33 liter bottle)":                        "beer_imported",
    "Water (0.33 liter bottle) in Restaurants":                 "water_restaurant",
    "Milk (regular), (1 liter)":                                "milk_1l",
    "Loaf of Fresh White Bread (500g)":                         "bread_500g",
    "White Rice (1 kg)":                                        "rice_1kg",
    "Eggs (regular) (12)":                                      "eggs_12",
    "Local Cheese (1 kg)":                                      "cheese_1kg",
    "Chicken Fillets (1 kg)":                                   "chicken_1kg",
    "Beef Round (1 kg) (or Equivalent Back Leg Red Meat)":      "meat_1kg",
    "Apples (1 kg)":                                            "apples_1kg",
    "Banana (1 kg)":                                            "banana_1kg",
    "Oranges (1 kg)":                                           "oranges_1kg",
    "Tomato (1 kg)":                                            "tomato_1kg",
    "Potato (1 kg)":                                            "potato_1kg",
    "Onion (1 kg)":                                             "onion_1kg",
    "Lettuce (1 head)":                                         "lettuce_head",
    "Water (1.5 liter bottle)":                                 "water_1_5l",
    "Bottle of Wine (Mid-Range)":                               "wine_bottle",
    "Domestic Beer (0.5 liter bottle)":                         "beer_local_0_5l",
    "Pack of Cigarettes (Marlboro)":                            "cigarettes_20",
    "Monthly Pass (Regular Price)":                             "transport_pass",
    "Taxi 1km (Normal Tariff)":                                 "taxi_1km",
    "Taxi Start (Normal Tariff)":                               "taxi_start",
    "Gasoline (1 liter)":                                       "fuel_1l",
    "Volkswagen Golf 1.4 90 KW Trendline (Or Equivalent New Car)":   "vw_golf_new",
    "Toyota Corolla Sedan 1.6l 97kW Comfort (Or Equivalent New Car)": "toyota_corolla_new",
    "Basic (Electricity, Heating, Cooling, Water, Garbage) for 85m2 Apartment": "utilities_basic",
    "Mobile Phone Monthly Plan with Calls and 10GB+ Data":      "mobile_tariff",
    "Internet (60 Mbps or More, Unlimited Data, Cable/ADSL)":   "internet_broadband",
    "Fitness Club, Monthly Fee for 1 Adult":                    "fitness_club",
    "Tennis Court Rent (1 Hour on Weekend)":                    "tennis_court",
    "Cinema, International Release, 1 Seat":                    "cinema_ticket",
    "1 Pair of Jeans (Levis 501 Or Similar)":                   "jeans_levis",
    "1 Summer Dress in a Chain Store (Zara, H&M, ...)":         "dress_summer",
    "1 Pair of Nike Running Shoes (Mid-Range)":                 "running_shoes_mid",
    "1 Pair of Men Leather Business Shoes":                     "business_shoes",
    "Apartment (1 bedroom) in City Centre":                     "rent_1bed_centre",
    "Apartment (1 bedroom) Outside of Centre":                  "rent_1bed_outside",
    "Apartment (3 bedrooms) in City Centre":                    "rent_3bed_centre",
    "Apartment (3 bedrooms) Outside of Centre":                 "rent_3bed_outside",
    "Price per Square Meter to Buy Apartment in City Centre":   "price_sqm_centre",
    "Price per Square Meter to Buy Apartment Outside of Centre":"price_sqm_outside",
    "Average Monthly Net Salary (After Tax)":                   "avg_net_salary",
    "Mortgage Interest Rate in Percentages (%), Yearly, for 20 Years Fixed-Rate": "mortgage_interest",
    "Preschool (or Kindergarten), Full Day, Private, Monthly for 1 Child": "preschool_monthly",
    "International Primary School, Yearly for 1 Child":         "intl_primary_annual",
}

ALL_COLUMNS = list(set(LABEL_MAP.values()))


def ensure_schema(conn):
    """Create cities_cost table if it does not exist."""
    cols_def = ",\n".join([f"    {col} REAL" for col in ALL_COLUMNS])
    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS cities_cost (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            name          TEXT UNIQUE NOT NULL,
            {cols_def},
            scraped_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()


def is_data_stale(city_name: str, max_age_hours: int = 24) -> bool:
    """Return True if city data is missing or older than max_age_hours."""
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute(
        "SELECT scraped_at FROM cities_cost WHERE name = ?", (city_name,)
    )
    row = cursor.fetchone()
    conn.close()

    if row is None:
        return True  # no data at all

    try:
        scraped = datetime.fromisoformat(str(row["scraped_at"]))
        return datetime.now() - scraped > timedelta(hours=max_age_hours)
    except Exception:
        return True


def parse_price(text: str):
    text = text.replace(",", "").strip()
    m = re.search(r"[\d]+\.?\d*", text)
    return float(m.group()) if m else None


def scrape_city(city_name: str, city_slug: str) -> dict:
    """Fetch and parse cost metrics for a single city. Returns {col: value} dict."""
    url = BASE_URL.format(city=city_slug)
    logger.info(f"Fetching live data for {city_name} (slug={city_slug}) ...")

    try:
        resp = requests.get(url, headers=HEADERS, timeout=20)
        if resp.status_code != 200:
            logger.warning(f"HTTP {resp.status_code} for {city_name}")
            return {}
    except Exception as exc:
        logger.error(f"Network error for {city_name}: {exc}")
        return {}

    soup = BeautifulSoup(resp.text, "html.parser")
    raw = {}
    for row in soup.select("table.data_wide_table tr"):
        cols = row.find_all("td")
        if len(cols) >= 2:
            label = cols[0].get_text(strip=True)
            price = parse_price(cols[1].get_text(strip=True))
            if price is not None:
                raw[label] = price

    mapped = {}
    for label, col in LABEL_MAP.items():
        if label in raw:
            mapped[col] = raw[label]

    logger.info(f"  -> {len(mapped)} metrics parsed for {city_name}")
    return mapped


def upsert_city(conn, city_name: str, data: dict):
    """Insert or replace a city row in cities_cost."""
    if not data:
        return
    cols = ["name", "scraped_at"] + list(data.keys())
    vals = [city_name, datetime.now().isoformat()] + list(data.values())
    ph = ", ".join(["?"] * len(cols))
    conn.execute(
        f"INSERT OR REPLACE INTO cities_cost ({', '.join(cols)}) VALUES ({ph})",
        vals
    )
    conn.commit()


def refresh_all(force: bool = False) -> dict:
    """
    Refresh city data from the live source for all 27 Indian cities.
    If force=False, only re-scrapes cities whose data is stale (>24h old).
    Returns a summary dict.
    """
    conn = sqlite3.connect(DB_NAME)
    ensure_schema(conn)
    conn.close()

    results = {"refreshed": [], "skipped": [], "failed": []}

    for city_name, city_slug in INDIAN_CITIES:
        if not force and not is_data_stale(city_name):
            logger.info(f"  {city_name}: data fresh, skipping.")
            results["skipped"].append(city_name)
            continue

        data = scrape_city(city_name, city_slug)
        if data:
            conn = sqlite3.connect(DB_NAME)
            upsert_city(conn, city_name, data)
            conn.close()
            results["refreshed"].append(city_name)
        else:
            results["failed"].append(city_name)

        time.sleep(1.2)   # polite crawl delay

    return results


def ensure_data_exists():
    """
    Called on app startup. Checks if any city data exists;
    if not, triggers a full refresh from the live source.
    """
    conn = sqlite3.connect(DB_NAME)
    ensure_schema(conn)
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) as cnt FROM cities_cost")
    count = cursor.fetchone()[0]
    conn.close()

    if count == 0:
        logger.info("No city data found — triggering initial data fetch...")
        refresh_all(force=True)
    else:
        logger.info(f"City data present ({count} records). Checking for stale entries...")
        refresh_all(force=False)
