from fastapi import FastAPI, HTTPException, Body, Query
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Optional
import sqlite3
import os
import json
import threading
import logging
import scraper
import requests
from dotenv import load_dotenv

load_dotenv()

# ─── Built-in Groq API key (works for all users out of the box) ─────────────
GROQ_API_KEY_BUILTIN = os.environ.get("GROQ_API_KEY", "")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("app")

# ─── Background data refresh status ────────────────────────────────────────
_refresh_status = {"state": "idle", "last_run": None, "result": None}

app = FastAPI(title="LifeCostIQ - Financial Intelligence Platform")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DB_NAME = "cost_of_living.db"

class RegisterModel(BaseModel):
    name: str
    email: str
    password: str
    age: int
    gender: str
    city: str
    familySize: int
    earningMembers: int
    kids: int
    kidsEducation: List[str]
    income: float
    earningSalaries: Optional[List[float]] = None
    preferences: dict

class LoginModel(BaseModel):
    email: str
    password: str

class ExpenseModel(BaseModel):
    user_id: int
    date: str
    category: str
    amount: float

class EmiModel(BaseModel):
    user_id: int
    type: str
    principal: float
    rate: float
    tenure: int
    monthlyEMI: float

class ChatModel(BaseModel):
    message: str
    user_id: int
    api_key: Optional[str] = None

def get_db_connection():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn

def init_app_tables():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    # Create users table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            age INTEGER,
            gender TEXT,
            city TEXT,
            family_size INTEGER DEFAULT 2,
            earning_members INTEGER DEFAULT 1,
            kids INTEGER DEFAULT 0,
            kids_education TEXT,
            income REAL DEFAULT 0,
            earning_salaries TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    try:
        cursor.execute("ALTER TABLE users ADD COLUMN earning_salaries TEXT")
    except sqlite3.OperationalError:
        pass
    
    # Create expenses table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            category TEXT NOT NULL,
            amount REAL NOT NULL,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        )
    """)
    
    # Create emis table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS emis (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            type TEXT NOT NULL,
            principal REAL NOT NULL,
            rate REAL NOT NULL,
            tenure INTEGER NOT NULL,
            monthlyEMI REAL NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        )
    """)
    
    # Create user_preferences table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS user_preferences (
            user_id INTEGER PRIMARY KEY,
            food TEXT DEFAULT 'medium',
            transport TEXT DEFAULT 'mixed',
            housing TEXT DEFAULT 'outside',
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        )
    """)
    
    conn.commit()
    conn.close()

# Initialize tables on startup
init_app_tables()

def _background_refresh(force: bool = False):
    """Ensure database has the static dataset; seed if empty or forced."""
    import time
    global _refresh_status
    _refresh_status["state"] = "running"
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT COUNT(*) FROM cities_cost")
            count = cursor.fetchone()[0]
        except Exception:
            count = 0
        conn.close()

        if count == 0 or force:
            logger.info("Database empty or force refresh requested — seeding 294 cities from static dataset.")
            import seed_data
            seed_data.init_db()
            result = {"note": "Static dataset seeded successfully (294 cities)"}
        else:
            result = {"note": "Static dataset already present"}

        _refresh_status["state"] = "done"
        _refresh_status["result"] = result
        _refresh_status["last_run"] = time.strftime("%Y-%m-%d %H:%M:%S")
        logger.info(f"[database] Data check complete: {result}")
    except Exception as exc:
        _refresh_status["state"] = "error"
        _refresh_status["result"] = str(exc)
        logger.error(f"[database] Seeding/check failed: {exc}")

# Start background data sync immediately
threading.Thread(target=_background_refresh, daemon=True).start()
logger.info("[startup] Live data sync started in background thread.")

@app.get("/")
def get_index():
    if not os.path.exists("index.html"):
        return HTMLResponse("<h1>index.html not found.</h1>", status_code=404)
    return FileResponse("index.html")

@app.post("/api/data/refresh")
def force_refresh_data(data: dict = Body(default={})):
    """
    Force a live data fetch for all cities.
    Called by the UI 'Refresh Live Data' button.
    Runs in background — use /api/data/status to poll progress.
    """
    global _refresh_status
    if _refresh_status["state"] == "running":
        return {"message": "Refresh already in progress", "status": _refresh_status}
    _refresh_status = {"state": "running", "last_run": None, "result": None}
    threading.Thread(target=_background_refresh, kwargs={"force": True}, daemon=True).start()
    return {"message": "Live data refresh started", "status": "running"}

@app.get("/api/data/status")
def get_data_status():
    """Returns the current status of the data refresh and last_updated timestamps per city."""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT name, scraped_at FROM cities_cost ORDER BY name")
        cities_status = [{"city": r["name"], "last_updated": r["scraped_at"]} for r in cursor.fetchall()]
        conn.close()
        return {
            "refresh_state": _refresh_status,
            "cities": cities_status,
            "total_cities": len(cities_status)
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/cities")
def get_cities():
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM cities_cost ORDER BY name ASC")
        rows = cursor.fetchall()
        conn.close()
        return [row['name'] for row in rows]
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/city-data/all")
def get_all_city_data():
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM cities_cost")
        rows = cursor.fetchall()
        conn.close()
        
        result = {}
        for r in rows:
            data = dict(r)
            city_key = data['name'].lower()
            
            # rent: Rent for 1 BHK in City Centre
            rent = data.get('rent_1bed_centre') or 20000
            
            # food: Monthly expense per person for dining out ( inexpensive * 15 + mid_range/2 * 5 + cappuccino * 10 )
            inexp = data.get('restaurant_inexpensive') or 250
            mid_range = data.get('restaurant_mid_range') or 1200
            cap = data.get('cappuccino') or 150
            food = (inexp * 15) + ((mid_range / 2) * 5) + (cap * 10)
            
            # grocery: Monthly grocery per person ( milk * 15 + bread * 10 + rice * 5 + eggs * 2 + chicken * 2 + water_1_5l * 10 + cheese * 1 + meat * 1 )
            milk = data.get('milk_1l') or 60
            bread = data.get('bread_500g') or 40
            rice = data.get('rice_1kg') or 70
            eggs = data.get('eggs_12') or 90
            chicken = data.get('chicken_1kg') or 300
            water = data.get('water_1_5l') or 28
            cheese = data.get('cheese_1kg') or 500
            meat = data.get('meat_1kg') or 550
            grocery = (milk * 15) + (bread * 10) + (rice * 5) + ((eggs / 12) * 24) + (chicken * 2) + (water * 10) + (cheese * 1) + (meat * 1)
            
            # transport: Monthly pass
            transport = data.get('transport_pass') or 500
            
            # utilities: basic utilities + broadband
            utilities = (data.get('utilities_basic') or 3500) + (data.get('internet_broadband') or 800)
            
            # education: Preschool monthly
            education = data.get('preschool_monthly') or 7500
            
            # Index proportional to expenses
            index = int((rent + utilities + food + grocery) / 800)
            
            result[city_key] = {
                "name": data['name'],
                "state": data.get('state', 'Other'),
                "rent": round(rent),
                "food": round(food),
                "grocery": round(grocery),
                "transport": round(transport),
                "utilities": round(utilities),
                "education": round(education),
                "index": index
            }
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/auth/register")
def register_user(user_data: RegisterModel):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        # Check existing user
        cursor.execute("SELECT id FROM users WHERE email = ?", (user_data.email,))
        if cursor.fetchone():
            raise HTTPException(status_code=400, detail="Account already exists with this email!")
            
        kids_edu_str = ",".join(user_data.kidsEducation)
        earning_salaries_str = ",".join(map(str, user_data.earningSalaries)) if user_data.earningSalaries else ""
        
        cursor.execute("""
            INSERT INTO users (name, email, password, age, gender, city, family_size, earning_members, kids, kids_education, income, earning_salaries)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            user_data.name, user_data.email, user_data.password, user_data.age, user_data.gender,
            user_data.city, user_data.familySize, user_data.earningMembers, user_data.kids,
            kids_edu_str, user_data.income, earning_salaries_str
        ))
        user_id = cursor.lastrowid
        
        # Save preferences
        cursor.execute("""
            INSERT INTO user_preferences (user_id, food, transport, housing)
            VALUES (?, ?, ?, ?)
        """, (
            user_id,
            user_data.preferences.get("food", "medium"),
            user_data.preferences.get("transport", "mixed"),
            user_data.preferences.get("housing", "outside")
        ))
        
        conn.commit()
        conn.close()
        return {"id": user_id, "name": user_data.name, "email": user_data.email}
    except sqlite3.IntegrityError:
        conn.close()
        raise HTTPException(status_code=400, detail="Email already registered")
    except Exception as e:
        conn.close()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/auth/login")
def login_user(login_data: LoginModel):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM users WHERE email = ? AND password = ?", (login_data.email, login_data.password))
        user_row = cursor.fetchone()
        if not user_row:
            conn.close()
            raise HTTPException(status_code=400, detail="Invalid email or password")
            
        user = dict(user_row)
        user_id = user['id']
        
        # Fetch preferences
        cursor.execute("SELECT * FROM user_preferences WHERE user_id = ?", (user_id,))
        pref_row = cursor.fetchone()
        pref = dict(pref_row) if pref_row else {"food": "medium", "transport": "mixed", "housing": "outside"}
        
        # Fetch expenses
        cursor.execute("SELECT * FROM expenses WHERE user_id = ?", (user_id,))
        expenses = [dict(r) for r in cursor.fetchall()]
        
        # Fetch EMIs
        cursor.execute("SELECT * FROM emis WHERE user_id = ?", (user_id,))
        emis = [dict(r) for r in cursor.fetchall()]
        
        conn.close()
        return {
            "user": {
                "id": user['id'],
                "name": user['name'],
                "email": user['email'],
                "age": user['age'],
                "gender": user['gender']
            },
            "userData": {
                "profile": {
                    "city": user['city'],
                    "familySize": user['family_size'],
                    "earningMembers": user['earning_members'],
                    "kids": user['kids'],
                    "kidsEducation": user['kids_education'].split(",") if user['kids_education'] else [],
                    "earningSalaries": [float(s) for s in user['earning_salaries'].split(",") if s] if user['earning_salaries'] else []
                },
                "income": user['income'],
                "city": user['city'],
                "preferences": pref,
                "dailyExpenses": expenses,
                "emis": emis,
                "expenses": {} # compatibility field
            }
        }
    except Exception as e:
        conn.close()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/user/by-email/{email}")
def get_user_by_email(email: str):
    # Guard against malformed / garbage email paths
    if not email or "@" not in email or len(email) < 5:
        raise HTTPException(status_code=400, detail="Invalid email address")
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM users WHERE email = ?", (email,))
        user_row = cursor.fetchone()
        if not user_row:
            conn.close()
            raise HTTPException(status_code=404, detail="User not found")
            
        user = dict(user_row)
        user_id = user['id']
        
        # Fetch preferences
        cursor.execute("SELECT * FROM user_preferences WHERE user_id = ?", (user_id,))
        pref_row = cursor.fetchone()
        pref = dict(pref_row) if pref_row else {"food": "medium", "transport": "mixed", "housing": "outside"}
        
        # Fetch expenses
        cursor.execute("SELECT * FROM expenses WHERE user_id = ?", (user_id,))
        expenses = [dict(r) for r in cursor.fetchall()]
        
        # Fetch EMIs
        cursor.execute("SELECT * FROM emis WHERE user_id = ?", (user_id,))
        emis = [dict(r) for r in cursor.fetchall()]
        
        conn.close()
        return {
            "user": {
                "id": user['id'],
                "name": user['name'],
                "email": user['email'],
                "age": user['age'],
                "gender": user['gender']
            },
            "userData": {
                "profile": {
                    "city": user['city'],
                    "familySize": user['family_size'],
                    "earningMembers": user['earning_members'],
                    "kids": user['kids'],
                    "kidsEducation": user['kids_education'].split(",") if user['kids_education'] else [],
                    "earningSalaries": [float(s) for s in user['earning_salaries'].split(",") if s] if user['earning_salaries'] else []
                },
                "income": user['income'],
                "city": user['city'],
                "preferences": pref,
                "dailyExpenses": expenses,
                "emis": emis,
                "expenses": {} # compatibility field
            }
        }
    except Exception as e:
        conn.close()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/expenses")
def add_expense(exp: ExpenseModel):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            INSERT INTO expenses (user_id, date, category, amount)
            VALUES (?, ?, ?, ?)
        """, (exp.user_id, exp.date, exp.category, exp.amount))
        conn.commit()
        expense_id = cursor.lastrowid
        conn.close()
        return {"id": expense_id, "success": True}
    except Exception as e:
        conn.close()
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/expenses/{expense_id}")
def delete_expense(expense_id: int):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM expenses WHERE id = ?", (expense_id,))
        conn.commit()
        conn.close()
        return {"success": True}
    except Exception as e:
        conn.close()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/emis")
def add_emi(emi: EmiModel):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            INSERT INTO emis (user_id, type, principal, rate, tenure, monthlyEMI)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (emi.user_id, emi.type, emi.principal, emi.rate, emi.tenure, emi.monthlyEMI))
        conn.commit()
        emi_id = cursor.lastrowid
        conn.close()
        return {"id": emi_id, "success": True}
    except Exception as e:
        conn.close()
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/emis/{emi_id}")
def delete_emi(emi_id: int):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM emis WHERE id = ?", (emi_id,))
        conn.commit()
        conn.close()
        return {"success": True}
    except Exception as e:
        conn.close()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/user/profile/update")
def update_profile(data: dict = Body(...)):
    user_id = data.get("user_id")
    name = data.get("name")
    age = data.get("age")
    gender = data.get("gender")
    city = data.get("city")
    family_size = data.get("familySize")
    earning_members = data.get("earningMembers")
    kids = data.get("kids")
    income = data.get("income")
    earning_salaries_list = data.get("earningSalaries", [])
    earning_salaries = ",".join(map(str, earning_salaries_list)) if earning_salaries_list else ""
    
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            UPDATE users
            SET name = ?, age = ?, gender = ?, city = ?, family_size = ?, earning_members = ?, kids = ?, income = ?, earning_salaries = ?
            WHERE id = ?
        """, (name, age, gender, city, family_size, earning_members, kids, income, earning_salaries, user_id))
        conn.commit()
        conn.close()
        return {"success": True}
    except Exception as e:
        conn.close()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/user/preferences/update")
def update_preferences(data: dict = Body(...)):
    user_id = data.get("user_id")
    category = data.get("category")
    value = data.get("value")
    
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        # Check category and sanitize column name
        if category not in ["food", "transport", "housing"]:
            raise HTTPException(status_code=400, detail="Invalid preference category")
            
        cursor.execute(f"""
            UPDATE user_preferences
            SET {category} = ?
            WHERE user_id = ?
        """, (value, user_id))
        conn.commit()
        conn.close()
        return {"success": True}
    except Exception as e:
        conn.close()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/ai/chat")
def ai_chat(payload: ChatModel):
    message = payload.message
    user_id = payload.user_id
    client_api_key = payload.api_key
    
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        # Fetch user details
        cursor.execute("SELECT * FROM users WHERE id = ?", (user_id,))
        user_row = cursor.fetchone()
        if not user_row:
            conn.close()
            raise HTTPException(status_code=404, detail="User not found")
        user = dict(user_row)
        
        # Fetch expenses
        cursor.execute("SELECT * FROM expenses WHERE user_id = ?", (user_id,))
        expenses = [dict(r) for r in cursor.fetchall()]
        
        # Fetch EMIs
        cursor.execute("SELECT * FROM emis WHERE user_id = ?", (user_id,))
        emis = [dict(r) for r in cursor.fetchall()]
        conn.close()
        
        response_text = generate_ai_response_py(message, user, expenses, emis, client_api_key)
        return {"response": response_text}
    except Exception as e:
        if conn:
            conn.close()
        raise HTTPException(status_code=500, detail=str(e))

def call_groq_api(api_key: str, message: str, system_instruction: str) -> str:
    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": "llama-3.3-70b-versatile",
        "messages": [
            {"role": "system", "content": system_instruction},
            {"role": "user", "content": message}
        ],
        "max_tokens": 1024,
        "temperature": 0.7
    }
    try:
        response = requests.post(url, headers=headers, json=payload, timeout=30)
        response.raise_for_status()
        data = response.json()
        if "choices" in data and len(data["choices"]) > 0:
            return data["choices"][0]["message"]["content"]
        return "Sorry, I received an unexpected response format from the AI service."
    except requests.exceptions.HTTPError as he:
        try:
            err_json = he.response.json()
            err_msg = err_json.get("error", {}).get("message", str(he))
        except Exception:
            err_msg = str(he)
        return f"<div class='p-3 mb-2 rounded-lg bg-red-500/10 border border-red-500/20 text-xs text-red-400'>⚠️ <strong>Groq API Error:</strong> {err_msg}</div>"
    except Exception as e:
        return f"<div class='p-3 mb-2 rounded-lg bg-red-500/10 border border-red-500/20 text-xs text-red-400'>⚠️ <strong>Request Error:</strong> {str(e)}</div>"

def generate_ai_response_py(message: str, user: dict, expenses: List[dict], emis: List[dict], client_api_key: Optional[str] = None):
    # Use client key → env var → built-in key (always available)
    api_key = client_api_key or os.environ.get("GROQ_API_KEY") or GROQ_API_KEY_BUILTIN
    system_instruction = build_user_context(user, expenses, emis)
    return call_groq_api(api_key.strip(), message, system_instruction)

def build_user_context(user: dict, expenses: List[dict], emis: List[dict]) -> str:
    kids_edu = user.get("kids_education", "")
    kids_edu_list = kids_edu.split(",") if kids_edu else []
    
    context = f"""You are the AI Financial Assistant for LifeCostIQ.
The user's financial profile is:
- Name: {user.get('name', 'User')}
- Current City: {user.get('city', 'Unknown')}
- Monthly Income: ₹{user.get('income', 0):,.2f}
- Age: {user.get('age', 'N/A')}
- Gender: {user.get('gender', 'N/A')}
- Family Size: {user.get('family_size', 1)}
- Earning Members: {user.get('earning_members', 1)}
- Number of Kids: {user.get('kids', 0)}
- Kids Education Stage: {', '.join(kids_edu_list) if kids_edu_list else 'None'}
"""
    if expenses:
        context += "\nRecent Expenses:\n"
        for exp in expenses:
            context += f"- {exp.get('date')}: {exp.get('category')} - ₹{exp.get('amount'):,.2f}\n"
        total_exp = sum(e.get('amount', 0) for e in expenses)
        context += f"Total logged expenses: ₹{total_exp:,.2f}\n"
    else:
        context += "\nNo recent expenses logged.\n"
        
    if emis:
        context += "\nActive EMIs / Loans:\n"
        for emi in emis:
            context += f"- {emi.get('type')}: Principal ₹{emi.get('principal'):,.2f}, Rate {emi.get('rate') or 0}%, Tenure {emi.get('tenure') or 0} months, Monthly EMI ₹{emi.get('monthlyEMI'):,.2f}\n"
        total_emi = sum(e.get('monthlyEMI', 0) for e in emis)
        context += f"Total monthly EMI commitments: ₹{total_emi:,.2f}\n"
    else:
        context += "\nNo active EMIs or loans logged.\n"

    income = user.get('income', 0)
    logged_exp_total = sum(e.get('amount', 0) for e in expenses)
    emi_total = sum(e.get('monthlyEMI', 0) for e in emis)
    savings = income - logged_exp_total - emi_total
    savings_pct = (savings / income * 100) if income > 0 else 0
    health_score = calculate_health_score_py(income, logged_exp_total, emi_total)
    
    context += f"""
Calculated Metrics:
- Monthly Savings: ₹{savings:,.2f} ({savings_pct:.1f}% of income)
- Financial Health Score: {health_score}/100

Instructions for you:
1. Respond to the user's specific request or question. You can answer ANY question (budgeting, comparisons, general knowledge, math, planning, etc.).
2. Relate it to their personal financial context where relevant.
3. Be direct, clear, and offer actionable insights.
4. Format your response using clean, standard HTML tags (such as <p>, <strong>, <em>, <ul>, <ol>, <li>, ⚠️, 💡, <br>) instead of raw markdown. Do not include markdown block wrappers (like ```html). Just return the raw text containing HTML.
"""
    return context


def generate_local_fallback_response(message: str, user: dict, expenses: List[dict], emis: List[dict]):
    lower = message.lower()
    income = user['income']
    
    logged_exp_total = sum(e['amount'] for e in expenses)
    emi_total = sum(e['monthlyEMI'] for e in emis)
    
    savings = income - logged_exp_total - emi_total
    savings_pct = (savings / income * 100) if income > 0 else 0
    
    if "save" in lower or "savings" in lower:
        if savings_pct < 20:
            return f"Hi {user['name']}. You're currently saving {savings_pct:.1f}% of your monthly income. To reach the recommended 20% savings threshold, I suggest: 1) Trimming dining out or luxury expenses, 2) Checking if public transit can cut down commute costs, 3) Reviewing subscription accounts. Our analysis shows a potential to save at least ₹3,000/month by adjusting food preferences."
        else:
            return f"Excellent work! You are saving {savings_pct:.1f}% of your income. To optimize this further: 1) Automate transfers to an emergency fund (aim for 6 months of expenses), 2) Consider low-cost index funds or tax-saving ELSS schemes, 3) Review if any high-interest loans can be prepaid."
            
    if "emi" in lower or "loan" in lower or "debt" in lower:
        ratio = (emi_total / income * 100) if income > 0 else 0
        if ratio < 20:
            return f"Your EMI burden is low ({ratio:.1f}% of income). You have healthy debt headroom. If you need a new loan (e.g. home/car), ensure total EMI stays below 40% of net income."
        elif ratio < 40:
            return f"Your EMI ratio is {ratio:.1f}% of income. This is moderate, but you should avoid taking on any new discretionary debt. Focus on clear payment timelines."
        else:
            return f"⚠️ <strong>Debt Stress Warning:</strong> Your EMI ratio is {ratio:.1f}% of income, which exceeds the safe limit. Prioritize prepaying high-interest debts, avoid credit card roll-overs, and review if loan consolidation is available."
            
    if "relocate" in lower or "move" in lower or "compare" in lower:
        return f"For your household of {user['family_size']} members, relocating to other cities in our database will significantly shift your savings potential. For instance, remote work from Tier-2 cities like Jaipur or Kochi could increase your monthly savings by up to 15%. Explore the City Comparison section for side-by-side metric charts."
        
    return f"Hello {user['name']}! I'm your financial AI advisor. I've analyzed your SQLite logs: you have ₹{income:,.0f} income, ₹{logged_exp_total:,.0f} logged daily expenses, and ₹{emi_total:,.0f} in monthly EMIs. Your health score is {calculate_health_score_py(income, logged_exp_total, emi_total)}/100. How can I help you manage your budget today?"

def calculate_health_score_py(income, expense, emi):
    if income == 0:
        return 0
    emi_ratio = emi / income
    savings_rate = (income - expense - emi) / income
    score = 50
    if emi_ratio < 0.2: score += 25
    elif emi_ratio < 0.4: score += 10
    else: score -= 20
    
    if savings_rate > 0.3: score += 25
    elif savings_rate > 0.2: score += 15
    else: score -= 15
    return max(0, min(100, score))

if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)

