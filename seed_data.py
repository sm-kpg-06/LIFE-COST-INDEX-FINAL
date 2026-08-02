import sqlite3
import json
from datetime import datetime

DB_NAME = "cost_of_living.db"

# State map for 294 Indian cities
STATE_MAP = {
    "Andhra Pradesh": [
        "anantapur", "bhimavaram", "chittoor", "dharmavaram", "eluru", "guntur", 
        "kadapa", "kakinada", "kurnool", "machilipatnam", "nandyal", "nellore", 
        "ongole", "rajahmundry", "tadepalligudem", "tadpatri", "tenali", 
        "tirupati", "vijayawada", "visakhapatnam", "vizianagaram"
    ],
    "Arunachal Pradesh": ["itanagar"],
    "Assam": ["dibrugarh", "guwahati", "silchar", "tezpur", "tinsukia"],
    "Bihar": [
        "arrah", "begusarai", "biharsharif", "chapra", "darbhanga", "gaya", 
        "motihari", "munger", "muzaffarpur", "patna", "purnia", "saharsa", "siwan",
        "bhagalpur", "katihar"
    ],
    "Chandigarh": ["chandigarh"],
    "Chhattisgarh": ["bhilai", "bilaspur", "durg", "jagdalpur", "korba", "raipur", "rajnandgaon"],
    "Dadra & Nagar Haveli and Daman & Diu": ["daman", "silvassa"],
    "Delhi": ["newdelhi", "nangloijat", "delhi"],
    "Goa": ["panaji", "margao", "vasco da gama"],
    "Gujarat": [
        "ahmedabad", "anand", "bharuch", "bhavnagar", "bhuj", "gandhidham", 
        "gandhinagar", "jamnagar", "junagadh", "morbi", "nadiad", "navsari", 
        "rajkot", "surat", "surendranagar", "vadodara", "valsad", "vapi"
    ],
    "Haryana": [
        "ambala", "bhiwani", "faridabad", "gurgaon", "hisar", "karnal", 
        "panchkula", "panipat", "rohtak", "sonipat", "yamunanagar", "sirsa"
    ],
    "Himachal Pradesh": ["shimla", "dharmashala", "manali"],
    "Jammu & Kashmir": ["jammu", "srinagar"],
    "Jharkhand": ["bokaro", "deoghar", "dhanbad", "giridih", "hazaribagh", "jamshedpur", "ranchi"],
    "Karnataka": [
        "bangalore", "belgaum", "bellary", "bidar", "bijapur", "davangere", 
        "hassan", "hosapete", "hubli", "kalaburagi", "kolar", "mangalore", 
        "mysore", "raichur", "shimoga", "tumakuru", "udupi", "gulbarga"
    ],
    "Kerala": [
        "alappuzha", "kannur", "kochi", "kollam", "kottayam", "kozhikode", 
        "malappuram", "palakkad", "thiruvananthapuram", "thrissur"
    ],
    "Ladakh": ["leh"],
    "Lakshadweep": ["kavaratti"],
    "Madhya Pradesh": [
        "bhopal", "dewas", "guna", "gwalior", "indore", "jabalpur", "khandwa", 
        "ratlam", "rewa", "sagar", "satna", "txt", "txt2", "shivpuri", "ujjain", "burhanpur"
    ],
    "Maharashtra": [
        "ahmednagar", "akola", "amravati", "aurangabad", "bhiwandi", "bhusawal", 
        "chandrapur", "dhule", "ichalkaranji", "jalgaon", "jalna", "kalyandombivli", 
        "kolhapur", "latur", "malegaon", "mirabhayandar", "mumbai", "nagpur", 
        "nanded", "nashik", "navimumbai", "panvel", "parbhani", "pimprichinchwad", 
        "pune", "sangli", "satara", "solapur", "thane", "ulhasnagar", "vasaivirar", 
        "wardha", "yavatmal"
    ],
    "Manipur": ["imphal"],
    "Meghalaya": ["shillong", "tura"],
    "Mizoram": ["aizawl"],
    "Nagaland": ["kohima"],
    "Odisha": ["berhampur", "bhubaneswar", "cuttack", "gopalpur", "puri", "rourkela", "sambalpur"],
    "Puducherry": ["ozhukarai", "pondicherry", "puducherry"],
    "Punjab": ["amritsar", "bathinda", "hoshiarpur", "jalandhar", "ludhiana", "patiala"],
    "Rajasthan": [
        "ajmer", "alwar", "bharatpur", "bhilwara", "bikaner", "jaipur", 
        "jodhpur", "kota", "pali", "sriganganagar", "sikar", "udaipur",
        "jhunjhunu"
    ],
    "Sikkim": ["gangtok"],
    "Tamil Nadu": [
        "ambattur", "avadi", "chennai", "coimbatore", "cuddalore", "dindigul", 
        "erode", "hosur", "kanchipuram", "karur", "kumbakonam", "madurai", 
        "nagercoil", "pallavaram", "pollachi", "salem", "thanjavur", "thoothukudi", 
        "tiruchirappalli", "tirunelveli", "tiruppur", "tuticorin", "vellore"
    ],
    "Telangana": ["adilabad", "hyderabad", "karimnagar", "khammam", "nizamabad", "ramagundam", "secunderabad", "warangal"],
    "Tripura": ["agartala"],
    "Uttar Pradesh": [
        "agra", "aligarh", "ayodhya", "bahraich", "ballia", "bareilly", 
        "bulandshahr", "etawah", "farrukhabad", "fatehpur", "firozabad", 
        "ghaziabad", "ghazipur", "gorakhpur", "hapur", "jhansi", "kanpur", 
        "loni", "lucknow", "mathura", "mau", "meerut", "mirzapur", "moradabad", 
        "muzaffarnagar", "noida", "orai", "raebareli", "rampur", "saharanpur", 
        "sambhal", "shahjahanpur", "sitapur", "unnao", "varanasi"
    ],
    "Uttarakhand": [
        "dehradun", "haldwani", "haridwar", "kashipur", "roorkee"
    ],
    "West Bengal": [
        "baharampur", "bally", "baranagar", "barasat", "barddhaman", "bhatpara", 
        "coochbehar", "durgapur", "haldia", "howrah", "kamarhati", 
        "kharagpur", "kolkata", "maheshtala", "malda", "naihati", "panihati", 
        "raiganj", "serampore", "siliguri", "southdumdum", "uluberia", "asansol"
    ]
}

def get_state(city_key):
    for state, cities in STATE_MAP.items():
        if city_key in cities:
            return state
    return "Other"

def init_db():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("DROP TABLE IF EXISTS cities_cost")
    cursor.execute("""
        CREATE TABLE cities_cost (
            id                    INTEGER PRIMARY KEY AUTOINCREMENT,
            name                  TEXT NOT NULL,
            state                 TEXT NOT NULL,
            tier                  INTEGER DEFAULT 2,
            restaurant_inexpensive REAL,
            restaurant_mid_range  REAL,
            mcmeal                REAL,
            cappuccino            REAL,
            beer_domestic         REAL,
            beer_imported         REAL,
            water_restaurant      REAL,
            milk_1l               REAL,
            bread_500g            REAL,
            rice_1kg              REAL,
            eggs_12               REAL,
            cheese_1kg            REAL,
            chicken_1kg           REAL,
            meat_1kg              REAL,
            apples_1kg            REAL,
            banana_1kg            REAL,
            oranges_1kg           REAL,
            tomato_1kg            REAL,
            potato_1kg            REAL,
            onion_1kg             REAL,
            lettuce_head          REAL,
            water_1_5l            REAL,
            wine_bottle           REAL,
            beer_local_0_5l       REAL,
            cigarettes_20         REAL,
            transport_pass        REAL,
            taxi_1km              REAL,
            taxi_start            REAL,
            fuel_1l               REAL,
            vw_golf_new           REAL,
            toyota_corolla_new    REAL,
            utilities_basic       REAL,
            mobile_tariff         REAL,
            internet_broadband    REAL,
            fitness_club          REAL,
            tennis_court          REAL,
            cinema_ticket         REAL,
            jeans_levis           REAL,
            dress_summer          REAL,
            running_shoes_mid     REAL,
            business_shoes        REAL,
            rent_1bed_centre      REAL,
            rent_1bed_outside     REAL,
            rent_3bed_centre      REAL,
            rent_3bed_outside     REAL,
            price_sqm_centre      REAL,
            price_sqm_outside     REAL,
            avg_net_salary        REAL,
            mortgage_interest     REAL,
            preschool_monthly     REAL,
            intl_primary_annual   REAL,
            groceries_monthly     REAL,
            scraped_at            TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(name, state)
        )
    """)
    conn.commit()

    # Load JS dumped JSON
    with open('/Users/karpagamshan/.gemini/antigravity-ide/brain/d8904dd7-0370-41fc-9630-b24405e61a31/scratch/city_details.json') as f:
        city_details = json.load(f)

    inserted = 0
    now = datetime.now().isoformat()

    for key, city in city_details.items():
        name = city.get("name", key.capitalize())
        city_key_normalized = key.lower().replace(" ", "").replace("-", "")
        state = get_state(city_key_normalized)

        # Decide tier
        rent_inside = city.get("rentInside", 10000)
        rent_outside = city.get("rentOutside", 6000)
        
        if name.lower() in ["mumbai", "delhi", "bangalore", "chennai", "hyderabad", "pune", "kolkata", "ahmedabad", "gurgaon", "noida"]:
            tier = 1
        elif rent_inside > 15000:
            tier = 2
        else:
            tier = 3

        food_obj = city.get("food", {})
        restaurant = food_obj.get("restaurant", 200)
        coffee = food_obj.get("coffee", 80)
        milk = food_obj.get("milk", 60)
        bread = food_obj.get("bread", 40)
        rice = food_obj.get("rice", 60)
        eggs = food_obj.get("eggs", 80)
        chicken = food_obj.get("chicken", 220)
        water = food_obj.get("water", 20)
        veg = food_obj.get("veg", 150)
        fruit = food_obj.get("fruit", 200)

        # Map to columns
        vals = {
            "name": name,
            "state": state,
            "tier": tier,
            "restaurant_inexpensive": restaurant,
            "restaurant_mid_range": restaurant * 4,
            "mcmeal": round(restaurant * 1.2),
            "cappuccino": coffee,
            "beer_domestic": 120,
            "beer_imported": 220,
            "water_restaurant": water,
            "milk_1l": milk,
            "bread_500g": bread,
            "rice_1kg": rice,
            "eggs_12": eggs,
            "cheese_1kg": veg * 2,
            "chicken_1kg": chicken,
            "meat_1kg": chicken * 1.5,
            "apples_1kg": fruit * 0.5,
            "banana_1kg": fruit * 0.2,
            "oranges_1kg": fruit * 0.4,
            "tomato_1kg": veg * 0.2,
            "potato_1kg": veg * 0.15,
            "onion_1kg": veg * 0.15,
            "lettuce_head": veg * 0.2,
            "water_1_5l": water,
            "wine_bottle": 700,
            "beer_local_0_5l": 110,
            "cigarettes_20": 250,
            "transport_pass": city.get("transportPublic", 500),
            "taxi_1km": round(city.get("transportPrivate", 3000) / 100),
            "taxi_start": 50,
            "fuel_1l": 104,
            "vw_golf_new": 1500000,
            "toyota_corolla_new": 1600000,
            "utilities_basic": city.get("utilities", 2500),
            "mobile_tariff": 300,
            "internet_broadband": 0,  # Sum is calculated with broadband in app.py
            "fitness_club": city.get("entertainment", 1500),
            "tennis_court": round(city.get("entertainment", 1500) * 0.8),
            "cinema_ticket": round(city.get("entertainment", 1500) * 0.2),
            "jeans_levis": 2500,
            "dress_summer": 1800,
            "running_shoes_mid": 3500,
            "business_shoes": 3000,
            "rent_1bed_centre": rent_inside,
            "rent_1bed_outside": rent_outside,
            "rent_3bed_centre": rent_inside * 2.4,
            "rent_3bed_outside": rent_outside * 2.4,
            "price_sqm_centre": 100000,
            "price_sqm_outside": 60000,
            "avg_net_salary": 35000,
            "mortgage_interest": 8.5,
            "preschool_monthly": city.get("education", 4000),
            "intl_primary_annual": city.get("education", 4000) * 12,
            "groceries_monthly": milk * 15 + bread * 10 + rice * 5 + eggs * 2 + chicken * 2 + water * 10,
            "scraped_at": now
        }

        cols = list(vals.keys())
        ph = ", ".join(["?"] * len(cols))
        try:
            cursor.execute(
                f"INSERT INTO cities_cost ({', '.join(cols)}) VALUES ({ph})",
                list(vals.values())
            )
            inserted += 1
        except Exception as e:
            print(f"Error inserting {name}: {e}")

    conn.commit()
    conn.close()
    print(f"Successfully seeded {inserted} cities into database.")

if __name__ == "__main__":
    init_db()
