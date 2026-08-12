from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI

load_dotenv()

from app import db
from app.errors import register_exception_handlers
from app.routers import event_log, food_orders, households, loyalty, memory, petshotel, pets, salon


@asynccontextmanager
async def lifespan(app: FastAPI):
    await db.connect()
    yield
    await db.disconnect()


app = FastAPI(title="Pet Family APIs", lifespan=lifespan)
register_exception_handlers(app)


@app.get("/health")
async def health():
    return {"status": "ok"}


for router in (households.router, pets.router, memory.router, food_orders.router, salon.router, petshotel.router, loyalty.router, event_log.router):
    app.include_router(router)
