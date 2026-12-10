"""Local commerce prototype. Model may suggest a search, never authorize an order."""

import json, os, urllib.request, sqlite3, secrets,urllib.error,traceback
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from agent import build_agent
from graph_agent import run_graph_agent 
from memory_agent import (
    create_session,
    run_memory_agent,
    get_session_history,
    clear_session
)

from tool_agent import run_tool_agent

app = FastAPI(title='AgenticCommerce AI prototype')
DB = os.environ.get('COMMERCE_DB', 'commerce.db')

def connect():
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    db.executescript('''CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY, name TEXT, category TEXT, price INTEGER, stock INTEGER);
    CREATE TABLE IF NOT EXISTS proposals(token TEXT PRIMARY KEY, product_id INTEGER, quantity INTEGER, used INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY, product_id INTEGER, quantity INTEGER, total INTEGER);
    INSERT OR IGNORE INTO products VALUES(1,'Wireless headphones','headphones',2499,5),(2,'Premium headphones','headphones',3999,2),(3,'Budget headphones','headphones',1499,0),(4,'USB keyboard','keyboard',899,8);''')
    return db

class Search(BaseModel):
    category: str = Field(min_length=1,max_length=100)
    budget: int = Field(gt=0)
    quantity: int = Field(default=1,gt=0,le=10)

class Chat(BaseModel):
    message: str = Field(min_length=1,max_length=2000)

class Confirm(BaseModel):
    token: str
    confirmed: bool = False

class MemoryChat(BaseModel):

    session_id: str = Field(
        min_length=32,
        max_length=36
    )

    message: str = Field(
        min_length=1,
        max_length=2000
    )

def plan(message):
    key = os.environ.get('GROQ_API_KEY')
    model = os.environ.get('GROQ_MODEL')
    if not key or not model:
        raise HTTPException(
            503,
            'Set GROQ_API_KEY and GROQ_MODEL'
        )
    body = {
        'model':model,
        'messages':[
            {
                'role':'system',
                'content': (
                    "Extract shopping search arguments as JSON. "
                    "Return category, budget and quantity. "
                    "Category must be headphones or keyboard. "
                    "Budget must be a positive integer in INR. "
                    "Quantity must be a positive integer. "
                    "Default quantity is 1. "
                    "Never make purchases. "
                    'If information is missing return '
                    '{"clarify": "question"}. '
                    "Return only valid JSON."
                    )
            },
            {
                'role':'user',
                'content':message
            }
        ],
        'response_format':{
            'type':'json_object'
        },
        "temperature":0.2
    }
    req=urllib.request.Request(
        'https://api.groq.com/openai/v1/chat/completions',
        data=json.dumps(body).encode('utf-8'),
        headers={
            'Authorization':'Bearer '+key,
            'Content-Type':'application/json',
            "User-Agent":"AgenticCommerce/1.0"
            },
            method='POST'
    )
    try:
        print('Requesting model...',model)
        with urllib.request.urlopen(req,timeout=60) as response:
            data=json.loads(response.read())
        content=data['choices'][0]['message']['content']
        print('Model response:',content)
        return json.loads(content)
    except urllib.error.HTTPError as e:
        error_body=e.read().decode('utf-8',errors='replace')
        print('Groq HTTP error:',e.code)
        print('Groq error response:',error_body)
        raise HTTPException(
            status_code=502,
            detail=f"Groq  HTTP error:{e.code}"
        )
    except urllib.error.URLError as e:
        print("Network error:", e.reason)

        raise HTTPException(
            status_code=502,
            detail="Groq network request failed"
        )

    except json.JSONDecodeError:
        print("Model returned invalid JSON")

        raise HTTPException(
            status_code=502,
            detail="Invalid JSON from model"
        )

    except Exception:
        traceback.print_exc()

        raise HTTPException(
            status_code=502,
            detail="Unexpected model request error"
        )

@app.post('/search')
def search(query: Search):
    with connect() as db:
        rows=db.execute('SELECT * FROM products WHERE category=? AND price<=? AND stock>=? ORDER BY price,id',(query.category.lower(),query.budget,query.quantity)).fetchall()
        if not rows: return {'products':[], 'proposal':None}
        token=secrets.token_urlsafe(24)
        db.execute('INSERT INTO proposals(token,product_id,quantity) VALUES(?,?,?)',(token,rows[0]['id'],query.quantity))
        return {'products':[dict(r) for r in rows], 'proposal':{'token':token,'product':dict(rows[0]),'quantity':query.quantity,'total':rows[0]['price']*query.quantity,'requires_confirmation':True}}

@app.post('/chat')
def chat(query: Chat):
    result=plan(query.message)
    if isinstance(result,dict) and 'clarify' in result: return {'clarification':str(result['clarify'])}
    try: args=Search.model_validate(result)
    except Exception: raise HTTPException(422,'Invalid model search arguments')
    return search(args)

@app.post('/confirm')
def confirm(query: Confirm):
    if not query.confirmed: raise HTTPException(400,'Explicit confirmation required')
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        p=db.execute('SELECT * FROM proposals WHERE token=? AND used=0',(query.token,)).fetchone()
        if not p: raise HTTPException(409,'Invalid or consumed proposal')
        updated=db.execute('UPDATE products SET stock=stock-? WHERE id=? AND stock>=?',(p['quantity'],p['product_id'],p['quantity']))
        if updated.rowcount!=1: raise HTTPException(409,'Insufficient inventory')
        price=db.execute('SELECT price FROM products WHERE id=?',(p['product_id'],)).fetchone()[0]
        total=price*p['quantity']
        order=db.execute('INSERT INTO orders(product_id,quantity,total) VALUES(?,?,?)',(p['product_id'],p['quantity'],total))
        db.execute('UPDATE proposals SET used=1 WHERE token=?',(query.token,))
        return {'order_id':order.lastrowid,'total':total,'simulated':True}

@app.post("/agent")
def run_agent(query: Chat):

    commerce_agent = build_agent(
        planner=plan,
        search_tool=search,
        search_schema=Search
    )

    final_state = commerce_agent.invoke({
        "message": query.message
    })

    return final_state["response"]

@app.post("/tool-agent")
def native_tool_agent(query: Chat):

    return run_tool_agent(
        message=query.message,
        connect=connect
    )

@app.post("/graph-agent")
def dynamic_graph_agent(query: Chat):

    return run_graph_agent(
        message=query.message,
        connect=connect
    )



# =====================================
# CONVERSATION SESSION ENDPOINTS
# =====================================

@app.post("/sessions")
def new_conversation():

    return create_session()


@app.post("/memory-agent")
def memory_agent_endpoint(
    query: MemoryChat
):

    return run_memory_agent(
        message=query.message,
        session_id=query.session_id,
        connect=connect
    )


@app.get("/sessions/{session_id}/history")
def conversation_history(
    session_id: str
):

    return get_session_history(
        session_id
    )


@app.delete("/sessions/{session_id}")
def delete_conversation(
    session_id: str
):

    return clear_session(
        session_id
    )


from checkout import create_checkout_router

app.include_router(create_checkout_router(connect))



# =====================================
# PHASE 4.6 - BACKEND QUALITY LAYER
# =====================================

from backend_quality import (
    install_quality,
    guarded_agent,
    verify_registry
)

from commerce_tools import build_commerce_tools


# Verify the commerce tool registry

verify_registry(
    build_commerce_tools(connect)
)


# Apply agent response guardrails

run_tool_agent = guarded_agent(run_tool_agent)

run_graph_agent = guarded_agent(run_graph_agent)

run_memory_agent = guarded_agent(run_memory_agent)


# Install backend quality middleware

install_quality(app, connect)

from catalog import create_catalog_router

app.include_router(create_catalog_router(connect))