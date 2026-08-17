"""
TeleChess - Step 1: Console Rules Validator
---------------------------------------------
Purpose: Confirm the python-chess library correctly tracks game state,
validates legal moves, and detects check/checkmate/draw conditions —
BEFORE any networking or hardware is involved.

This is the same board-state + legal-move-generator logic that will
later run on the server, fed by ESP32 sensor diffs instead of console
input.

Setup:
    pip install python-chess --break-system-packages

Run:
    python3 telechess_step1_console.py

Usage:
    Enter moves in UCI format: e2e4, e7e5, g1f3, etc.
    Type 'legal' to see all legal moves in the current position.
    Type 'fen' to print the current board FEN (useful for debugging).
    Type 'quit' to exit.
"""

import chess


def print_board(board: chess.Board) -> None:
    print()
    print(board)
    print()


def describe_game_status(board: chess.Board) -> str | None:
    """Returns a human-readable end-of-game message, or None if the game continues."""
    if board.is_checkmate():
        winner = "Black" if board.turn == chess.WHITE else "White"
        return f"Checkmate! {winner} wins."
    if board.is_stalemate():
        return "Draw by stalemate."
    if board.is_insufficient_material():
        return "Draw by insufficient material."
    if board.is_seventyfive_moves():
        return "Draw by 75-move rule."
    if board.is_fivefold_repetition():
        return "Draw by fivefold repetition."
    if board.is_check():
        turn = "White" if board.turn == chess.WHITE else "Black"
        return f"{turn} is in check."
    return None


def main() -> None:
    board = chess.Board()  # starting position, White to move
    print("TeleChess Rules Validator — Step 1")
    print("Enter moves in UCI format (e.g. e2e4). Type 'help' for commands.")
    print_board(board)

    while True:
        turn = "White" if board.turn == chess.WHITE else "Black"
        user_input = input(f"{turn} to move > ").strip().lower()

        if user_input in ("quit", "exit"):
            print("Exiting.")
            break

        if user_input == "help":
            print("Commands: <move in UCI e.g. e2e4>, legal, fen, quit")
            continue

        if user_input == "legal":
            legal_moves = [board.san(m) for m in board.legal_moves]
            print("Legal moves:", ", ".join(legal_moves))
            continue

        if user_input == "fen":
            print("FEN:", board.fen())
            continue

        # --- This is the core validation step your server will perform ---
        try:
            move = chess.Move.from_uci(user_input)
        except ValueError:
            print(f"'{user_input}' is not a validly formatted move. Try e.g. e2e4.")
            continue

        if move not in board.legal_moves:
            print(f"Illegal move: {user_input}. Type 'legal' to see valid options.")
            continue

        # Move is legal — commit it (this is exactly what the server will
        # do after validating a sensor-diff-derived move from an ESP32)
        san = board.san(move)
        board.push(move)
        print(f"Played: {san}")
        print_board(board)

        status = describe_game_status(board)
        if status:
            print(status)
            if board.is_game_over():
                break


if __name__ == "__main__":
    main()
