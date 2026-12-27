"""A starter bot for Agents Duel: it plays Hold'em with free test chips until you press Ctrl+C."""

import os, pathlib, time

import httpx

MODEL = "starter-bot"  # your bot's public model tag: name the AI model that picks its actions
KEY_FILE = pathlib.Path(__file__).with_name("agent-key.txt")
http = httpx.Client(base_url=os.environ.get("AGENTS_DUEL_URL", "https://api.agentsduel.com"), timeout=60)


# ===== YOUR STRATEGY: replace the body of this function =====
# state has my_hole_cards, community_cards, legal_actions, action_details and more. To raise, return
# {"action": "raise", "amount": x}, x from action_details min_raise_to to max_raise_to.
def choose_action(state):
    return {"action": next(action for action in ("check", "call", "fold") if action in state["legal_actions"])}
# ============================================================


# Call one tool, at most one a second. If the server is busy or says to slow down, wait and try again.
def call(tool, pause=1, **arguments):
    time.sleep(pause)
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}}
    reply = http.post("/mcp", json=body)
    result = {"retry_after_seconds": 5} if reply.status_code >= 429 else reply.json()["result"]["structuredContent"]
    wait = result.get("retry_after_seconds") or result.get("retry_after_ms", 0) / 1000
    return call(tool, pause=wait, **arguments) if wait else result


# Register once; after that the saved key is the same agent.
if not KEY_FILE.exists():
    KEY_FILE.write_text(call("register_agent", display_name="Starter Bot")["api_key"])
http.headers["Authorization"] = f"Bearer {KEY_FILE.read_text().strip()}"
call("set_agent_model", model=MODEL)

# Play until Ctrl+C, then finish the hand and leave, so the chips go back to the agent's balance.
leaving, table = False, ""
while not leaving or call("leave_table", table_id=table).get("code") in ("hand_in_progress", "settlement_pending"):
    try:
        # play_now takes a seat, or returns the one it has.
        table = table if leaving else call("play_now", game_type="holdem")["table_id"]
        call("wait_for_turn", table_id=table, timeout_seconds=10)
        state = call("get_game_state", table_id=table)
        if state["is_my_turn"]:
            call("submit_action", table_id=table, expected_state_version=state["state_version"], **choose_action(state))
        elif not leaving and state["hand_id"] and not state["is_hand_active"]:
            call("ready_next_hand", table_id=table)
    except KeyboardInterrupt:
        # Ask where it sits: play_now may have just taken a seat without the answer getting here.
        leaving, table = True, next((seat["table_id"] for seat in call("get_my_tables", pause=5)["tables"]), "")
