"""CP1 — Khởi động: trace một agent Google ADK lên Langfuse qua OpenTelemetry (slide §4).

Dựa trên Langfuse Cookbook "Observability for Google ADK":
https://colab.research.google.com/github/langfuse/langfuse-docs/blob/main/cookbook/integration_google_adk.ipynb

Chạy từ thư mục gốc repo (cần LANGFUSE_* và một trong hai key LLM trong .env):
    python src/part1_adk_tracing.py

LLM provider: có OPENAI_API_KEY -> dùng OpenAI (model OPENAI_MODEL, mặc định gpt-4.1-mini) qua LiteLLM
(`pip install litellm`); không có -> dùng Gemini (GOOGLE_API_KEY, model GEMINI_MODEL) như đề gốc.

Làm lần lượt TODO 2 -> TODO 7, chỉ sửa ở các dòng có dấu `<--`. TODO nào chưa làm, script dừng và báo tên TODO.
"""

import asyncio
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from lab.config import student_id

REPO_ROOT = Path(__file__).resolve().parents[1]
PLACEHOLDERS = {"", "...", "pk-lf-...", "sk-lf-...", "sk-..."}


def use_openai() -> bool:
    return os.environ.get("OPENAI_API_KEY", "").strip() not in PLACEHOLDERS


def build_llm():
    """Model cho các agent ADK: OpenAI qua LiteLLM nếu có OPENAI_API_KEY, ngược lại Gemini (chuỗi tên model)."""
    if use_openai():
        from google.adk.models.lite_llm import LiteLlm

        name = os.environ.get("OPENAI_MODEL", "").strip() or "gpt-4.1-mini"
        print(f"LLM: OpenAI {name} (qua LiteLLM)")
        return LiteLlm(model=f"openai/{name}")
    name = os.environ.get("GEMINI_MODEL", "").strip() or "gemini-3.5-flash"
    print(f"LLM: Gemini {name}")
    return name


def todo_missing(todo: str) -> None:
    sys.exit(f"[{todo}] chưa hoàn thành — xem CHECKPOINTS.md (CP1).")


def say_hello() -> dict:
    # Có thể đổi nội dung lời chào để kiểm tra tool output trên Langfuse Trace
    return {"greeting": "Hello Langfuse 👋"}


async def run_part1_google_adk(langfuse) -> None:
    from google.adk.agents import Agent
    from google.adk.runners import Runner
    from google.adk.sessions import InMemorySessionService
    from google.adk.workflow import Workflow
    from google.genai import types
    from langfuse import Langfuse, propagate_attributes
    from openinference.instrumentation.google_adk import GoogleADKInstrumentor

    print("\n=== Part 1: Google ADK + Langfuse ===")
    llm_model = build_llm()

    # TODO 2 (Checkpoint 2): Kích hoạt OpenTelemetry instrumentation cho Google ADK
    # để tự động ghi nhận và gửi spans về Langfuse.
    GoogleADKInstrumentor().instrument()  # <-- bật OTel instrumentation: mọi agent/LLM/tool call thành span
    if not GoogleADKInstrumentor().is_instrumented_by_opentelemetry:
        todo_missing("TODO 2")

    # TODO 3 (Checkpoint 2): Hoàn thiện `hello_agent`: instruction yêu cầu agent luôn chào
    # bằng tool `say_hello`, và đăng ký tool đó vào `tools`.
    agent = Agent(
        name="hello_agent",
        model=llm_model,
        instruction=(  # <-- instruction yêu cầu agent luôn gọi tool say_hello
            "You are a friendly greeter. Whenever the user says anything, you MUST first call the "
            "`say_hello` tool, then greet the user using exactly the greeting returned by that tool."
        ),
        tools=[say_hello],  # <-- đăng ký tool say_hello
    )
    if not agent.instruction or say_hello not in agent.tools:
        todo_missing("TODO 3")

    APP_NAME = "hello_app"
    USER_ID = student_id()  # MSSV trong student.yaml -> lọc trace của bạn theo user trên Langfuse
    SESSION_ID = "demo-session"

    session_service = InMemorySessionService()
    await session_service.create_session(app_name=APP_NAME, user_id=USER_ID, session_id=SESSION_ID)

    runner = Runner(agent=agent, app_name=APP_NAME, session_service=session_service)
    user_msg = types.Content(role="user", parts=[types.Part(text="hi")])

    # Example 1: Hello world agent with a tool call
    print("\n--- Example 1: Hello world agent with a tool call ---")
    for event in runner.run(user_id=USER_ID, session_id=SESSION_ID, new_message=user_msg):
        if event.is_final_response():
            if event.content and event.content.parts:
                print(event.content.parts[0].text)
            elif event.error_message:
                print(f"Agent error: {event.error_message}")

    # Example 2: Named and filterable traces (cần run_async để giữ OTel context)
    print("\n--- Example 2: Named and filterable traces ---")
    SESSION_ID_2 = "demo-session-2"
    await session_service.create_session(app_name=APP_NAME, user_id=USER_ID, session_id=SESSION_ID_2)

    # TODO 4 (Checkpoint 3): Đặt tên trace, tags và metadata bằng `propagate_attributes(...)`
    # theo đúng giá trị trong CHECKPOINTS.md. Vòng lặp bên dưới đã dùng `runner.run_async()`.
    trace_name = "hello-agent-request"     # <-- tên trace
    tags = ["google-adk", "cookbook"]      # <-- tags
    metadata = {"example": "named-trace"}  # <-- metadata
    if not (trace_name and tags and metadata):
        todo_missing("TODO 4")

    with propagate_attributes(trace_name=trace_name, tags=tags, metadata=metadata):
        async for event in runner.run_async(user_id=USER_ID, session_id=SESSION_ID_2, new_message=user_msg):
            if event.is_final_response():
                if event.content and event.content.parts:
                    print(event.content.parts[0].text)
                elif event.error_message:
                    print(f"Agent error: {event.error_message}")

    # Example 3: Multi-agent pipeline with Workflow
    print("\n--- Example 3: Multi-agent pipeline with Workflow ---")
    # TODO 5 (Checkpoint 4): Hoàn thiện workflow `researcher -> writer`:
    # - `researcher` lưu kết quả vào session state qua `output_key`.
    # - `writer` đọc lại giá trị đó qua placeholder trong instruction.
    # - Nối hai agent chạy tuần tự trong `Workflow(edges=...)`.
    researcher = Agent(
        name="researcher",
        model=llm_model,
        instruction="Gather two short facts about the topic. Reply in two bullet points.",
        output_key="research_facts",  # <-- kết quả researcher được lưu vào session.state["research_facts"]
    )
    writer = Agent(
        name="writer",
        model=llm_model,
        instruction="Write a single friendly sentence summarizing: {research_facts}",  # <-- ADK thay placeholder bằng state
    )
    pipeline = Workflow(
        name="research_pipeline",
        edges=[("START", researcher, writer)],  # <-- chuỗi tuần tự: START -> researcher -> writer
    )
    if not researcher.output_key or f"{{{researcher.output_key}}}" not in writer.instruction or not pipeline.edges:
        todo_missing("TODO 5")

    PIPELINE_SESSION_ID = "pipeline-session"
    await session_service.create_session(app_name=APP_NAME, user_id=USER_ID, session_id=PIPELINE_SESSION_ID)
    pipeline_runner = Runner(agent=pipeline, app_name=APP_NAME, session_service=session_service)

    # Có thể đổi chủ đề tìm hiểu tại đây
    topic = types.Content(role="user", parts=[types.Part(text="The Langfuse platform")])
    with propagate_attributes(trace_name="research-pipeline", tags=["google-adk", "multi-agent"]):
        async for event in pipeline_runner.run_async(
            user_id=USER_ID, session_id=PIPELINE_SESSION_ID, new_message=topic
        ):
            if event.is_final_response() and event.content and event.content.parts:
                print(f"[{event.author}]", event.content.parts[0].text)

    # Example 4: Score traces with user feedback
    print("\n--- Example 4: Score traces with user feedback ---")
    # TODO 6 (Checkpoint 5): Tạo trước một trace id bằng API của class `Langfuse`
    # để gắn trace thực thi agent với score ở TODO 7.
    predefined_trace_id = Langfuse.create_trace_id()  # <-- trace id W3C (32 hex) tạo trước, dùng cho span + score
    if predefined_trace_id is None:
        todo_missing("TODO 6")

    SCORED_SESSION_ID = "scored-session"
    await session_service.create_session(app_name=APP_NAME, user_id=USER_ID, session_id=SCORED_SESSION_ID)

    final_response = None
    with langfuse.start_as_current_observation(
        as_type="span",
        name="adk-request",
        trace_context={"trace_id": predefined_trace_id},
    ) as span:
        span.update(input="hi")
        async for event in runner.run_async(user_id=USER_ID, session_id=SCORED_SESSION_ID, new_message=user_msg):
            if event.is_final_response() and event.content and event.content.parts:
                final_response = event.content.parts[0].text
                print(final_response)
                span.update(output=final_response)

    # Ví dụ: được kích hoạt khi người dùng bấm thumbs-up trong ứng dụng
    # TODO 7 (Checkpoint 5): Gửi score phản hồi người dùng bằng `langfuse.create_score(...)`
    # gắn đúng `predefined_trace_id`; tên, giá trị, kiểu và comment theo CHECKPOINTS.md.
    if final_response is not None:
        langfuse.create_score(  # <-- score phản hồi người dùng gắn vào đúng trace `adk-request`
            trace_id=predefined_trace_id,
            name="user-feedback",
            value=1,
            data_type="NUMERIC",
            comment="The answer was helpful.",
        )
    print(f"Scored trace_id: {predefined_trace_id}")


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    load_dotenv(REPO_ROOT / ".env")
    llm_key = "OPENAI_API_KEY" if use_openai() else "GOOGLE_API_KEY"   # cần ít nhất một key LLM
    missing = [k for k in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_BASE_URL", llm_key)
               if os.environ.get(k, "").strip() in PLACEHOLDERS]
    if llm_key == "GOOGLE_API_KEY" and missing and missing[-1] == "GOOGLE_API_KEY":
        missing[-1] = "OPENAI_API_KEY hoặc GOOGLE_API_KEY"
    if missing:
        sys.exit(f"Thiếu biến môi trường: {', '.join(missing)} -> điền vào {REPO_ROOT / '.env'}")

    from langfuse import get_client

    langfuse = get_client()
    if not langfuse.auth_check():
        sys.exit("Authentication failed. Kiểm tra LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY / LANGFUSE_BASE_URL.")
    print("Langfuse client is authenticated and ready!")
    try:
        asyncio.run(run_part1_google_adk(langfuse))
    finally:
        langfuse.flush()


if __name__ == "__main__":
    main()
