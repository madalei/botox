# Botox


## 🚀 How to run project

Botox is a FastAPI (web framework for APIs) Application running on a async-friendly Uvicorn server

To install dependencies

Python 3.12 is required, not more for pytest at the moment

``python -m venv venv``

``source .venv/bin/activate``

``pip install --upgrade pip``

``pip install -r requirements.txt``


### Run the backend app

``cd backend``

``source venv/bin/activate``

``uvicorn app.main:app --reload``

Server should run at `http://127.0.0.1:8000/`

Interactive doc `http://127.0.0.1:8000/docs` 

### Run tests

`cd backend && pip install -r requirements-dev.txt && pytest`


### Run the frontend app

The backoffice is a React + TypeScript app built with Vite, styled with Tailwind CSS + shadcn/ui, and fetching the API with TanStack Query. Node 20+ is required.

``cd frontend``

``npm install``

``npm run dev``

Frontend should run at `http://localhost:5173/` and calls the backend at `http://localhost:8000` by default.
To target another backend (e.g. Docker on port 8001), create `frontend/.env.local` with `VITE_API_URL=http://localhost:8001`.
To also reach the production API from the **Local / Serveur** switch of the header, add
`VITE_SERVER_API_URL=https://<server ip>/botox` to `frontend/.env.local` (not committed). The server must run the latest
backend: on an older one the interface blocks bot launches (it would ignore `paper_trading` and create real bots).
The backend only accepts browser calls from origins listed in `CORS_ORIGINS` (default `http://localhost:5173`).

The **Bots** tab starts with the current balance of the Coinbase account (`GET /wallet`, every currency valued at
its last EUR price; read-only, also with `USE_SANDBOX=True`). The backend records the wallet value every hour
(`WALLET_SNAPSHOT_INTERVAL` seconds, 0 = off, table `wallet_snapshots`): the **Reporting** tab charts it
(`GET /wallet/history`). That value includes deposits, withdrawals and manual trades, not only the bots.

Fees: each real order is read back on Coinbase to store the fee actually paid and the real fill price; simulated
orders get an estimated fee at the account taker rate. The **Reporting** tab shows the Coinbase fee tier
(`GET /fees/summary`), the fee of each order (≈ when estimated) and exports every order with its fee as CSV
(`GET /orders/export.csv`, `;` separator).

The **Reporting** tab (`/#reporting`) follows the bots, simulated and real ones apart (and per quote currency, EUR and
USDT are never added up): realized P&L of closed trades net of estimated fees (0.6 % per side), open positions valued
at the current price, cumulative P&L chart, results per bot and the order history, served by `GET /reporting`.

The **Backtests** tab (`/#backtests`) shows the backtest reports of `backend/tests/backtests/reports/` (walk-forward
validations with charts, and the text output of every backtest), served by `GET /reports`. Backtests run locally, so
the tab is empty on the server unless reports are copied there (folder set by `REPORTS_DIR`).

The **Bots** tab launches bots (strategy, crypto, **Paper trading** switch: simulated orders, never sent to Coinbase;
on by default), lists the running ones with their mode and open position, stops them, lists every bot of the database (stopped ones included), restarts or deletes them (`DELETE /bots/{id}`: a bot with real executed orders is archived instead, its orders are kept). The header badge shows the
server mode (`GET /system/status`: `USE_SANDBOX=True` makes every bot simulated). The **Mémo** tab (`/#guide`) is
the user guide: where the project stands, paper trading step by step, the interface and the API.

Add a shadcn/ui component: ``npx shadcn@latest add <component>`` (e.g. `dialog`, `select`)


### Start the Database

Botox use a PosgreSQL database

How to have a postgresql db?

``brew install postgresql@14``

``brew services start postgresql@14``
`` psql --version ``

#### Access the PostgreSQL command-line interface: 
``psql postgres`` or `psql -U your_user -d postgres`

#### when running from docker

 Dumps will appear in ./backups/botox_2026-03-11.sql.gz on the host, rotated daily at 02:00 UTC, kept for 30 days.                         
                                                                                                                                            
 To restore a dump manually:                                                                                                               
  `gunzip -c backups/botox_2026-03-11.sql.gz | docker compose exec -T db psql -U botox_user -d botox`        


### The .env file

about ROOT_PATH variable:

When nginx receives https://46.224.199.1/botox/docs, it strips /botox/ and forwards   
  just /docs to FastAPI (because of the trailing slash in proxy_pass).                
                                                                                        
  FastAPI receives /docs and renders Swagger — but Swagger then tries to fetch the API  
  definition at /openapi.json (absolute path, no /botox/ prefix). That request hits     
  nginx, which doesn't match any location block → 404.                                  
                  
  root_path tells FastAPI "you're mounted under /botox", so Swagger requests            
  /botox/openapi.json instead → nginx forwards it correctly → works.
                                                                                        
  Browser → https://46.224.199.1/botox/docs                                             
  nginx   → strips /botox/ → forwards /docs to FastAPI :8001                            
  FastAPI → renders Swagger, but Swagger fetches /openapi.json  ← wrong, 404            
                                                                                        
  With root_path=/botox:                                                                
  FastAPI → renders Swagger, Swagger fetches /botox/openapi.json ← correct, 200    

### Coinbase API key

Created on the Coinbase Developer Platform (https://portal.cdp.coinbase.com, API keys → Secret API keys), signed in
with the Coinbase account that holds the funds. Use two keys:

| Key | Permissions | IP allowlist | Where |
|---|---|---|---|
| local | **View** only: the local backend can read the balance but never place a real order | none (home IP changes) | `backend/.env` |
| server | **View + Trade** | the server IP | root `.env` of the server (read by docker compose) |

Never enable **Transfer** (withdrawals). Signature algorithm: **Ed25519** (tested; ECDSA also works). Check that the
**View** permission is ticked: a key without it is accepted but every call fails with `Missing required scopes`.
The private key is shown once: keep the downloaded JSON (`id` / `name` and `privateKey` fields) in a password
manager, never in git.

In the `.env` file:

```
# Ed25519: key id and one-line base64 private key
COINBASE_API_KEY_NAME=<key id, e.g. 3c0f6a52-...>
COINBASE_API_PRIVATE_KEY=<base64 private key ending with ==>
# ECDSA: key name and PEM private key on one line with \n separators
# COINBASE_API_KEY_NAME=organizations/<org id>/apiKeys/<key id>
# COINBASE_API_PRIVATE_KEY="-----BEGIN EC PRIVATE KEY-----\nMHc...\n-----END EC PRIVATE KEY-----\n"
```

Currencies without a EUR pair (e.g. EURC) are valued through USDC in the wallet.

Check the key without placing any order (key format, permissions, balance, BTC/EUR price):

```
cd backend && python scripts/check_coinbase_key.py                                   # local key
docker compose exec backend python scripts/check_coinbase_key.py --role server       # on the server
```


### About Heztner server:

The server run Nginx reverse proxy and white list my IP address to access the app

Connect to server with `ssh botserver` @seealso ssh config for details

To restart App after changes, run 
```
git pull
docker compose up --build -d`
```

#### Swagger on heztner server

See ~/.ssh/config for the IP
```https://**.***.***.*/botox/docs```

#### Local Forward DB ports 

docker-compose file on server side should contain: 
``` 
ports:
- "5432:5432" # "host_port:container_port"
```

SSH config on local
```
Host botserver
HostName <your-server-ip>
User <your-user>
LocalForward 5434 localhost:5432
```
pgAdmin should be set to **localhost:5434.**

