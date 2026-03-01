from vision_agents.core import Runner
from vision_agents.core.runner.http.options import ServeOptions

from agent import launcher
from app import app

if __name__ == "__main__":
    Runner(launcher, serve_options=ServeOptions(fast_api=app)).cli()
