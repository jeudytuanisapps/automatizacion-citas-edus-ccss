import argparse
import json
import os
from pathlib import Path
import sys

from .state import StateLock, StateStore


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser()
    result.add_argument(
        "--state",
        type=Path,
        default=Path(os.environ.get("EDUS_MONITOR_STATE", ".edus-monitor-state.json")),
    )
    commands = result.add_subparsers(dest="command", required=True)
    commands.add_parser("diff").add_argument("fingerprints", nargs="*")
    commands.add_parser("mark").add_argument("fingerprints", nargs="+")
    commands.add_parser("acquire")
    commands.add_parser("renew").add_argument("token")
    commands.add_parser("release").add_argument("token")
    commands.add_parser("auth-required")
    commands.add_parser("success")
    commands.add_parser("error")
    return result


def main(argv=None, stdout=None) -> int:
    args = parser().parse_args(argv)
    stdout = stdout or sys.stdout
    store = StateStore(args.state)
    if args.command == "acquire":
        token = StateLock(args.state).acquire()
        response = {"acquired": token is not None}
        if token is not None:
            response["token"] = token
    elif args.command == "renew":
        response = {"renewed": StateLock(args.state).renew(args.token)}
    elif args.command == "release":
        response = {"released": StateLock(args.state).release(args.token)}
    elif args.command == "diff":
        state = store.load()
        response = {"unseen": state.unseen(args.fingerprints)}
    elif args.command == "mark":
        state = store.load()
        state.mark_notified(args.fingerprints)
        store.save(state)
        response = {"marked": len(args.fingerprints)}
    elif args.command == "auth-required":
        state = store.load()
        response = {"notify": state.mark_auth_required()}
        store.save(state)
    elif args.command == "success":
        state = store.load()
        state.record_success()
        store.save(state)
        response = {"ok": True}
    else:
        state = store.load()
        response = {"notify": state.record_error()}
        store.save(state)
    stdout.write(json.dumps(response) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
