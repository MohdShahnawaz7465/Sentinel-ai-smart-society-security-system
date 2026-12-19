# Sentinel AI — Smart Residential Society Security System

A full-stack residential security and society operations platform featuring **YuNet + SFace 128-D deep face recognition**, a **FastAPI Mobile/Web Resident Companion**, **PIN-protected gate camera & QR guest passes**, **multi-society data isolation**, and a clean **Upstream White SaaS** desktop interface across Manager, Resident, and Security/Service Staff portals.

---

## System Architecture

```mermaid
flowchart TB
    subgraph Clients["Client Interfaces"]
        D["Desktop Application<br/>(CustomTkinter • main.py)"]
        M["Mobile / Web Resident Companion<br/>(HTML5/JS • api/static/index.html)"]
        G["Gate Camera Engine<br/>(PIN-Protected • gate_camera.py)"]
    end

    subgraph Backend["Application & AI Services"]
        API["FastAPI Companion Server<br/>(api/server.py • HMAC Auth)"]
        AI["Face Recognition Pipeline<br/>(YuNet + SFace 128-D / LBPH Fallback)"]
        QR["Digital Guest Pass Engine<br/>(gate_pass/generate_qr.py & scan_qr.py)"]
    end

    subgraph Data["Society-Isolated Persistence"]
        CTX["ContextVar Session & Ownership Guard<br/>(society_session.py • sentinel_society_records)"]
        DB[("SQLite Database<br/>(society.db • 59 Tables)")]
        FS["Scoped Storage<br/>(dataset/, trainer1/, models/, gate_pass/)"]
    end

    D --> CTX
    M <-->|"REST + Bearer Token"| API
    API --> CTX
    API --> QR
    G --> AI
    G --> CTX
    D --> QR
    CTX --> DB
    AI --> FS
    QR --> FS
```

---

## Major Capabilities & Upgrades

- **Upstream White SaaS Desktop UI**:
  - Clean light-mode design system ([ui/theme.py](ui/theme.py)) with `#F8FAFC` slate canvas, `#FFFFFF` elevated cards, `1px #E2E8F0` hairline borders, `#0F172A` deep ink typography, custom Sentinel AI shield branding (`assets/sentinel_logo.png`, `assets/sentinel.ico`), active sidebar route highlighting, and responsive scrollable grids.
- **FastAPI Mobile & Web Resident Companion (`api/`)**:
  - Residents can access their flat portal from any phone or browser on the local network (`http://localhost:8000` or `http://<PC-IP>:8000`).
  - Supports Society PIN + Resident credential login with stateless **HMAC-SHA256** bearer tokens (`api/auth.py`), live gate visitor approvals/rejections, **Pre-Invite Guest (Instant 24h QR Pass)**, **Maintenance Complaints**, **Notices**, and **Emergency SOS** dispatch.
  - Can be launched directly from the Manager sidebar (`Start Mobile Web Portal`) or standalone via `run_companion_api.bat`.
- **Deep Face Recognition (YuNet + SFace 128-D)**:
  - Upgraded from Haar + LBPH to **OpenCV YuNet** CNN face detection and **SFace** 128-D deep embeddings (`security/sface_engine.py`) with cosine-similarity matching (`0.363` threshold), society-scoped prototype galleries (`sface_embeddings.npz`), automatic LBPH fallback, and non-blocking threaded voice feedback (`recognize_face.py`).
- **Multi-Society Data & Model Isolation**:
  - Supports multiple independent residential societies on one installation via `sentinel_societies`, `sentinel_society_records`, and `ContextVar`-scoped transactions (`database/society_session.py`), keeping residents, staff, visitors, logs, reports, and trained face datasets strictly partitioned.
- **Role-Specific Portals & Gate Workflows**:
  - **Society Manager**: Command Center dashboard, Matplotlib analytics, resident/staff/visitor registries, blacklist, shift/patrol management, document distribution, complaints, maintenance billing, CSV/PDF reports, and audit logs.
  - **Resident Portal**: Left-sidebar navigation with flat overview, family directory, guest pass history, visitor approvals, complaints, maintenance payments, documents, and Emergency SOS.
  - **Security & Service Staff Portal**: QR pass scanning, visitor verification, gate shift/patrol tracking, incident reporting, and assigned flat work orders.

---

## Technology Stack

| Layer | Technology |
| :--- | :--- |
| **Language** | Python 3.12 |
| **Desktop UI** | CustomTkinter (`5.2+`), Tkinter `ttk.Treeview`, Pillow (`PIL`) |
| **Mobile / Web Companion** | FastAPI, Uvicorn, Pydantic, HTML5/CSS3/Vanilla JS |
| **Computer Vision & AI** | OpenCV (`opencv-contrib-python`), YuNet CNN, SFace 128-D ONNX, LBPH fallback, NumPy |
| **Database** | SQLite (`society.db` — 59 relational & society-ownership tables) |
| **Analytics & Reporting** | Matplotlib (`FigureCanvasTkAgg`), ReportLab (PDF), CSV/Excel |
| **QR & Audio** | `qrcode`, OpenCV `QRCodeDetector`, `pyttsx3` (threaded) |
| **Testing & Audit** | Python `unittest`, disposable SQLite test fixtures, `final_project_audit.py` |

---

## Project Structure

```text
Sentinel-APP/
├── api/                        # FastAPI Resident Companion backend & mobile web UI
│   ├── auth.py                 # Stateless HMAC-SHA256 bearer session tokens
│   ├── server.py               # REST API endpoints & static web host
│   └── static/index.html       # Mobile-responsive Upstream White SaaS web portal
├── assets/                     # Brand assets (sentinel_logo.png, sentinel.ico)
├── database/                   # 72 database adapters & multi-society isolation helpers
├── gate_pass/                  # QR Guest Pass generator, camera scanner & viewer
├── models/                     # OpenCV Zoo YuNet & SFace ONNX weights (gitignored)
├── pages/                      # Role-specific desktop screens (70 modules)
├── security/                   # SFace engine, AI security engine, alerts & trackers
├── tests/                      # 36 unit & multi-society isolation test modules
├── ui/                         # Shared theme, Command Center dashboard & analytics
├── utils/                      # Logging & exception handling utilities
├── main.py                     # Desktop application entry point
├── gate_camera.py              # PIN-protected live gate recognition launcher
├── train_model.py              # Society-scoped LBPH + SFace gallery trainer
├── recognize_face.py           # Hybrid YuNet/SFace + LBPH live gate recognition
├── seed_demo_data.py           # Safe fictional demo data seeder (--dry-run supported)
├── final_project_audit.py      # Syntax, import, DB integrity & isolation audit
├── run_sentinel.bat            # Desktop app launcher
├── run_companion_api.bat       # Resident Companion API & Web server launcher
└── requirements.txt            # Python dependencies
```

---

## Setup & Launch Instructions (Windows PowerShell)

### 1. Environment Setup
```powershell
py -3.12 -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
```

Initialize the database foundation (if starting from a fresh checkout):
```powershell
.\venv\Scripts\python.exe -m database.create_database
.\venv\Scripts\python.exe -m database.society_db
```

### 2. Launching the Desktop Application
- **One-click**: Double-click **`Run Sentinel AI.bat`** on the Desktop (or `run_sentinel.bat` inside `Sentinel-APP`).
- **CLI**:
  ```powershell
  .\venv\Scripts\python.exe main.py
  ```

### 3. Launching the Mobile/Web Resident Companion
- **From Desktop App**: Log in to the Manager Portal and click **`Start Mobile Web Portal`** in the left sidebar.
- **One-click Batch**: Double-click **`run_companion_api.bat`**.
- **CLI**:
  ```powershell
  .\venv\Scripts\python.exe -m uvicorn api.server:app --host 0.0.0.0 --port 8000
  ```
- Open **`http://localhost:8000`** on your PC, or **`http://<YOUR-PC-IP>:8000`** on a phone connected to the same Wi-Fi network.

### 4. Training Face Recognition (LBPH + SFace Embeddings)
```powershell
.\venv\Scripts\python.exe train_model.py --society-id 1
```

### 5. Seeding Optional Demo Data
```powershell
.\venv\Scripts\python.exe seed_demo_data.py --dry-run
.\venv\Scripts\python.exe seed_demo_data.py
```

---

## Validation & Audit

Run the full integration audit and unit test suite from the project root:

```powershell
.\venv\Scripts\python.exe final_project_audit.py
.\venv\Scripts\python.exe -m unittest discover -s tests -v
```

---

## Data Privacy & Security Notes

- Local databases (`*.db`), ONNX model weights (`models/*.onnx`), face datasets (`dataset/`), trained galleries (`trainer1/`), QR passes (`gate_pass/`), logs, backups, and exports are excluded via `.gitignore`.
- Society selection (`Society PIN`) and Gate Camera control (`Gate Camera PIN`) enforce separate PIN credentials, and all resident/staff/manager passwords use salted `PBKDF2-SHA256` (`310,000` iterations).

---

## Author

**Mohd Shahnawaz** — B.Tech CSE/IT  
[GitHub Profile](https://github.com/MohdShahnawaz7465)
