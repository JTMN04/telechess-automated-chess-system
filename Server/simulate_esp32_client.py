"""
TeleChess - Step 4: Turn-Aware Simulated ESP32 Client
----------------------------------------------------------
Stands in for a real ESP32 board until the hardware is built.

KEY DIFFERENCE FROM THE EARLIER VERSION:
This client no longer fires off a hardcoded list of moves on a timer.
Instead, it JOINS the game, then LISTENS to the server's broadcasts and
only sends its next move once the broadcast tells it that it is
actually this client's colour's turn to move.

This mirrors how the real ESP32 will behave: the real board only has
something to report once (a) its own sensor grid detects a physical
move was made on it, which only makes sense to check while it's that
board's player's turn. The server remains the single source of truth
for whose turn it is — this client never assumes, it waits to be told.

RUN (server must already be running in another terminal):
    python3 simulate_esp32_client.py

Then open telechess_web_client.html as the other player and make a
move — you'll see this simulator immediately reply with its own move
once it's notified that it's its turn.
"""

import asyncio
import json
import websockets

SERVER_URI = "ws://localhost:8765"

# Scripted "physical board" moves, one list per colour, since we don't
# know in advance whether this client will be assigned White or Black
# (that depends on whether it connects before or after the other player).
# The last move in each list is deliberately illegal, to demonstrate
# the server correctly rejecting it.
WHITE_MOVES = [
    "e2e3", "g1f3", "f1c4", "b1c3", "c3e2",
    "f3g5", "g5e6", "e6d4", "e2f4", "f4d5",
    "d5f4", "b4c5", "c5d4", "d4c2", "e1f2",
    "d5f6", "h1c1", "c1c7", "c7c4", "c4d4",
    "f2e3", "d4d5", "d5c5", "c5e5", "e5e6",
    "e6b6", "e3e4", "e4f5", "f5e4", "e4d5",
    "d5c4", "c4d4", "d4e5", "e5d5", "d5d6",
    "a1e1", "e1e4", "e4e3", "e3e4", "d6c5",
    "c5b5", "b5c5", "c5d5", "d5c5", "c5d5",
    "d5c5", "c5d5", "d5c5", "c5d5", "d5c5"
]

BLACK_MOVES = [
    "b8c6", "e7e6", "d8e7", "g8f6", "f6d5",
    "e7c5", "d5e3", "e3d1", "c6e5", "c5d4",
    "d4d2", "f8b4", "e5c4", "c4e3", "d1e3",
    "f4d5", "d4c2", "c2d4", "g7f6", "d4e6",
    "e6h3", "h3d7", "d7e6", "a8c8", "e8d7",
    "c8c3", "c3c4", "c4e4", "e7e5", "e5f5",
    "f5f4", "f4c4", "c4f4", "f4e4", "e4e3",
    "f7f5", "h7h6", "f5e4", "b7b5", "d8c7",
    "e4e3", "a7a5", "c7c5", "e3e2", "c5c4",
    "e2d2", "c4b4", "b4a4", "a4b4", "b4c4"
]

# Small delay before replying, to simulate the real-world time it takes
# a human to physically move a piece and the Hall sensors to detect it.
SIMULATED_SENSOR_DELAY_SECONDS = 1.5


async def run_simulation():
    print(f"Connecting to {SERVER_URI} ...")
    async with websockets.connect(SERVER_URI) as websocket:
        print("Connected.")

        await websocket.send(json.dumps({
            "type": "join",
            "name": "Physical Board (simulated)",
            "kind": "physical",
        }))

        welcome_raw = await websocket.recv()
        welcome = json.loads(welcome_raw)
        my_color = welcome.get("color")
        print(f"Server assigned us: {my_color}\n")

        if my_color not in ("white", "black"):
            print("Joined as spectator (both colours already taken). "
                  "Just listening, won't send moves.")
            my_moves = []
        else:
            my_moves = list(WHITE_MOVES if my_color == "white" else BLACK_MOVES)

        move_index = 0

        async def maybe_play_next_move(state: dict):
            """
            Looks at the latest game state broadcast from the server and
            decides whether THIS client should move right now. Only sends
            a move if: the game isn't over, it's our colour's turn, and we
            still have a scripted move left to play.
            """
            nonlocal move_index
            if state.get("game_over"):
                print("Game over — simulator stopping.")
                return
            if state.get("turn") != my_color:
                return  # not our turn — just keep listening
            if move_index >= len(my_moves):
                return  # nothing left in our script

            move = my_moves[move_index]
            move_index += 1

            print(f"It's our turn ({my_color}). "
                  f"Simulating sensor detection delay...")
            await asyncio.sleep(SIMULATED_SENSOR_DELAY_SECONDS)

            print(f">>> Sending move: {move}")
            await websocket.send(json.dumps({"type": "move", "move": move}))

        # Check immediately in case we're White and it's already our turn
        # the moment we join (fresh game, White moves first).
        await maybe_play_next_move(welcome)

        print("Listening for game updates. Waiting for opponent...\n")
        async for raw_message in websocket:
            data = json.loads(raw_message)
            print(f"<<< {data}")
            await maybe_play_next_move(data)


if __name__ == "__main__":
    asyncio.run(run_simulation())
