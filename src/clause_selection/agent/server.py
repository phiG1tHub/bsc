import argparse
import json
import socket
import sys
import threading
import traceback
from pathlib import Path

from clause_selection.agent.cli import get_cli_args
from clause_selection.agent.state import (
    AgentConfig,
    AgentResources,
    build_state,
    create_resources,
)
from clause_selection.guidance.i_guidance import IGuidance
from clause_selection.protocol.protocol import JSON, ProtocolError, ProtocolMachine

_METRICS_LOCK = threading.Lock()
TRACE_MESSAGES = True


def read_json_line(sock_file, verbose=False):
    lines = []
    while True:
        line = sock_file.readline()
        if not line:
            if lines:
                raise ProtocolError("Incomplete iProver message")
            raise EOFError("Connection closed")
        if line != "\x00\n":
            lines.append(line)
            continue
        try:
            return json.loads("".join(lines))
        except json.JSONDecodeError as exc:
            if verbose:
                print(f"Error: {exc}", file=sys.stderr)
            lines.clear()


def write_json_messages(sock_file, messages: list[JSON]) -> None:
    payload = "".join(json.dumps(message) + "\n" for message in messages)
    sock_file.write(payload)
    sock_file.flush()


def write_session_metrics(
        config: AgentConfig,
        guidance: IGuidance,
        messages_received: int,
        session_index: int | None = None,
) -> None:
    if not config.metrics_file:
        return
    payload = {
        "heuristic": config.heuristic,
        "session_index": session_index,
        "protocol_messages_received": messages_received,
        **guidance.metrics(),
    }
    metrics_path = Path(config.metrics_file)
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    with _METRICS_LOCK, metrics_path.open("a", encoding="utf-8") as destination:
        destination.write(json.dumps(payload, sort_keys=True) + "\n")


def serve_connection(
        args: argparse.Namespace | AgentConfig,
        cliend_socket,
        *,
        resources: AgentResources | None = None,
        conn: socket.socket | None = None,
        close_streams: bool = True,
        session_index: int | None = None,
) -> None:
    config = args if isinstance(args, AgentConfig) else AgentConfig.from_args(args)
    state = build_state(config, resources)
    machine = ProtocolMachine(state.guidance, verbose=config.verbose)
    messages_received = 0
    try:
        while True:
            incoming_msg = read_json_line(cliend_socket, verbose=config.verbose)
            messages_received += 1
            reset_quickack(conn)
            if args.verbose and TRACE_MESSAGES:
                print("[IN]", json.dumps(incoming_msg, indent=2), flush=True)
            outgoing_messages = machine.handle(incoming_msg)
            if config.verbose and TRACE_MESSAGES:
                for outgoing in outgoing_messages:
                    print("[OUT]", json.dumps(outgoing, indent=2), flush=True)
            if outgoing_messages:
                write_json_messages(cliend_socket, outgoing_messages)
    except EOFError:
        print("End of input; waiting for another connection", flush=True)
    except ProtocolError as exc:
        print(f"Protocol error: {exc}", flush=True)
    except (BrokenPipeError, ConnectionResetError) as exc:
        print(f"Connection lost: {exc}", flush=True)
    except Exception as exc:
        print(
            f"Unexpected agent error: {type(exc).__name__}: {exc!r}",
            file=sys.stderr,
            flush=True,
        )
        traceback.print_exc()
    finally:
        state.close()
        write_session_metrics(config, state.guidance, messages_received, session_index)
        if close_streams:
            cliend_socket.close()



def handle_connection(
        conn: socket.socket,
        addr: tuple[str, int],
        config: AgentConfig,
        resources: AgentResources,
        session_index: int,
) -> None:
    conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    # Linux-specific: acknowledge iProver's small messages immediately.
    if hasattr(socket, "TCP_QUICKACK"):
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_QUICKACK, 1)

    with conn:
        print(f"Accepted connection from {addr}", flush=True)
        sock_in = conn.makefile("rw", encoding="utf-8", newline="\n")
        serve_connection(
            config,
            sock_in,
            resources=resources,
            conn=conn,
            session_index=session_index,
        )


def create_socket_server(args: argparse.Namespace) -> None:
    config = AgentConfig.from_args(args)
    resources = create_resources(config)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind((args.host, args.port))
        server.listen(args.backlog)

        print(f"Listening on {args.host}:{args.port}", flush=True)

        session_index = 0
        while True:
            conn, addr = server.accept()
            accepted_index = session_index
            session_index += 1
            threading.Thread(
                target=handle_connection,
                args=(conn, addr, config, resources, accepted_index),
                daemon=True,
            ).start()

def reset_quickack(conn: socket.socket | None) -> None:
    if conn is None or not hasattr(socket, "TCP_QUICKACK"):
        return
    try:
        conn.setsockopt(
            socket.IPPROTO_TCP,
            socket.TCP_QUICKACK,
            1,
        )
    except OSError:
        pass

def main() -> None:
    args = get_cli_args()
    create_socket_server(args)


if __name__ == "__main__":
    main()
