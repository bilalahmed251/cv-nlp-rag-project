<div align="center">

# AI Visual Compliance System

**See a worksite. Check the company safety policy. Write a report an officer can review.**

[![Python](https://img.shields.io/badge/Python-3.9+-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![YOLOv8](https://img.shields.io/badge/YOLOv8-PPE%20detection-111111?logo=yolo&logoColor=white)](https://github.com/ultralytics/ultralytics)
[![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Next.js](https://img.shields.io/badge/Next.js-dashboard-000000?logo=nextdotjs&logoColor=white)](https://nextjs.org/)
[![Gemini](https://img.shields.io/badge/Gemini-2.5%20Flash-8E75B2?logo=googlegemini&logoColor=white)](https://ai.google.dev/)

<img src="docs/github_banner.png" alt="AI Visual Compliance System" width="100%"/>

<br/>

A photo or camera frame goes through a custom YOLOv8 model, a Chroma policy search, and Gemini. The Next.js console keeps each company's incidents, reviews, and alerts separate.

</div>

<br/>

## What it does

| | | |
| :--- | :--- | :--- |
| **Detect** | **Explain** | **Review** |
| Hard hats and people on an uploaded image or a polled camera. Optional safe-zone polygons and face blur. | Retrieves the company's own PDF or TXT policy, then Gemini writes the compliance verdict. | Officers confirm a real violation or dismiss a false alarm. Logs never leave that tenant. |
| **Sign in** | **Alert** | **Ask** |
| JWT login and Argon2 passwords. One database, many companies. | Webhook or email when a violation is logged, plus a scheduled compliance report. | Ask a question against the detections and the policy text. |

The product UI is `frontend/`. `app.py` is the older Streamlit screen and still uses the same three engines.

## How a frame becomes a report

```text
camera or photo
      │
      ▼
YOLOv8  ·  who is missing a helmet
      │
      ▼
Chroma  ·  the matching policy lines
      │
      ▼
Gemini  ·  the written verdict
      │
      ▼
SQLite  ·  review queue, alerts, reports
```

| Piece | File | Job |
| :--- | :--- | :--- |
| Eyes | `cv_engine.py` | YOLOv8 detections, safe zones, face blur |
| Memory | `rag_engine.py` | Chunk policies, embed with `all-MiniLM-L6-v2`, search Chroma |
| Brain | `nlp_engine.py` | Gemini report from detections plus policy context |
| API | `api.py` | Login, analysis, reviews, uploads, automations |
| Records | `database.py` | Tenants, users, incidents, screenshots |
| Console | `frontend/` | Analyze, review queue, policy RAG, automations |

## Stack

| Layer | Choice |
| :--- | :--- |
| Vision | Ultralytics YOLOv8, OpenCV |
| Model | `gemini-2.5-flash`, fallback `gemini-2.5-flash-lite` |
| Retrieval | LangChain, HuggingFace embeddings, Chroma |
| API | FastAPI, JWT, Argon2 |
| UI | Next.js, React, TypeScript |
| Older UI | Streamlit (`app.py`) |
| Storage | SQLite (`incidents.db`) |

## Run it

You need Python 3.9+, Node.js 20+, and `best.pt` in the project root. If the weights file is missing, the API falls back to the default YOLO model.

**1. Clone and install**

```bash
git clone https://github.com/bilalahmed251/cv-nlp-rag-project.git
cd cv-nlp-rag-project
python -m venv .venv
```

Windows: `.venv\Scripts\activate`  
macOS/Linux: `source .venv/bin/activate`

```bash
pip install -r requirements.txt
pip install fastapi uvicorn python-multipart pyjwt argon2-cffi pandas google-genai
```

**2. Secrets**

Create a gitignored `.env` in the project root.

```env
GEMINI_API_KEY=your_gemini_api_key
JWT_SECRET=replace-with-a-random-string-at-least-32-characters
```

`JWT_SECRET` must be at least 32 characters. Optional: `GEMINI_MODEL`, `GEMINI_FALLBACK_MODEL`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `REPORT_INTERVAL_HOURS`, `STREAM_POLL_SECONDS`, `STREAM_POLL_FRAMES`.

**3. API, admin, dashboard**

```bash
uvicorn api:app --reload --host 127.0.0.1 --port 8000
```

Leave that running. In a second terminal:

```bash
python create_initial_admin.py
cd frontend
npm install
npm run dev
```

Open [http://127.0.0.1:3000](http://127.0.0.1:3000) and sign in. The API only allows that origin. Another API host goes in `NEXT_PUBLIC_API_URL` (default `http://127.0.0.1:8000`).

`create_initial_admin.py` runs once, while the users table is empty. Passwords need 12 characters. Later: `python reset_admin_password.py`.

The older screen is `streamlit run app.py` at [http://localhost:8501](http://localhost:8501). It does not use the dashboard login.

## Dashboard

| Tab | Use it for |
| :--- | :--- |
| Analyze & Inspect | Upload an image, set a safe zone, blur faces, read the report |
| Review Queue | Confirm or dismiss pending incidents |
| Policy RAG | Upload a PDF or TXT manual and ask questions |
| Automations | Alerts, compliance reports, camera streams |

## API

Every route except login needs `Authorization: Bearer <token>`.

| | | |
| :--- | :--- | :--- |
| `POST /api/auth/login` | `POST /api/analyze` | `GET /api/logs` |
| `GET /api/reviews/pending` | `POST /api/reviews/{id}` | `POST /api/ask-agent` |
| `POST /api/policies/upload` | `GET/PUT /api/automation/alerts/settings` | `GET /api/automation/alerts/logs` |
| `POST /api/automation/reports/generate` | `GET /api/automation/reports` | `GET/POST /api/automation/streams` |

Stream pause is `POST /api/automation/streams/{id}/toggle`. Remove a stream with `DELETE /api/automation/streams/{id}`.

## Tests

```bash
pip install pytest
pytest tests/test_api_and_isolation.py
```

Those tests skip the model load and the background workers, and they check that one company cannot read another's incidents.

## Model

Trained in [`training/Project_Training.ipynb`](training/Project_Training.ipynb): YOLOv8 Nano, 50 epochs, AdamW, image size 640. A full retrain is about 8 minutes on a Colab T4.

| mAP50 | Precision | F1 | Confidence |
| :---: | :---: | :---: | :---: |
| 0.85 | 0.93 | 0.82 | 0.444 |

`NoHelmet` recall on the small test set is about 0.58–0.73. At the default confidence, precision is about 0.96 and recall about 0.58. A threshold around 0.35–0.40 catches more missing helmets. A later pass can move to `yolov8s` or 100 epochs if recall needs to clear 0.85.

Training data is the Hard Hat Detection set (`hard-hat-detection-4iltu`) on [Roboflow Universe](https://universe.roboflow.com/melnikdm/hard-hat-detection-4iltu/dataset/10), by **melnikdm**, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

## Roadmap

- [x] Chroma for saved policy vectors
- [x] Next.js console
- [x] Tenant login and API tests
- [ ] Docker for the API and the dashboard
- [ ] Move incidents and screenshots off the single SQLite file

<div align="center">

*Developed by **Bilal Ahmed***

</div>
