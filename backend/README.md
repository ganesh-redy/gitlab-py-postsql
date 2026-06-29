# Username / Age / Email App — Frontend + Flask + GCP Cloud SQL (PostgreSQL)

Two independent pieces:
- `frontend/` — plain HTML/CSS/JS, calls the backend over `fetch()`
- `backend/` — Flask API that validates input and writes to PostgreSQL on Cloud SQL

```
project/
├── frontend/
│   ├── index.html
│   ├── style.css
│   └── script.js
└── backend/
    ├── app.py
    ├── requirements.txt
    └── .env.example
```

## 1. Set up Cloud SQL (PostgreSQL) on GCP

If you don't already have an instance:

```bash
gcloud sql instances create my-postgres-instance \
  --database-version=POSTGRES_15 \
  --tier=db-f1-micro \
  --region=us-central1

gcloud sql databases create appdb --instance=my-postgres-instance

gcloud sql users set-password postgres \
  --instance=my-postgres-instance \
  --password=your-db-password
```

Get the instance connection name (you'll need it):

```bash
gcloud sql instances describe my-postgres-instance --format="value(connectionName)"
# -> my-gcp-project:us-central1:my-postgres-instance
```

## 2. Backend setup

```bash
cd backend
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env            # then edit .env with your real values
```

**Choose ONE connection mode in `.env`:**

- **Cloud SQL Connector (recommended)** — set `INSTANCE_CONNECTION_NAME`. No proxy needed; works on Cloud Run/GCE/GKE out of the box using the attached service account, or locally after `gcloud auth application-default login`.
- **Cloud SQL Auth Proxy / public IP** — leave `INSTANCE_CONNECTION_NAME` unset, and instead set `DB_HOST`/`DB_PORT`. If using the proxy:

  ```bash
  ./cloud-sql-proxy my-gcp-project:us-central1:my-postgres-instance --port 5432
  ```

Load the env vars and run:

```bash
export $(grep -v '^#' .env | xargs)   # or use python-dotenv / your shell's preferred method
python app.py
```

The app creates the `users` table automatically on startup (`init_db()`). You should see:

```
* Running on http://0.0.0.0:5000
```

Test it:

```bash
curl -X POST http://127.0.0.1:5000/api/users \
  -H "Content-Type: application/json" \
  -d '{"username":"jane_doe","age":28,"email":"jane@example.com"}'

curl http://127.0.0.1:5000/api/users
```

## 3. Frontend setup

The frontend is fully static — no build step.

1. Open `frontend/script.js` and confirm `API_BASE_URL` points at your backend
   (`http://127.0.0.1:5000` locally, or your deployed Cloud Run URL in production).
2. Serve it any static way you like, e.g.:

   ```bash
   cd frontend
   python -m http.server 8080
   ```
3. Visit `http://127.0.0.1:8080` and submit the form.

Because frontend and backend are on different origins, `flask-cors` (already enabled in `app.py`) handles CORS. For production, restrict it:

```python
CORS(app, origins=["https://your-frontend-domain.com"])
```

## 4. How uniqueness on email works

- DB level: `email VARCHAR(255) NOT NULL UNIQUE` — the real guarantee, safe under concurrent requests.
- App level: inserting a duplicate raises a unique-violation error, which the backend catches and returns as `409 Conflict` with a clear message — shown inline under the Email field on the frontend.

## 5. Deploying (brief pointers)

- **Backend** → Cloud Run is a natural fit:
  ```bash
  gcloud run deploy user-api \
    --source backend/ \
    --region us-central1 \
    --add-cloudsql-instances my-gcp-project:us-central1:my-postgres-instance \
    --set-env-vars DB_USER=postgres,DB_NAME=appdb,INSTANCE_CONNECTION_NAME=my-gcp-project:us-central1:my-postgres-instance \
    --set-secrets DB_PASS=db-password:latest
  ```
  (Store `DB_PASS` in Secret Manager rather than as plain env var in real deployments.)
- **Frontend** → any static host (Cloud Storage + CDN, Firebase Hosting, Netlify, etc.). Just update `API_BASE_URL` to the deployed backend URL.
