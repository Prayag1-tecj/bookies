# 📚 Bookies

> **An AI-powered Book Mentor that transforms books into interactive
> conversations using Retrieval-Augmented Generation (RAG), semantic
> search, and Google Gemini.**

Bookies enables readers to upload books and interact with them through
natural language. Instead of relying on the language model's general
knowledge, Bookies retrieves the most relevant passages from the
uploaded document and uses them to generate grounded, context-aware
responses.

------------------------------------------------------------------------

## Live Demo

**Application:** https://bookies-nu.vercel.app

> **Note:** The backend is hosted on Render's free tier and may take up
> to a minute to wake up after inactivity.

## Features

-   JWT Authentication
-   Multi-format document upload (PDF, EPUB, DOCX, TXT)
-   Retrieval-Augmented Generation (RAG)
-   Semantic search inside PostgreSQL with pgvector
-   Google Gemini 2.5 Flash integration, with streamed answers
-   Uploads processed in the background, with progress
-   Book-specific workspaces
-   Persistent chat sessions
-   Markdown responses
-   Production deployment on Vercel, Render and Neon PostgreSQL

## Technology Stack

  Layer        Technologies
  ------------ ---------------------------------------
  Frontend     React, TypeScript, Vite, Tailwind CSS
  Backend      FastAPI, SQLAlchemy, Alembic
  Database     PostgreSQL + pgvector (Neon)
  AI           Google Gemini 2.5 Flash
  Embeddings   all-MiniLM-L6-v2 (fastembed, ONNX)
  Deployment   Vercel, Render

## Architecture

``` mermaid
flowchart TD
    React["React app (Vercel)"] -->|"JSON, streamed answers"| API["FastAPI (Render)"]
    subgraph Upload["Upload, in the background"]
        File["PDF, EPUB, DOCX, TXT"] --> Markdown --> Chunks --> Vectors["Vectors (MiniLM)"]
    end
    subgraph Question
        Search["Find the closest passages"] --> Gemini["Gemini 2.5 Flash"]
    end
    API --> Upload
    API --> Question
    Vectors --> DB[("PostgreSQL + pgvector (Neon)")]
    DB --> Search
```

## Project Structure

``` text
Bookies/
├── backend-fastapi/              the live API
├── frontend/                     the React app
├── evaluation/                   benchmarks and retrieval evaluation
├── bug-fixes/                    each bug: cause, fix and result
├── debugging-and-improvements/   measurements
├── docs/                         migration plan, deployment
└── backend/                      the first version (Django), no longer live
```

## Running Locally

### Backend

Needs Python 3.14 and a PostgreSQL database with pgvector.

``` bash
cd backend-fastapi
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
python -m alembic upgrade head
uvicorn app.main:app --reload
```

Fill in `.env` before the `alembic` line. Tests and Windows notes: [backend-fastapi/README.md](backend-fastapi/README.md).

### Frontend

``` bash
cd frontend
npm install
npm run dev
```

## Environment Variables

Backend:

``` env
DATABASE_URL=
DB_SSL_REQUIRE=True
SECRET_KEY=
GEMINI_API_KEY=
CORS_ALLOWED_ORIGINS=http://localhost:5173
```

Frontend:

``` env
VITE_API_BASE_URL=http://localhost:8000
```

## Engineering Highlights

-   End-to-end RAG pipeline
-   Semantic retrieval
-   Context-grounded LLM responses
-   One folder per feature (vertical slices)
-   Automated tests on every push (GitHub Actions)
-   Ownership-based authorization
-   Production deployment

## Results: Django → FastAPI + pgvector

The first version ran on Django. Since December 2026 the live backend is FastAPI, with vector search inside PostgreSQL. Measured with the same book, questions and laptop, on a local database:

| | Django | FastAPI + pgvector |
|---|---:|---:|
| Finding the relevant passages (median) | 750 ms | **15 ms** |
| Right passage found (25 labelled questions, same amount of text) | 60 % | **92 %** |
| Server peak memory | 1,884 MB | **374 MB** |
| PDF upload until ready | 22.4 s | **15.7 s** |
| EPUB, DOCX and TXT upload until ready | **9–10 s** | 14–15 s |
| First words of an answer (median) | no streaming | **1.3 s** |

The slower uploads are a deliberate trade: smaller chunks find the right passage more often, but take longer to embed. On Render's free server, with a tenth of a CPU, a 108,000-word book takes 6 to 7 minutes. [Full results, method and limits](debugging-and-improvements/003-django-vs-fastapi-results.md).

## Roadmap

### Completed

-   Authentication
-   Document ingestion
-   RAG
-   Chat sessions
-   Streaming responses
-   Move to FastAPI + pgvector
-   Deployment

### Planned

-   OCR support
-   Hybrid search
-   Book summarization

## Documentation

-   [Backend: set-up, tests and layout](backend-fastapi/README.md)
-   [Deployment](docs/deployment.md)
-   [Migration plan](docs/fastapi-migration-plan.md)
-   [Bugs found and fixed](bug-fixes/README.md)
-   [Measurements](debugging-and-improvements/README.md)

## Author

**Prayag Raj Shrivastava**

-   GitHub: https://github.com/Prayag1-tecj
-   LinkedIn:
    https://www.linkedin.com/in/prayag-raj-shrivastava-129875293
-   Email: prayag.raj.9887@gmail.com

## License

MIT License.
