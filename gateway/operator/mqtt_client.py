"""Command-line operator client for the authenticated production broker."""

import argparse
import asyncio
import json
from pathlib import Path
import secrets

from gateway.inspection.wire import ID
from gateway.mqtt_session import Session
from .mqtt import ROOT


async def issue(host, port, ca, operator, action, fields, timeout, command_id=None):
    if not ID.fullmatch(operator) or not ID.fullmatch(action):
        raise ValueError("invalid operator or action")
    command_id = command_id or f"{action.upper()}-OP-{secrets.token_hex(16)}-000001"
    if not ID.fullmatch(command_id):
        raise ValueError("invalid command ID")
    session = Session(host, port, "mctop" + secrets.token_hex(8), credential_prefix="MCT431_OPERATOR", ca=ca)
    try:
        await session.connect([(f"{ROOT}/status", 0), (f"{ROOT}/receipt", 1),
                               (f"{ROOT}/ack", 1), (f"{ROOT}/result", 1)])
        sent = False
        async with asyncio.timeout(timeout):
            while True:
                message = await session.receive()
                if message.retained:
                    continue
                body = json.loads(message.payload)
                if message.topic == f"{ROOT}/status":
                    identity = {"operator_id": operator, "gateway_id": body["gateway_id"]}
                    await session.publish(f"{ROOT}/alive", json.dumps({**identity, "status_seq": body["status_seq"]}).encode())
                    if action == "status":
                        print(json.dumps(body))
                        return 0
                    if not sent and body["operator"]["controller_id"] == operator:
                        command = {**fields, **identity, "schema_version": 1, "cmd_id": command_id}
                        await session.publish(f"{ROOT}/command/{action}", json.dumps(command).encode())
                        sent = True
                elif body.get("cmd_id") == command_id:
                    print(json.dumps(body), flush=True)
                    if message.topic == f"{ROOT}/result" or body.get("accepted") is False:
                        return int(body.get("phase") != "completed")
    finally:
        await session.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True)
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--ca")
    parser.add_argument("--operator-id", default="OP-MQTT")
    parser.add_argument("--command-id")
    parser.add_argument("--timeout", type=float, default=125)
    parser.add_argument("action")
    fields_input = parser.add_mutually_exclusive_group()
    fields_input.add_argument("--fields", default="{}")
    fields_input.add_argument("--fields-file", type=Path)
    args = parser.parse_args()
    try:
        fields = json.loads(args.fields_file.read_text(encoding="utf-8-sig") if args.fields_file else args.fields)
        if not isinstance(fields, dict):
            raise ValueError("--fields must be a JSON object")
        return asyncio.run(issue(args.host, args.port, args.ca, args.operator_id, args.action,
                                 fields, args.timeout, args.command_id))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
