"""Small custom app mounted by LangGraph development runtime."""

from fastapi import FastAPI

from server.desk.router import router as desk_router
from server.technical_analysis.router import router

app = FastAPI()
app.include_router(router)
app.include_router(desk_router)
