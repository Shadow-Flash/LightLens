import os

from dotenv import load_dotenv

load_dotenv()

# Stream
STREAM_API_KEY = os.environ["STREAM_API_KEY"]
STREAM_API_SECRET = os.environ["STREAM_API_SECRET"]

# Agent tuning
STEP_LENGTH_CM = int(os.getenv("STEP_LENGTH_CM", "70"))
LLM_FPS = int(os.getenv("LLM_FPS", "10"))
MIDAS_FPS = int(os.getenv("MIDAS_FPS", "15"))
YOLO_FPS = int(os.getenv("YOLO_FPS", "10"))
AGENT_NAME = os.getenv("AGENT_NAME", "Assistant")
USER_NAME = os.getenv("USER_NAME", "LightLens User")
