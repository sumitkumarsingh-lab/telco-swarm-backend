import os
import sqlite3
import random
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import Optional, Dict, Any, List
from openai import OpenAI
from swarm import Swarm, Agent

# --- 1. INITIALIZE ENGINE CLIENT ---
API_KEY = os.environ.get("OPENAI_API_KEY", "your_key_here")
client = OpenAI(base_url="https://openrouter.ai/api/v1", api_key=API_KEY)
swarm_client = Swarm(client)

DB_FILE = "telco_market.db"
TARGET_MODEL = "gpt-4o-mini"

app = FastAPI(title="Global Telco Connect Enterprise API Backend")

# --- 2. DATA VALIDATION SCHEMAS (PYDANTIC) ---
class LoginRequest(BaseModel):
    search_param: str

class RegistrationRequest(BaseModel):
    name: str
    phone: str
    email: str
    plan_tier: str

class ChatMessage(BaseModel):
    role: str
    content: str

class ChatRequest(BaseModel):
    messages: List[ChatMessage]
    user_name: str

# --- 3. DATABASE LOGIC (PERSISTENCE) ---
def init_database():
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS customers (
            account_number TEXT PRIMARY KEY,
            name TEXT, phone TEXT, email TEXT,
            plan_tier TEXT, billing_status TEXT,
            data_usage_pct TEXT, status TEXT
        )
    ''')
    cursor.execute("SELECT COUNT(*) FROM customers")
    if cursor.fetchone()[0] == 0:
        dummy_data = [
            ('ACC123', 'Sumit Kumar', '9876543210', 'sumit.kumar@example.com', 'Platinum', 'Paid', '85%', 'Active'),
            ('ACC456', 'Rashmi Singh', '9876543211', 'rashmi.singh@example.com', 'Silver', 'Overdue', '95%', 'Active')
        ]
        cursor.executemany("INSERT INTO customers VALUES (?, ?, ?, ?, ?, ?, ?, ?)", dummy_data)
        conn.commit()
    conn.close()

init_database()

def db_lookup_customer(search_param):
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    query = "SELECT * FROM customers WHERE account_number = ? OR phone = ? OR name LIKE ?"
    cursor.execute(query, (search_param, search_param, f"%{search_param}%"))
    row = cursor.fetchone()
    conn.close()
    if row:
        return {"account_number": row[0], "name": row[1], "tier": row[4], "status": row[7]}
    return None

def db_create_servicenow_ticket(account_number, issue_type="Connectivity Issue"):
    ticket_id = f"INC-{random.randint(10000, 99999)}"
    return f"Success: Created ServiceNow Ticket {ticket_id} for your connectivity issue."

# --- 4. SWARM AGENT DEFINITIONS ---
def transfer_to_technical(): return tech_agent
def transfer_to_sales(): return sales_agent
def transfer_to_retention(): return retention_agent

triage_supervisor = Agent(
    name="Triage Supervisor",
    model=TARGET_MODEL,
    instructions="You are a polite Telco concierge. If the user is identified, route them. If unknown, send to Sales.",
    functions=[db_lookup_customer, transfer_to_technical, transfer_to_sales, transfer_to_retention]
)

tech_agent = Agent(
    name="Technical Support",
    model=TARGET_MODEL,
    instructions="Help with network issues. Use db_create_servicenow_ticket if needed.",
    functions=[db_create_servicenow_ticket]
)

sales_agent = Agent(
    name="Sales Specialist",
    model=TARGET_MODEL,
    instructions="You are a sales agent. If the user is looking to join, inform them they can use the 'New User Registration' form on the screen.",
)

retention_agent = Agent(
    name="Loyalty Squad",
    model=TARGET_MODEL,
    instructions="Offer 20% discount to stop customers from canceling.",
)

# --- 5. FASTAPI REST ENDPOINTS FOR MOBILE APP ---

@app.get("/health")
def health_check():
    return {"status": "healthy", "server": "Telco Swarm Gateway Engine"}

@app.post("/api/login")
def mobile_login(payload: LoginRequest):
    user_record = db_lookup_customer(payload.search_param)
    if user_record:
        return {"authenticated": True, "user_data": user_record}
    raise HTTPException(status_code=404, detail="Identity not recognized. Please register.")

@app.post("/api/register")
def mobile_register(payload: RegistrationRequest):
    new_acc = f"ACC{random.randint(700, 999)}"
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    try:
        cursor.execute("INSERT INTO customers VALUES (?, ?, ?, ?, ?, 'Paid', '0%', 'Active')",
                       (new_acc, payload.name, payload.phone, payload.email, payload.plan_tier))
        conn.commit()
        user_record = {"account_number": new_acc, "name": payload.name, "tier": payload.plan_tier, "status": "Active"}
        return {"authenticated": True, "user_data": user_record}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Database compilation fault: {str(e)}")
    finally:
        conn.close()

@app.post("/api/chat")
def mobile_chat(payload: ChatRequest):
    # Map incoming list format to Swarm conversational array structure
    swarm_messages = [{"role": msg.role, "content": msg.content} for msg in payload.messages]
    
    try:
        response = swarm_client.run(
            agent=triage_supervisor,
            messages=swarm_messages,
            context_variables={"user_name": payload.user_name}
        )
        
        return {
            "response_text": response.messages[-1]["content"],
            "handled_by": response.agent.name
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"AI Engine Exception: {str(e)}")

if __name__ == "__main__":
    import uvicorn
    # Expose server on port 8000 across local network lines so Android can reach it
    uvicorn.run(app, host="0.0.0.0", port=8000)