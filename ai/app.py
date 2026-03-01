from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from vision_agents.core.runner.http.api import (
    lifespan as framework_lifespan,
    router as framework_router,
)
from vision_agents.core.runner.http.options import ServeOptions

from agent import launcher
from routes import router


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with framework_lifespan(app):
        yield


app = FastAPI(lifespan=lifespan)
app.state.launcher = launcher
app.state.options = ServeOptions()

app.include_router(framework_router)
app.include_router(router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
