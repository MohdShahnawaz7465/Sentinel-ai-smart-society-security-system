# Sentinel AI — Smart Society Security System

A Python desktop prototype for residential gate security, with face recognition, PIN-protected camera access, resident-approved visitor entry and separate Manager, Resident and Staff portals.

**Project status:** actively developed. Society-aware access checks and operational modules are implemented; full multi-society onboarding, storage isolation and recognition improvements remain in progress.

## Why Sentinel AI?

A society gate needs more than a face label. Visitor entry also depends on the destination flat, resident approval, blacklist status and the current entry/exit state. Sentinel combines these checks with gate workflows and role-specific interfaces.

## Features

- Separate Manager, Resident, Security Staff and Service Staff workflows.
- Society selection by name/unique ID, followed by a shared Society PIN and individual account login.
- A front-screen gate camera launcher protected by a separate Gate Camera PIN.
- Resident approval/rejection of visitor requests for the requested flat.
- Blacklist checks, visitor logs and entry/exit tracking.
- Staff attendance, gate shifts, patrols and incidents.
- Flat work assignments, complaints, maintenance payments and Emergency/SOS requests.
- Society documents with audience controls, acknowledgements and download history.
- Manager dashboards, date-filtered reports, CSV/PDF exports and audit history.
- Society ownership checks across implemented database adapters, including checks for linked records and transactional updates.

## Technology

| Area | Implementation |
|---|---|
| Language | Python; development environment uses Python 3.12.10 |
| Desktop UI | CustomTkinter with a shared theme |
| Database | SQLite |
| Face recognition | OpenCV LBPH (`opencv-contrib-python`) |
| Images | Pillow and NumPy |
| Charts | Matplotlib |
| QR passes | `qrcode` |
| Speech | `pyttsx3` |
| PDF reports | ReportLab |
| Configuration | `python-dotenv` |
| Tests | Python `unittest` and disposable SQLite fixtures |

## Recognition approach and current limits

The current recognition pipeline trains an LBPH recognizer from locally captured face images and uses a label-to-person mapping to resolve identities. Private datasets, identity labels and trained model files are excluded from this repository.

Recognition accuracy is still being improved. No measured accuracy figure or production-readiness claim is made. The current system has exhibited delayed detection and incorrect identity matches during development. A stronger recognition approach and society-specific datasets/models are planned after the remaining isolation work.

For visitors, a face match alone does not replace resident approval, blacklist checks or the relevant gate workflow.

## Project structure

```text
Sentinel-APP/
├── database/                 # Database adapters and ownership helpers
├── pages/                    # Role-specific desktop pages
├── security/                 # Security workflow components
├── ui/                       # Shared theme, dashboard and charts
├── utils/                    # Supporting utilities
├── tests/                    # Regression and isolation tests
├── main.py                   # Desktop application entry point
├── gate_camera.py            # PIN-protected recognition launcher
├── capture_faces.py          # Face capture workflow
├── train_model.py            # LBPH training workflow
├── recognize_face.py         # Recognition and gate workflow
├── startup_check.py          # Startup checks
├── final_project_audit.py    # Integration audit
└── requirements.txt          # Python dependencies
```

Runtime directories and databases are generated locally and are not included in the public source repository.

## Local setup on Windows

The project is developed on Windows with PowerShell. Use a fresh virtual environment after cloning.

```powershell
git clone https://github.com/MohdShahnawaz7465/Sentinel-ai-smart-society-security-system.git
Set-Location "Sentinel-ai-smart-society-security-system"

py -3.12 -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
```

Initialize the database and the current society foundation:

```powershell
.\venv\Scripts\python.exe -m database.create_database
.\venv\Scripts\python.exe -m database.society_db
.\venv\Scripts\python.exe main.py
```

Complete the initial Manager setup and society PIN configuration through the application. The Society PIN and Gate Camera PIN serve different purposes. Camera workflows require a working webcam and locally registered face data; no personal face data or pre-trained project model is supplied.

The current migration-stage portal guard can block access when more than one society is registered. Full multi-society onboarding is not enabled yet.

## Validation

Run the integration audit and regression tests from the project root:

```powershell
.\venv\Scripts\python.exe final_project_audit.py
.\venv\Scripts\python.exe -m unittest discover -s tests -v
```

Tests added during development cover society ownership, foreign-record rejection, linked identities, rollback behavior, duplicate requests, concurrent entry/exit operations, PIN separation, camera cleanup and account/audit workflows. Passing tests does not establish face-recognition accuracy.

## Data handling

The public repository contains source code and documentation. Local database files, account data, face images, trained models, identity mappings, visitor passes, payment proofs, logs and exports must remain outside version control.

Screenshots and assets are excluded by default until individually reviewed. Future demos should use fictional records and consenting participants. Operational database backups should be maintained separately from GitHub source backups.

## Roadmap

- [x] Role-specific portals and operational gate workflows.
- [x] Society registry, Society PIN and separate Gate Camera PIN foundation.
- [x] Society isolation for implemented operational modules, reports and Manager audit workflows.
- [ ] Society-specific settings, backups and data exports.
- [ ] Final query and attachment-storage isolation audit.
- [ ] Society-specific face datasets, models and labels.
- [ ] Complete new-society registration and Manager onboarding.
- [ ] End-to-end multi-society validation.
- [ ] Recognition accuracy evaluation and a stronger face-recognition approach.
- [ ] Reviewed screenshots and a demonstration video using fictional data.

## Author

**Mohd Shahnawaz** — B.Tech CSE/IT student, building practical Python and AI projects.

[GitHub profile](https://github.com/MohdShahnawaz7465)
