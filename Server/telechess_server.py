"""
TeleChess - Step 3: Multi-Client WebSocket Rules Server
-----------------------------------------------------------
Upgrades the Step 2 server so MULTIPLE clients can be connected to the
SAME game at once — e.g. one physical board (ESP32) and one online
browser player — and the server keeps track of who is who.

WHAT IT DOES:
  - Holds ONE authoritative chess.Board() — the single source of truth
    for the game state, shared by every connected client.
  - Assigns each connecting client a ROLE: the first to join becomes
    White, the second becomes Black, anyone after that is a spectator
    (can watch the live board update, but can't move pieces).
  - Accepts two message types from clients:
        {"type": "join", "name": "Justin", "kind": "physical"}
        {"type": "move", "move": "e2e4"}
  - Validates moves against BOTH the chess rules AND "is it actually
    this player's turn to move" — a player can only move their own colour.
  - BROADCASTS every accepted (or rejected) move to ALL connected
    clients, so a physical board and an online browser always show
    the exact same position.

WHAT IT DOES NOT DO:
  - No AI opponent, no login/password security — this is a same-WiFi
    student project, not a public service.

RUN:
    python3 telechess_server.py

Then connect to it from:
  - simulate_esp32_client.py (stands in for the physical board)
  - telechess_web_client.html (the browser / "online player" side)
"""

import asyncio
import json
import chess
import websockets

# ---------------------------------------------------------------------------
# GAME STATE
# ---------------------------------------------------------------------------
board = chess.Board()

# Tracks every currently-connected socket and what we know about them.
# Key: the websocket connection object itself.
# Value: {"name": str, "color": "white"|"black"|"spectator", "kind": str}
clients: dict = {}


def player_summary() -> dict:
    """
    Produces a small dict describing who currently holds White and Black,
    so every client's UI can display player names (not just piece moves).
    """
    white = next((c for c in clients.values() if c["color"] == "white"), None)
    black = next((c for c in clients.values() if c["color"] == "black"), None)
    spectators = [c["name"] for c in clients.values() if c["color"] == "spectator"]
    return {
        "white": white["name"] if white else None,
        "white_kind": white["kind"] if white else None,
        "black": black["name"] if black else None,
        "black_kind": black["kind"] if black else None,
        "spectators": spectators,
    }


def build_state_dict(extra: dict = None) -> dict:
    """
    The shared chunk of game state included in every message sent to
    clients: board position, whose turn, check/checkmate, and who is
    playing which colour. `extra` lets a specific message type (like a
    move result) bolt on a few extra fields.
    """
    state = {
        "fen": board.fen(),
        "turn": "white" if board.turn == chess.WHITE else "black",
        "in_check": board.is_check(),
        "game_over": board.is_game_over(),
        "result": board.result() if board.is_game_over() else None,
        "players": player_summary(),
    }
    if extra:
        state.update(extra)
    return state


async def broadcast(message: dict) -> None:
    """
    Sends the same JSON message to every currently-connected client
    (physical board simulator, browser, spectators — everyone). This is
    what keeps a physical board and an online player in sync: neither
    one is "the source of truth" individually, the server's board is,
    and everyone gets told about every change to it.
    """
    if not clients:
        return
    payload = json.dumps(message)
    # asyncio.gather lets us send to all sockets concurrently instead of
    # waiting for each one to finish before starting the next.
    await asyncio.gather(
        *[ws.send(payload) for ws in clients.keys()],
        return_exceptions=True,  # a disconnected client shouldn't crash the rest
    )


def assign_role() -> str:
    """
    Decides what role a newly-joining client gets:
    first joiner = white, second = black, everyone after = spectator.
    """
    taken_colors = {c["color"] for c in clients.values()}
    if "white" not in taken_colors:
        return "white"
    if "black" not in taken_colors:
        return "black"
    return "spectator"


async def handle_join(websocket, data: dict) -> None:
    """
    Registers a newly-connected client, assigns them a colour (or
    spectator), tells THEM their role privately, then tells EVERYONE
    the updated player list so all UIs stay current.
    """
    name = data.get("name", "Unnamed Player")
    kind = data.get("kind", "online")   # "physical" (ESP32) or "online" (browser)
    color = assign_role()

    clients[websocket] = {"name": name, "color": color, "kind": kind}
    print(f"[join] {name} ({kind}) assigned role: {color}")

    # Private message: only this client needs to know "you are white/black"
    await websocket.send(json.dumps({
        "type": "welcome",
        "color": color,
        **build_state_dict(),
    }))

    # Public message: everyone's player-list UI needs updating
    await broadcast({
        "type": "players_update",
        **build_state_dict(),
    })


async def handle_move(websocket, data: dict) -> None:
    """
    Validates a move attempt from a specific client, checking:
      1. Is this client actually a player (not a spectator)?
      2. Is it that player's colour's turn to move?
      3. Is the move itself legal in the current position?
    Then broadcasts the result to everyone.
    """
    client = clients.get(websocket, {"name": "Unknown", "color": "spectator"})
    move_str = data.get("move")

    # --- Rule 1: spectators can't move pieces ---
    if client["color"] not in ("white", "black"):
        await websocket.send(json.dumps({
            "type": "update", "status": "error", "move": move_str,
            "reason": "You are a spectator and cannot move pieces.",
            **build_state_dict(),
        }))
        return

    # --- Rule 2: it must be this player's colour's turn ---
    current_turn = "white" if board.turn == chess.WHITE else "black"
    if client["color"] != current_turn:
        await websocket.send(json.dumps({
            "type": "update", "status": "error", "move": move_str,
            "reason": f"It is {current_turn}'s turn, not yours.",
            **build_state_dict(),
        }))
        return

    # --- Rule 3: move must be well-formed UCI ---
    try:
        move = chess.Move.from_uci(move_str)
    except (ValueError, TypeError):
        await websocket.send(json.dumps({
            "type": "update", "status": "error", "move": move_str,
            "reason": f"'{move_str}' is not a validly formatted UCI move.",
            **build_state_dict(),
        }))
        return

    # --- Rule 4: the actual chess-legality check ---
    if move not in board.legal_moves:
        await broadcast({
            "type": "update", "status": "illegal", "move": move_str,
            "by": client["name"],
            "reason": "Move is not legal in the current position.",
            **build_state_dict(),
        })
        return

    # --- Legal: commit it to the shared board and tell everyone ---
    board.push(move)
    await broadcast({
        "type": "update", "status": "legal", "move": move_str,
        "by": client["name"],
        "reason": None,
        **build_state_dict(),
    })


async def connection_handler(websocket):
    """
    Runs once per connected client for its entire lifetime: reads every
    message it sends, routes it to the right handler, and cleans up
    (freeing its colour slot) when it disconnects.
    """
    print(f"[connected] {websocket.remote_address}")
    try:
        async for raw_message in websocket:
            try:
                data = json.loads(raw_message)
            except json.JSONDecodeError:
                await websocket.send(json.dumps({
                    "type": "update", "status": "error",
                    "reason": "Message was not valid JSON.",
                }))
                continue

            msg_type = data.get("type")
            if msg_type == "join":
                await handle_join(websocket, data)
            elif msg_type == "move":
                await handle_move(websocket, data)
            else:
                await websocket.send(json.dumps({
                    "type": "update", "status": "error",
                    "reason": "Unknown message type; expected 'join' or 'move'.",
                }))

    except websockets.exceptions.ConnectionClosed:
        pass
    finally:
        # Free up this client's colour slot and tell everyone else.
        left = clients.pop(websocket, None)
        print(f"[disconnected] {websocket.remote_address} ({left})")
        await broadcast({"type": "players_update", **build_state_dict()})


async def main():
    host = "0.0.0.0"   # listen on ALL network interfaces so devices on
                        # the same WiFi (ESP32, phone, laptop) can reach it
    port = 8765

    print(f"TeleChess server starting on ws://{host}:{port}")
    print("Waiting for connections... (Ctrl+C to stop)")

    async with websockets.serve(connection_handler, host, port):
        await asyncio.Future()  # run forever, until manually stopped


if __name__ == "__main__":
    asyncio.run(main())
