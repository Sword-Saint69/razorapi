import os
import re
import json
import time
import random
import string
import secrets
import hashlib
import base64
import urllib3
import requests
from urllib.parse import quote
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from typing import Optional

urllib3.disable_warnings()

app = FastAPI(
    title="Razorpay Simulation API",
    description="API for simulated standard checkout flow testing on Razorpay payment pages",
    version="1.0.0"
)

class PaymentRequest(BaseModel):
    card: str = Field(..., description="Card details in format: CC|MM|YY|CVV")
    url: str = Field("https://pages.razorpay.com/iicdelhi", description="Razorpay payment page URL")
    amount: int = Field(100, description="Amount in paise (e.g. 100 = 1 INR)")
    email: str = Field("CodeXploide2918@gmail.com", description="Email address for the customer")
    phone: str = Field("+917006985755", description="Phone number with country code")
    proxy: Optional[str] = Field(None, description="Optional proxy to route requests (http/https)")

def get_card_brand(card_number):
    if card_number.startswith("4"): return "visa"
    elif card_number[:2] in ("51", "52", "53", "54", "55"): return "mastercard"
    elif card_number[:2] in ("34", "37"): return "amex"
    elif card_number.startswith("6011") or card_number.startswith("65"): return "discover"
    elif card_number.startswith("35"): return "jcb"
    elif card_number.startswith("62"): return "unionpay"
    else: return "unknown"

def find_between(content, start, end):
    try:
        s = content.index(start) + len(start)
        e = content.index(end, s)
        return content[s:e]
    except ValueError:
        return ""

def execute_payment(req: PaymentRequest):
    cc_data = req.card.strip()
    cc_parts = cc_data.split("|")
    if len(cc_parts) < 4:
        raise ValueError("Invalid card format. Must be CC|MM|YY|CVV")
    
    cc = cc_parts[0].strip()
    mm = cc_parts[1].strip().zfill(2)
    yy = cc_parts[2].strip()[-2:]
    cvv = cc_parts[3].strip()
    year = int("20" + yy)

    brand = get_card_brand(cc)
    h = hashlib.sha1(secrets.token_bytes(16)).hexdigest()
    ts = str(int(time.time() * 1000))
    rnd = str(random.randrange(10**8)).zfill(8)
    rzp_device_id = f"1.{h}.{ts}.{rnd}"
    BASE62 = string.ascii_letters + string.digits
    rzp_unified_session_id = ''.join(secrets.choice(BASE62) for _ in range(14))
    ua = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36'
    BUILD = "9cb57fdf457e44eac4384e182f925070ff5488d9"
    BUILD_V1 = "715e3c0a534a4e4fa59a19e1d2a3cc3daf1837e2"

    session = requests.Session()
    session.verify = False
    if req.proxy:
        session.proxies = {"http": req.proxy, "https": req.proxy}

    logs = []
    
    # 1. Init request
    logs.append("Initializing payment page session...")
    resp_init = session.get(req.url, timeout=30)
    match = re.search(r'var data = ({.*?});', resp_init.text, re.DOTALL)
    if not match:
        raise ValueError("Failed to extract init data from the page URL.")
    
    init_data = json.loads(match.group(1))
    kyid = init_data["key_id"]
    plink = init_data["payment_link"]["id"]
    ppid = init_data["payment_link"]["payment_page_items"][0]["id"]
    keyless_header = init_data.get("keyless_header")
    keyless_header_url = quote(keyless_header.encode('utf-8'), safe='')

    logs.append(f"Loaded payment page: key_id={kyid}, plink={plink}, ppid={ppid}")

    # 2. Create order
    headers_order = {
        'Accept': 'application/json, text/plain, */*',
        'Accept-Language': 'en-IN,en-GB;q=0.9,en-US;q=0.8,en;q=0.7',
        'Connection': 'keep-alive',
        'Content-Type': 'application/json',
        'Origin': 'https://pages.razorpay.com',
        'Referer': 'https://pages.razorpay.com/',
        'Sec-Fetch-Dest': 'empty',
        'Sec-Fetch-Mode': 'cors',
        'Sec-Fetch-Site': 'same-site',
        'User-Agent': ua,
        'sec-ch-ua': '"Mises";v="141", "Not?A_Brand";v="8", "Chromium";v="141"',
        'sec-ch-ua-mobile': '?0',
        'sec-ch-ua-platform': '"Linux"',
    }
    json_order = {
        'line_items': [{'payment_page_item_id': ppid, 'amount': req.amount}],
        'notes': {
            'membership_id': 'Hsjwj',
            'member_name': 'Sam altamn',
            'email': req.email,
            'contact_number': req.phone,
        },
    }
    resp_order = session.post(f"https://api.razorpay.com/v1/payment_pages/{plink}/order", headers=headers_order, json=json_order, timeout=30)
    order_data = json.loads(resp_order.text)
    order_id = order_data["order"]["id"]
    checkout_id = order_id.split("_")[1]

    logs.append(f"Created order: order_id={order_id}, checkout_id={checkout_id}")

    # 3. Public endpoint
    headers_public = {
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
        'Referer': 'https://pages.razorpay.com/',
        'User-Agent': ua,
    }
    params_public = {
        'traffic_env': 'production', 'build': BUILD, 'build_v1': BUILD_V1,
        'checkout_v2': '1', 'new_session': '1', 'keyless_header': keyless_header,
        'rzp_device_id': rzp_device_id, 'unified_session_id': rzp_unified_session_id,
    }
    resp_public = session.get('https://api.razorpay.com/v1/checkout/public', params=params_public, headers=headers_public, timeout=30)

    sessid = find_between(resp_public.text, 'window.session_token="', '";')
    if not sessid:
        m = re.search(r'session_token[\'"]?\s*[:=]\s*[\'"]([A-F0-9]{40,})[\'"]', resp_public.text)
        if m: sessid = m.group(1)

    if not sessid:
        raise ValueError("Could not extract session token.")
    
    logs.append(f"Acquired session token: {sessid[:10]}...")

    # 4. Preferences
    headers_pref = {
        'Accept': '*/*', 'Content-type': 'application/json', 'Origin': 'https://api.razorpay.com',
        'Referer': f"https://api.razorpay.com/v1/checkout/public?traffic_env=production&build={BUILD}&build_v1={BUILD_V1}&checkout_v2=1&new_session=1&unified_session_id={rzp_unified_session_id}&session_token={sessid}",
        'User-Agent': ua, 'x-session-token': sessid,
    }
    params_pref = {'x_entity_id': order_id, 'session_token': sessid, 'keyless_header': keyless_header}
    json_pref = {
        'query': [{'resource': r} for r in ['checkout_version_config', 'merchant', 'merchant_features', 'downtime', 'customer', 'customer_tokens', 'truecaller', 'methods', 'experiments', 'offers', 'checkout_config', 'order', 'invoice', 'buyer_protection', 'personalization']],
        'query_params': {
            'device_id': rzp_device_id, 'rtb_device_id': h, 'amount': req.amount,
            'currency': 'INR', 'option_currency': 'INR', 'truecaller': False,
            'qr_required': False, 'library': 'checkoutjs', 'platform': 'browser',
            'order_id': order_id, 'payment_link_id': plink, 'contact': req.phone,
        },
        'action': 'get',
    }
    session.post('https://api.razorpay.com/v2/standard_checkout/preferences', params=params_pref, headers=headers_pref, data=json.dumps(json_pref), timeout=30)

    # 5. Checkout order details
    headers_co = {
        'Accept': '*/*', 'Content-type': 'application/x-www-form-urlencoded', 'Origin': 'https://api.razorpay.com',
        'Referer': f"https://api.razorpay.com/v1/checkout/public?traffic_env=production&build={BUILD}&build_v1={BUILD_V1}&checkout_v2=1&new_session=1&unified_session_id={rzp_unified_session_id}&session_token={sessid}",
        'User-Agent': ua, 'x-session-token': sessid,
    }
    params_co = {'key_id': kyid, 'session_token': sessid, 'keyless_header': keyless_header}
    data_co = {
        'notes[email]': req.email, 'notes[phone]': req.phone[3:], 'payment_link_id': plink,
        'key_id': kyid, 'contact': req.phone, 'email': req.email, 'currency': 'INR',
        '_[integration]': 'payment_pages', '_[device.id]': rzp_device_id,
        '_[library]': 'checkoutjs', '_[library_src]': 'no-src', '_[current_script_src]': 'no-src',
        '_[platform]': 'browser', '_[env]': '', '_[is_magic_script]': 'false', '_[os]': 'windows',
        '_[shield][fhash]': h, '_[shield][tz]': '0', '_[device_id]': rzp_device_id,
        '_[build]': BUILD, '_[shield][os]': 'windows', '_[shield][platform]': 'browser',
        '_[shield][browser]': 'chrome', '_[request_index]': '0', 'amount': req.amount,
        'order_id': order_id, 'method': 'card', 'checkout_id': checkout_id,
    }
    resp_co_order = session.post('https://api.razorpay.com/v1/standard_checkout/checkout/order', params=params_co, headers=headers_co, data=data_co, timeout=30)
    try: coid_local = json.loads(resp_co_order.text).get("checkout_id", checkout_id)
    except: coid_local = checkout_id

    # 6. Forex charges / CB Flows
    headers_cb = {
        "Accept": "*/*", "Content-type": "application/json", "User-Agent": ua, "x-session-token": sessid, "Origin": "https://api.razorpay.com",
        "Referer": f"https://api.razorpay.com/v1/checkout/public?traffic_env=production&build={BUILD}&build_v1={BUILD_V1}&checkout_v2=1&new_session=1&unified_session_id={rzp_unified_session_id}&session_token={sessid}",
    }
    payload_cb = {
        "identifiers": {"merchant": {"country": "IN"}, "card": {"country": "US", "dcc_blacklist": False, "network": brand}, "method": "card", "payment_currency": "INR"},
        "forex_charges": {"amount": req.amount, "currency": "INR", "filters": {"method": "card"}}
    }
    session.post(f"https://api.razorpay.com/payments_cross_border_live/v1/checkout/cb_flows?x_entity_id={order_id}&keyless_header={keyless_header_url}", headers=headers_cb, json=payload_cb, timeout=30)

    # 7. Create payment AJAX request
    headers_create = {
        'Accept': '*/*', 'Content-type': 'application/x-www-form-urlencoded', 'Origin': 'https://api.razorpay.com',
        'Referer': f"https://api.razorpay.com/v1/checkout/public?traffic_env=production&build={BUILD}&build_v1={BUILD_V1}&checkout_v2=1&new_session=1&unified_session_id={rzp_unified_session_id}&session_token={sessid}",
        'User-Agent': ua, 'x-session-token': sessid,
    }
    params_create = {'x_entity_id': order_id, 'session_token': sessid, 'keyless_header': keyless_header}
    token_create = base64.b64encode(json.dumps([{"name": "sardine", "metadata": {"session_id": coid_local}}], separators=(',', ':')).encode()).decode()
    data_create = {
        "user_risk_providers_token": token_create, 'notes[comment]': '', 'notes[email]': req.email,
        'notes[phone]': req.phone[3:], 'notes[name]': 'Hell king', 'payment_link_id': plink, 'key_id': kyid,
        'contact': req.phone, 'email': req.email, 'currency': 'INR', '_[integration]': 'payment_pages',
        '_[checkout_id]': coid_local, '_[device.id]': rzp_device_id, '_[env]': '', '_[library]': 'checkoutjs',
        '_[library_src]': 'no-src', '_[current_script_src]': 'no-src', '_[is_magic_script]': 'false',
        '_[platform]': 'browser', '_[referer]': req.url, '_[shield][fhash]': h, '_[shield][tz]': '-330',
        '_[device_id]': rzp_device_id, '_[build]': BUILD, '_[shield][os]': 'windows',
        '_[shield][platform]': 'browser', '_[shield][browser]': 'chrome', '_[request_index]': '1',
        'amount': req.amount, 'order_id': order_id, 'method': 'card', 'card[number]': cc,
        'card[cvv]': cvv, 'card[name]': 'Hell King', 'card[expiry_month]': mm, 'card[expiry_year]': year,
        'save': '0', 'dcc_currency': 'INR',
    }
    resp_create = session.post('https://api.razorpay.com/v1/standard_checkout/payments/create/ajax', params=params_create, headers=headers_create, data=data_create, allow_redirects=True, timeout=30)

    try:
        pay_json = json.loads(resp_create.text)
    except:
        return {"status": "error", "message": "Failed to decode response from Razorpay payment creation.", "response": resp_create.text, "logs": logs}

    payment_id = pay_json.get("payment_id") or pay_json.get("id")
    logs.append(f"Ajax Payment Creation Response: {pay_json}")

    if payment_id:
        logs.append(f"Acquired payment_id: {payment_id}. Proceeding with authentication steps...")
        pid_clean = payment_id.split("_")[1]
        url_auth1 = f"https://api.razorpay.com/pg_router/v1/payments/{payment_id}/authenticate"
        headers_3ds = {"content-type": "application/x-www-form-urlencoded", "user-agent": ua}
        session.post(url_auth1, headers=headers_3ds, timeout=30)

        time.sleep(1)

        browser_data = {
            'browser[java_enabled]': 'false', 'browser[javascript_enabled]': 'true', 'browser[timezone_offset]': '0',
            'browser[color_depth]': str(random.choice([24, 32])),
            'browser[screen_width]': str(random.choice([1920, 1366, 1536, 1440])),
            'browser[screen_height]': str(random.choice([1080, 768, 864, 900])),
            'browser[language]': 'en-US', 'auth_step': '3ds2Auth'
        }
        url_auth_final = f"https://api.razorpay.com/pg_router/v1/payments/{pid_clean}/authenticate"
        session.post(url_auth_final, headers=headers_3ds, data=browser_data, timeout=30)

        headers_fin = {
            'Accept': '*/*', 'Content-type': 'application/x-www-form-urlencoded',
            'Referer': f"https://api.razorpay.com/v1/checkout/public?traffic_env=production&build={BUILD}&build_v1={BUILD_V1}&checkout_v2=1&new_session=1&rzp_device_id={rzp_device_id}&unified_session_id={rzp_unified_session_id}&session_token={sessid}",
            'User-Agent': ua, 'x-session-token': sessid,
        }
        params_fin = {'key_id': kyid, 'session_token': sessid, 'keyless_header': keyless_header}
        resp_final = session.get(f"https://api.razorpay.com/v1/standard_checkout/payments/{payment_id}/cancel", params=params_fin, headers=headers_fin, timeout=30)

        logs.append("Completed transaction lifecycle flow.")
        return {
            "status": "success",
            "payment_id": payment_id,
            "response": resp_final.text,
            "logs": logs
        }
    else:
        logs.append("Payment ID not received from initial create/ajax call.")
        return {
            "status": "failed",
            "response": pay_json,
            "logs": logs
        }

@app.post("/pay")
async def pay(req: PaymentRequest):
    try:
        res = execute_payment(req)
        return res
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.get("/", response_class=HTMLResponse)
async def dashboard():
    html_content = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Razorpay Simulation Hub</title>
        <link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@300;400;500;600;700&display=swap" rel="stylesheet">
        <style>
            :root {
                --bg-gradient: linear-gradient(135deg, #0f172a 0%, #1e1b4b 100%);
                --glass-bg: rgba(255, 255, 255, 0.03);
                --glass-border: rgba(255, 255, 255, 0.07);
                --accent-blue: #3b82f6;
                --accent-cyan: #06b6d4;
                --text-main: #f8fafc;
                --text-muted: #94a3b8;
            }
            * {
                box-sizing: border-box;
                margin: 0;
                padding: 0;
                font-family: 'Plus Jakarta Sans', sans-serif;
            }
            body {
                background: var(--bg-gradient);
                color: var(--text-main);
                min-height: 100vh;
                display: flex;
                flex-direction: column;
                align-items: center;
                justify-content: center;
                padding: 2rem 1rem;
                overflow-x: hidden;
            }
            .container {
                width: 100%;
                max-width: 900px;
                display: grid;
                grid-template-columns: 1fr 1fr;
                gap: 2rem;
            }
            @media (max-width: 768px) {
                .container {
                    grid-template-columns: 1fr;
                }
            }
            .card {
                background: var(--glass-bg);
                backdrop-filter: blur(16px);
                -webkit-backdrop-filter: blur(16px);
                border: 1px solid var(--glass-border);
                border-radius: 24px;
                padding: 2.5rem;
                box-shadow: 0 20px 40px rgba(0,0,0,0.3);
                transition: transform 0.3s ease, box-shadow 0.3s ease;
            }
            .card:hover {
                transform: translateY(-2px);
                box-shadow: 0 24px 48px rgba(59, 130, 246, 0.1);
            }
            h1 {
                font-size: 2rem;
                font-weight: 700;
                margin-bottom: 0.5rem;
                background: linear-gradient(90deg, #3b82f6, #06b6d4);
                -webkit-background-clip: text;
                -webkit-text-fill-color: transparent;
            }
            p.subtitle {
                font-size: 0.9rem;
                color: var(--text-muted);
                margin-bottom: 2rem;
            }
            .form-group {
                margin-bottom: 1.25rem;
            }
            label {
                display: block;
                font-size: 0.85rem;
                font-weight: 600;
                margin-bottom: 0.5rem;
                color: var(--text-main);
            }
            input {
                width: 100%;
                background: rgba(255, 255, 255, 0.05);
                border: 1px solid var(--glass-border);
                border-radius: 12px;
                padding: 0.8rem 1rem;
                color: var(--text-main);
                font-size: 0.95rem;
                outline: none;
                transition: border-color 0.2s, box-shadow 0.2s;
            }
            input:focus {
                border-color: var(--accent-blue);
                box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.2);
            }
            button {
                width: 100%;
                background: linear-gradient(90deg, #3b82f6, #06b6d4);
                color: white;
                border: none;
                border-radius: 12px;
                padding: 1rem;
                font-size: 1rem;
                font-weight: 600;
                cursor: pointer;
                transition: opacity 0.2s, transform 0.1s;
                margin-top: 1rem;
            }
            button:hover {
                opacity: 0.9;
            }
            button:active {
                transform: scale(0.98);
            }
            .console-panel {
                display: flex;
                flex-direction: column;
                height: 100%;
                min-height: 400px;
            }
            .console-header {
                font-weight: 600;
                font-size: 1rem;
                margin-bottom: 1rem;
                display: flex;
                align-items: center;
                gap: 0.5rem;
            }
            .pulse {
                width: 8px;
                height: 8px;
                background-color: #10b981;
                border-radius: 50%;
                display: inline-block;
                animation: pulse-animation 2s infinite;
            }
            @keyframes pulse-animation {
                0% { box-shadow: 0 0 0 0 rgba(16, 185, 129, 0.7); }
                70% { box-shadow: 0 0 0 10px rgba(16, 185, 129, 0); }
                100% { box-shadow: 0 0 0 0 rgba(16, 185, 129, 0); }
            }
            .console-output {
                flex-grow: 1;
                background: rgba(0, 0, 0, 0.4);
                border: 1px solid var(--glass-border);
                border-radius: 16px;
                padding: 1.5rem;
                font-family: 'Courier New', Courier, monospace;
                font-size: 0.85rem;
                line-height: 1.5;
                color: #34d399;
                overflow-y: auto;
                max-height: 450px;
                white-space: pre-wrap;
            }
            .footer {
                margin-top: 3rem;
                font-size: 0.8rem;
                color: var(--text-muted);
                text-align: center;
            }
        </style>
    </head>
    <body>
        <div class="container">
            <div class="card">
                <h1>Razorpay API Hub</h1>
                <p class="subtitle">Simulate and test checkout transactions securely.</p>
                <form id="paymentForm">
                    <div class="form-group">
                        <label for="card">Card Details (CC|MM|YY|CVV)</label>
                        <input type="text" id="card" placeholder="4111111111111111|12|28|123" required>
                    </div>
                    <div class="form-group">
                        <label for="url">Payment Page URL</label>
                        <input type="url" id="url" value="https://pages.razorpay.com/iicdelhi" required>
                    </div>
                    <div class="form-group">
                        <label for="amount">Amount (Paise)</label>
                        <input type="number" id="amount" value="100" required>
                    </div>
                    <div class="form-group">
                        <label for="email">Customer Email</label>
                        <input type="email" id="email" value="CodeXploide2918@gmail.com" required>
                    </div>
                    <div class="form-group">
                        <label for="phone">Customer Phone</label>
                        <input type="text" id="phone" value="+917006985755" required>
                    </div>
                    <div class="form-group">
                        <label for="proxy">Proxy (Optional - e.g. http://user:pass@host:port)</label>
                        <input type="text" id="proxy" placeholder="http://username:password@ip:port">
                    </div>
                    <button type="submit" id="btnSubmit">Execute Simulation</button>
                </form>
            </div>
            <div class="card console-panel">
                <div class="console-header">
                    <span class="pulse"></span> Simulation Output Console
                </div>
                <div class="console-output" id="output">Waiting for simulation run...</div>
            </div>
        </div>
        <div class="footer">
            FastAPI hosted simulation endpoint &bull; Route POST /pay to automate programmatically
        </div>

        <script>
            const form = document.getElementById('paymentForm');
            const output = document.getElementById('output');
            const btn = document.getElementById('btnSubmit');

            form.addEventListener('submit', async (e) => {
                e.preventDefault();
                btn.disabled = true;
                btn.textContent = 'Processing...';
                output.textContent = 'Starting simulation...\n';

                try {
                    const proxyValue = document.getElementById('proxy').value.trim();
                    const payload = {
                        card: document.getElementById('card').value,
                        url: document.getElementById('url').value,
                        amount: parseInt(document.getElementById('amount').value),
                        email: document.getElementById('email').value,
                        phone: document.getElementById('phone').value,
                        proxy: proxyValue ? proxyValue : null
                    };

                    const response = await fetch('/pay', {
                        method: 'POST',
                        headers: {
                            'Content-Type': 'application/json'
                        },
                        body: JSON.stringify(payload)
                    });

                    const data = await response.json();
                    if (response.ok) {
                        output.textContent += '\\n[SUCCESS] Simulation Finished successfully.\\n\\n';
                        output.textContent += `Payment ID: ${data.payment_id}\\n`;
                        output.textContent += `Status: ${data.status}\\n\\n`;
                        output.textContent += `Logs:\\n${data.logs.map(l => '> ' + l).join('\\n')}\\n\\n`;
                        output.textContent += `Raw Response: ${data.response}`;
                    } else {
                        output.textContent += `\\n[ERROR] simulation failed: ${data.detail || JSON.stringify(data)}`;
                    }
                } catch (err) {
                    output.textContent += `\\n[ERROR] Request failed: ${err.message}`;
                } finally {
                    btn.disabled = false;
                    btn.textContent = 'Execute Simulation';
                }
            });
        </script>
    </body>
    </html>
    """
    return HTMLResponse(content=html_content)

if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8080))
    uvicorn.run("rzp:app", host="0.0.0.0", port=port, reload=True)
