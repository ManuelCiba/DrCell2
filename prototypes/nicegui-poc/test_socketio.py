#!/usr/bin/env python3
"""Prove the socket.io (WebSocket) transport works against a running
NiceGUI server — this is the channel a real browser uses after the page
loads. Connects with python-socketio, performs the NiceGUI handshake with
the client_id from the served HTML, and waits for the server to send
element updates over the socket.
"""
import re
import sys
import time

import httpx
import socketio  # python-socketio (a NiceGUI dependency)


def main(port):
    base = f"http://127.0.0.1:{port}"
    r = httpx.get(base + "/", timeout=30)
    print("GET /:", r.status_code, len(r.text), "bytes")
    m = re.search(r"'client_id': '([0-9a-f-]+)'", r.text)
    assert m, "client_id not found in HTML"
    client_id = m.group(1)
    print("client_id:", client_id)

    sio = socketio.Client()
    received = []
    handshake_ok = []

    @sio.on("json")
    def _on_json(data):
        received.append(data)

    @sio.event
    def connect():
        handshake_ok.append(True)

    sio.connect(base + "/_nicegui_ws", transports=["websocket"],
                socketio_path="_nicegui_ws/socket.io",
                headers={"Origin": base},
                auth={"QUERY_STRING": ""})
    time.sleep(0.5)
    ok = sio.call("handshake", {
        "client_id": client_id,
        "tab_id": "poc-test-tab",
        "document_id": "00000000-0000-0000-0000-000000000000",
    }, timeout=10)
    print("handshake result:", ok)
    # keep the socket open a moment; count pushed messages
    time.sleep(1.5)
    n_msgs = len(received)
    print("messages received over socket:", n_msgs)
    sio.disconnect()
    if ok and handshake_ok:
        print("SOCKET.IO TRANSPORT: PASS")
        return 0
    print("SOCKET.IO TRANSPORT: FAIL")
    return 1


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]) if len(sys.argv) > 1 else 8770))
