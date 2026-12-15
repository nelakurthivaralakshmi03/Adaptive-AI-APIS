
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routes.learning_routes import router as learning_router
from app.routes.quiz_routes import professor_router, student_router
from app.routes.upload_routes import router as upload_router


app = FastAPI(
    title="AdaptiveLearnAI API",
    description="Textbook Intelligence and Retrieval System",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

app.include_router(upload_router)
app.include_router(professor_router)
app.include_router(learning_router)
app.include_router(student_router)


@app.get("/", tags=["System"])
def root():
    return {
        "message": "AdaptiveLearnAI API is running"
    }


@app.get("/health", tags=["System"])
def health():
    return {
        "status": "healthy"
    }
