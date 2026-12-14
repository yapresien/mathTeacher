from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from app.routers import validation, questions

app = FastAPI(title="MathMentor AI — VCE & AP Calculus Platform")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:8000",
        "http://localhost:3000",       # if you use a separate dev server
        "https://yapresien.github.io",
    ],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory="static"), name="static")

@app.middleware("http")
async def no_cache_dev(request, call_next):
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response

@app.get("/")
async def serve_ui():
    return FileResponse("index.html")

from app.routers import history
app.include_router(validation.router)
app.include_router(history.router)
app.include_router(questions.router)
