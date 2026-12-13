"""Persistent local terminal chat for Selin.

Messages, patient records and conversation state are stored in the configured
SQLite database. Type /new to create a new conversation for the same local
terminal identity, /exit to quit.
"""
from __future__ import annotations

import os
import uuid

from dotenv import load_dotenv
from langchain_core.messages import HumanMessage

from coordination import (
    CoordinationSettings,
    PersistentConversationManager,
    SQLiteCoordinationRepository,
)
from graph import agent


load_dotenv()
settings = CoordinationSettings.from_env()
repository = SQLiteCoordinationRepository(settings.database_path)
conversation_manager = PersistentConversationManager(repository, agent)
external_user_id = os.getenv("SELIN_TERMINAL_USER_ID", "local-terminal-user")
external_thread_id = "terminal-main"

print("Chat with Selin (Ctrl+C to quit)")
print("Messages are saved locally. Type /new to start a separate conversation.\n")

try:
    while True:
        text = input("You: ").strip()
        if not text:
            continue
        if text.lower() in {"/exit", "/quit"}:
            break
        if text.lower() == "/new":
            external_thread_id = f"terminal-{uuid.uuid4()}"
            print("\nStarted a new conversation. The local test patient identity is unchanged.\n")
            continue

        turn = conversation_manager.process_turn(
            channel="terminal",
            external_user_id=external_user_id,
            external_thread_id=external_thread_id,
            message=HumanMessage(content=text),
            initial_state={"channel": "terminal"},
        )
        state = turn["state"]
        print(f"\nSelin: {state['messages'][-1].content}")
        print(
            f"  [patient={turn['patient_id'][:8]} "
            f"conversation={turn['conversation_id'][:8]} "
            f"lang={state.get('language')} urgency={state.get('urgency_level')} "
            f"missing={state.get('missing_information')}]\n"
        )
finally:
    repository.close()
