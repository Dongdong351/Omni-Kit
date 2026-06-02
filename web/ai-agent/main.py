from fastapi import FastAPI

app = FastAPI(title="omnikit-ai-agent", version="0.0.1")


@app.get("/health")
def health():
    return {"status": "ok", "service": "ai-agent"}
