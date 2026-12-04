# AI Visual Compliance System (CV-NLP RAG)

![Python](https://img.shields.io/badge/python-3.9+-blue.svg)
![YOLOv8](https://img.shields.io/badge/YOLO-v8-yellow.svg)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688.svg)
![Next.js](https://img.shields.io/badge/UI-Next.js-black.svg)
![Gemini](https://img.shields.io/badge/AI-Google_Gemini-orange.svg)

<div align="center">
  <img src="docs/github_banner.png" alt="AI Visual Compliance System Banner" width="800"/>
</div>

Workplace safety monitoring that sees a photo or camera frame, checks it against the company's own safety policy, and writes a reviewable compliance report.

A custom YOLOv8 model detects PPE (hard hats). A RAG pipeline retrieves the matching policy text. Google Gemini turns those two inputs into an explainable verdict. Safety officers confirm or dismiss each incident from a multi-tenant dashboard.

## What you can do

- **Detect PPE violations** on an uploaded image, with optional safe-zone polygons and face blurring.
- **Ground the verdict in policy.** Upload a company PDF or TXT manual. Retrieval uses Chroma and `all-MiniLM-L6-v2` embeddings, then Gemini writes the report.
- **Review incidents.** Each detection is logged per company. Officers mark it `CONFIRMED_VIOLATION` or `DISMISSED_FALSE_ALARM`.
- **Run it as separate companies.** Login is JWT. Passwords are Argon2 hashes. Logs, policies, alerts, and camera streams stay inside the signed-in tenant.
- **Automate follow-up.** Webhook and email alerts, scheduled compliance reports, and polled camera streams.
- **Ask the agent.** Send a question plus the detection list and get a policy-backed answer.

The product UI is the Next.js console (`frontend/`). `app.py` is the earlier Streamlit interface and still runs against the same engines.

## Architecture

```
Image or camera frame
        │
        ▼
  CV engine (YOLOv8, best.pt)
        │  workers, equipment, confidence
        ▼
  RAG engine (Chroma + safety manuals)
        │  relevant policy chunks
        ▼
  NLP engine (Gemini)
        │  compliance report
        ▼
  SQLite incidents  →  review queue, alerts, scheduled reports
        ▲
        │
  Next.js console  ──JWT──►  FastAPI
```

| Piece | Role | Code |
| :--- | :--- | :--- |
| Eyes | Detect people and helmets, optional safe zones and face blur | `cv_engine.py` |
| Memory | Chunk PDF/TXT policies and retrieve the relevant passages | `rag_engine.py` |
| Brain | Write the compliance report from detections plus policy context | `nlp_engine.py` |
| API | Auth, analysis, reviews, policies, alerts, reports, streams | `api.py` |
| Records | Tenants, users, incidents, screenshots | `database.py` |
| Console | Analyze, review queue, policy RAG, automations | `frontend/` |

## Stack

| Component | Technology |
| :--- | :--- |
| Computer vision | YOLOv8 (Ultralytics), OpenCV |
| Generative AI | Google Gemini (`gemini-2.5-flash`, fallback `gemini-2.5-flash-lite`) |
| RAG | LangChain, HuggingFace `all-MiniLM-L6-v2`, Chroma |
| API | FastAPI, JWT (HS256), Argon2 |
| Dashboard | Next.js, React, TypeScript |
| Legacy UI | Streamlit (`app.py`) |
| Database | SQLite (`incidents.db`) |

## Run it locally

### Prerequisites

- Python 3.9+
- Node.js 20+
- Git
- The trained weights file `best.pt` in the project root. If it is missing, the API falls back to the default YOLO model.

### 1. Clone

```bash
git clone https://github.com/bilalahmed251/cv-nlp-rag-project.git
cd cv-nlp-rag-project
```

### 2. Python environment

`requirements.txt` covers the vision, RAG, and Streamlit stack. The API also needs the packages below.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate

pip install -r requirements.txt
pip install fastapi uvicorn python-multipart pyjwt argon2-cffi pandas google-genai
```

### 3. Environment

Create `.env` in the project root. `.env` is gitignored.

```env
GEMINI_API_KEY=your_gemini_api_key
JWT_SECRET=replace-with-a-random-string-at-least-32-characters
```

Optional:

```env
GEMINI_MODEL=gemini-2.5-flash
GEMINI_FALLBACK_MODEL=gemini-2.5-flash-lite
SMTP_HOST=smtp.example.com
SMTP_PORT=587
SMTP_USER=
SMTP_PASSWORD=
SMTP_FROM=
REPORT_INTERVAL_HOURS=24
STREAM_POLL_SECONDS=15
STREAM_POLL_FRAMES=30
```

`JWT_SECRET` must be at least 32 characters. The API refuses to issue tokens without it.

### 4. Start the API

```bash
uvicorn api:app --reload --host 127.0.0.1 --port 8000
```

The first startup creates `incidents.db`, the screenshots folder, and a demo tenant named `Demo Construction Company`.

### 5. Create the first admin

In a second terminal, with the virtualenv active and the API already started once:

```bash
python create_initial_admin.py
```

This only runs while the users table is empty. Password minimum is 12 characters. To replace that password later:

```bash
python reset_admin_password.py
```

### 6. Start the dashboard

```bash
cd frontend
npm install
npm run dev
```

Open [http://127.0.0.1:3000](http://127.0.0.1:3000). The API allows that origin. Sign in with the admin you just created.

To point the dashboard at another API host, set `NEXT_PUBLIC_API_URL` before `npm run dev` (default is `http://127.0.0.1:8000`).

### Optional Streamlit UI

```bash
streamlit run app.py
```

That UI is at [http://localhost:8501](http://localhost:8501). It can take a Gemini key from `.env` or from the page itself. It does not use the JWT login used by the Next.js console.

## Dashboard

| Tab | What it does |
| :--- | :--- |
| Analyze & Inspect | Upload an image, optional safe zone and face blur, read the Gemini report |
| Review Queue | Confirm or dismiss pending incidents |
| Policy RAG | Upload a PDF or TXT policy and ask questions against it |
| Automations | Alert webhook/email, generate a compliance report, add or pause camera streams |

## API surface

All routes except login require `Authorization: Bearer <token>`.

| Method | Path | Purpose |
| :--- | :--- | :--- |
| `POST` | `/api/auth/login` | Email and password, returns a JWT |
| `POST` | `/api/analyze` | Image upload plus optional query, safe zone, and face blur |
| `GET` | `/api/logs` | Recent incidents for this tenant |
| `GET` | `/api/reviews/pending` | Incidents waiting for an officer |
| `POST` | `/api/reviews/{incident_id}` | Confirm or dismiss |
| `POST` | `/api/ask-agent` | Question plus detection list |
| `POST` | `/api/policies/upload` | Add a PDF or TXT policy for this tenant |
| `GET` / `PUT` | `/api/automation/alerts/settings` | Webhook, email, cooldown |
| `GET` | `/api/automation/alerts/logs` | Delivery history |
| `POST` | `/api/automation/reports/generate` | Build a compliance report |
| `GET` | `/api/automation/reports` | List saved reports |
| `GET` / `POST` | `/api/automation/streams` | List or add a camera stream |
| `POST` | `/api/automation/streams/{id}/toggle` | Enable or pause a stream |
| `DELETE` | `/api/automation/streams/{id}` | Remove a stream |

## Tests

Tenant isolation and the main API flows are covered in `tests/test_api_and_isolation.py`. The test process skips model load and background workers.

```bash
pip install pytest
pytest tests/test_api_and_isolation.py
```

## Model

The PPE weights (`best.pt`) were trained with Ultralytics YOLOv8. The notebook is [`training/Project_Training.ipynb`](training/Project_Training.ipynb).

- Base: YOLOv8 Nano (`yolov8n.pt`), 50 epochs, AdamW, `imgsz=640`.
- Full retrain is about 8 minutes on a Colab T4.
- Reported overall metrics: mAP50 `0.85`, precision `0.93`, F1 `0.82` at confidence `0.444`.
- Known limit: `NoHelmet` recall is about `0.58–0.73` on a small test set. At the default confidence, precision is about `0.96` and recall about `0.58`.
- For a safety audit, a missed violation costs more than a false alarm. A confidence threshold around `0.35–0.40` raises `NoHelmet` recall.

A later training pass can move to `yolov8s` or 100 epochs with harder negatives if recall needs to clear `0.85`.

## Dataset

Training used the **Hard Hat Detection** dataset (`hard-hat-detection-4iltu`) on [Roboflow Universe](https://universe.roboflow.com/melnikdm/hard-hat-detection-4iltu/dataset/10), shared by **melnikdm** under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

## Roadmap

- [x] Persistent vector storage with Chroma
- [x] Next.js console (analyze, review, policy RAG, automations)
- [x] Tenant login and API tests
- [ ] Docker image for the API and dashboard
- [ ] Move incidents and screenshots off the local SQLite file for a multi-instance deploy

---

*Developed by **Bilal Ahmed***
