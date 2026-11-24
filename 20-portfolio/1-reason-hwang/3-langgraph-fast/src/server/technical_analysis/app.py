"""Small custom app mounted by LangGraph development runtime."""

from fastapi import FastAPI

from server.research_canvas.router import router as research_canvas_router
from server.technical_analysis.router import router

app = FastAPI()
app.include_router(router)
app.include_router(research_canvas_router, prefix="/research-canvas/data")
# Already-persisted clients may still request the old connector URLs.
app.include_router(research_canvas_router, prefix="/desk/data", include_in_schema=False)
