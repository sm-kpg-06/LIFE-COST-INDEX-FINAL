# LifeCostIQ — AI-Powered Financial Intelligence Platform

An end-to-end data science project that scrapes real-time cost-of-living data for **294 Indian cities**, engineers financial features, and provides personalized AI financial advice powered by **LLaMA 3.3 70B via Groq**.

## Features
- 📊 Real-time cost-of-living data for 294 Indian cities (scraped from Numbeo)
- 🤖 AI Financial Assistant powered by Groq (LLaMA 3.3 70B) — answers any financial question
- 💰 Personal expense tracker & EMI manager
- 🏙️ Multi-city cost comparison with interactive charts
- 📈 Financial health scoring & savings analysis
- 🔮 Financial independence (FIRE) forecasting

## Tech Stack
- **Backend:** Python · FastAPI · SQLite
- **Data Collection:** BeautifulSoup4 · Requests (web scraper)
- **AI/LLM:** Groq API · LLaMA 3.3 70B
- **Frontend:** HTML · CSS · JavaScript · Chart.js

## Setup
1. Clone the repo
2. Install dependencies: `pip install fastapi uvicorn requests beautifulsoup4 python-dotenv pydantic`
3. Create a `.env` file with your Groq API key: `GROQ_API_KEY=your_key_here`
4. Run: `python3 app.py`
5. Open: `http://localhost:8000`
