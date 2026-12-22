"""Verify production Mosquitto ACLs on a configured isolated test broker."""

import argparse
import asyncio
import secrets

from gateway.mqtt_session import Session
from .mqtt import ROOT


async def check(host, port, ca):
    nonce = secrets.token_hex(6)
    topic = f"{ROOT}/command/acl_probe"
    subscriber = Session(host, port, "acl-gw-" + nonce, credential_prefix="MCT431_OPERATOR_GATEWAY", ca=ca)
    operator = Session(host, port, "acl-op-" + nonce, credential_prefix="MCT431_OPERATOR", ca=ca)
    station = Session(host, port, "acl-b-" + nonce, credential_prefix="MCT431_STATION_B", ca=ca)
    try:
        await subscriber.connect([(topic, 1)])
        await operator.connect([])
        await station.connect([])
        await operator.publish(topic, nonce.encode())
        positive = await asyncio.wait_for(subscriber.receive(), 2)
        if positive.topic != topic or positive.payload != nonce.encode():
            raise ValueError("authorized positive control did not reach subscriber")
        await station.publish(topic, (nonce + "-denied").encode())
        try:
            item = await asyncio.wait_for(subscriber.receive(), 1)
        except TimeoutError:
            return
        raise ValueError(f"station publication unexpectedly reached topic {item.topic}")
    finally:
        await asyncio.gather(subscriber.close(), operator.close(), station.close())


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--host", required=True)
    cli.add_argument("--port", type=int, default=1883)
    cli.add_argument("--ca")
    args = cli.parse_args()
    try:
        asyncio.run(check(args.host, args.port, args.ca))
    except (OSError, ValueError) as exc:
        cli.error(str(exc))
    print("Authorized control delivered and station command was not routed. Retain the broker denial log.")


if __name__ == "__main__":
    main()
