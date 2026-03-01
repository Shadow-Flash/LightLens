from vision_agents.core import Agent, AgentLauncher, User
from vision_agents.core.llm.events import (
    RealtimeAgentSpeechTranscriptionEvent,
    RealtimeUserSpeechTranscriptionEvent,
)
from vision_agents.plugins import getstream as gs, gemini

import config
from processors import (
    YOLOProcessor,
    MiDaSProcessor,
    NavigationProcessor,
    SharedSensorState,
)
from ws_manager import ws_manager


async def create_agent(**kwargs) -> Agent:
    shared_state = SharedSensorState()
    nav_processor = NavigationProcessor(
        shared_state=shared_state, step_length_cm=config.STEP_LENGTH_CM
    )

    llm = gemini.Realtime(fps=config.LLM_FPS)

    agent = Agent(
        edge=gs.Edge(),
        agent_user=User(name=config.AGENT_NAME, id="agent"),
        instructions="Read @instructions.md",
        llm=llm,
        processors=[
            YOLOProcessor(
                step_length_cm=config.STEP_LENGTH_CM, shared_state=shared_state
            ),
            MiDaSProcessor(shared_state=shared_state),
            nav_processor,
        ],
    )

    @llm.register_function(
        description="Get step-by-step directions to reach the nearest object."
        "Tell the user only once, no need to repeat and update the directions unless they ask again or the situation changes."
        "Optionally specify an object name to find a specific item.",
    )
    def get_steps_to_nearest_object(object_name: str = "") -> dict:
        nav_state = nav_processor._fuse_data()
        if nav_state is None or not nav_state.objects:
            return {"found": False, "message": "No objects detected right now."}

        candidates = nav_state.objects
        if object_name:
            query = object_name.strip().lower()
            candidates = [o for o in candidates if query in o.name.lower()]
            if not candidates:
                available = ", ".join(sorted({o.name for o in nav_state.objects}))
                return {
                    "found": False,
                    "message": f"No '{object_name}' detected. Visible objects: {available}.",
                }
        nearest = min(candidates, key=lambda o: o.distance_m)
        return {
            "found": True,
            "name": nearest.name,
            "distance_m": nearest.distance_m,
            "steps": nearest.steps,
            "clock_direction": nearest.clock_direction,
            "grid_label": nearest.grid_label,
            "path_clearance": nav_state.path_clearance.value,
            "obstacles_in_path": nav_state.obstacles_in_path,
        }

    @agent.events.subscribe
    async def on_user_transcript(event: RealtimeUserSpeechTranscriptionEvent):
        await ws_manager.broadcast_transcript("user", event.text)

    @agent.events.subscribe
    async def on_agent_transcript(event: RealtimeAgentSpeechTranscriptionEvent):
        await ws_manager.broadcast_transcript("agent", event.text)

    return agent


async def join_call(agent: Agent, call_type: str, call_id: str, **kwargs) -> None:
    call = agent.edge.client.video.call(call_type, call_id)
    async with agent.join(call):
        await agent.finish()


launcher = AgentLauncher(
    create_agent=create_agent,
    join_call=join_call,
    max_sessions_per_call=1,
    max_concurrent_sessions=1,
)
