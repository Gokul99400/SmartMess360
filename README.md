# Smart Mess 360 — Stage 1 Foundation

Production-oriented college mess management system built with **Vanilla HTML5/CSS3/JS**, **FastAPI**, **PostgreSQL 16**, **SQLAlchemy 2.0**, and **Alembic**.

## Project Structure

```text
SmartMess360/
├── frontend/
│   ├── index.html          # System status dashboard UI
│   ├── styles.css          # Responsive mobile-first CSS
│   └── app.js              # Fetch client calling /api/v1/health
├── backend/
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py         # FastAPI app, CORS, lifespan, /api/v1/health
│   │   ├── config.py       # Pydantic BaseSettings reading .env
│   │   └── database.py     # SQLAlchemy engine, SessionLocal, Base, DB ping helper
│   ├── alembic/            # Alembic migration environment
│   ├── tests/
│   │   └── test_health.py  # Pytest tests for /api/v1/health
│   ├── alembic.ini
│   └── requirements.txt
├── docker-compose.yml      # PostgreSQL 16 mapped to host port 5440
├── .env.example            # Environment variable template
├── .gitignore
└── README.md
```

## Windows PowerShell Setup & Run Guide

### 1. Create `.env` from template

From `SmartMess360/`:

```powershell
Copy-Item .env.example .env
```

Update the values in `.env` if needed (especially `JWT_SECRET`, `BARCODE_PEPPER`, and `POSTGRES_PASSWORD` / `DATABASE_URL`).

### 2. Start PostgreSQL 16 (Port 5440)

```powershell
docker compose up -d
```

Verify the container is healthy:

```powershell
docker compose ps
```

### 3. Set up Backend Virtual Environment & Dependencies

From `SmartMess360\backend`:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 4. Run Database Migrations & Seed Default Users

From `SmartMess360\backend` (with `.venv` activated):

```powershell
alembic upgrade head
python -m app.seed
```

Default seeded accounts (development only):
- Admin: `admin` / `Admin@12345`
- Staff: `staff1` / `Staff@12345`

### 5. Run Backend API (Port 8000)

From `SmartMess360\backend` (with `.venv` activated):

```powershell
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Endpoints:
- Health Check: `http://localhost:8000/api/v1/health`
- Swagger UI: `http://localhost:8000/docs`

### 6. Run Frontend Static Server (Port 5500)

From `SmartMess360\` in a separate PowerShell terminal:

```powershell
py -m http.server 5500 --directory frontend
```

Pages:
- System Health: `http://localhost:5500/index.html`
- Login: `http://localhost:5500/login.html`
- Dashboard: `http://localhost:5500/dashboard.html`

### 7. Phone Camera Scanning via Android USB Port Forwarding

Browsers require a secure context (`https://` or `http://localhost`) to grant camera permissions (`getUserMedia`). Use Android USB port forwarding so your phone opens `http://localhost:5500` directly over USB:

1. Connect your Android phone via USB with **USB Debugging** enabled, then run from PowerShell:
   ```powershell
   adb reverse tcp:5500 tcp:5500
   adb reverse tcp:8000 tcp:8000
   ```
   *(Alternatively, in desktop Chrome open `chrome://inspect/#devices` and configure Port Forwarding for `5500 -> localhost:5500` and `8000 -> localhost:8000`.)*
2. Open Chrome on the connected phone and navigate to:
   - `http://localhost:5500/login.html`
3. Open the **Scanner** tab, tap **Start Camera**, grant camera permission, switch lenses with **Camera Lens** if needed, or toggle **Flashlight** on rear cameras.

### 8. Run Tests

From `SmartMess360\backend` (with `.venv` activated):

```powershell
pytest -v
```
