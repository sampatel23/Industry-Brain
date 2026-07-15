from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="Industry Brain API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # tighten before demo if time allows
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    return {"status": "ok"}


# Routers get wired in here as they're built:
# from app.routers import ingest, query, workspace
# app.include_router(workspace.router, prefix="/workspace", tags=["workspace"])
# app.include_router(ingest.router, prefix="/ingest", tags=["ingest"])
# app.include_router(query.router, prefix="/query", tags=["query"])
