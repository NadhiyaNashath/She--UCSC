
from fastapi import FastAPI

app = FastAPI(
    title="SafeStep",
    description="Backend API for SafeStep",
    version="0.1.0"
)


@app.get("/")
def root():
    return {
        "message": "SafeStep API is running!",
        "status": "success"
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy"
    }
