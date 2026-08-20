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
    mark = commands.add_parser("mark")
    mark.add_argument("fingerprints", nargs="+")
    mark.add_argument("--token")
    commands.add_parser("acquire")
    commands.add_parser("renew").add_argument("token")
    commands.add_parser("release").add_argument("token")
    commands.add_parser("auth-status")
    commands.add_parser("auth-failed").add_argument("--token")
    commands.add_parser("resume-auth")
    commands.add_parser("auth-required")
    commands.add_parser("success").add_argument("--token")
    commands.add_parser("error").add_argument("--token")
    return result


def main(argv=None, stdout=None) -> int:
    args = parser().parse_args(argv)
    stdout = stdout or sys.stdout
    store = StateStore(args.state)
    if args.command in {"mark", "auth-failed", "success", "error"} and not args.token:
        stdout.write(json.dumps({"error": "lease token required"}) + "\n")
        return 2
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
        owned, result = StateLock(args.state).update_state(
            args.token, store, lambda state: state.mark_notified(args.fingerprints)
        )
        response = {"marked": len(args.fingerprints)} if owned else {"updated": False}
    elif args.command == "auth-status":
        state = store.load()
        response = {
            "paused": state.auth_paused,
            "attempts_remaining": state.attempts_remaining,
        }
    elif args.command == "auth-failed":
        def record_failure(state):
            return state.record_auth_failure()

        owned, notify = StateLock(args.state).update_state(args.token, store, record_failure)
        if not owned:
            response = {"updated": False}
        else:
            state = store.load()
            response = {
                "failures": state.auth_failures,
                "attempts_remaining": state.attempts_remaining,
                "paused": state.auth_paused,
                "notify": notify,
            }
    elif args.command == "resume-auth":
        lock = StateLock(args.state)
        token = lock.acquire()
        if token is None:
            response = {"resumed": False}
        else:
            try:
                owned, _ = lock.update_state(
                    token, store, lambda state: state.resume_auth()
                )
                response = {"resumed": owned}
            finally:
                lock.release(token)
    elif args.command == "auth-required":
        lock = StateLock(args.state)
        token = lock.acquire()
        if token is None:
            response = {"updated": False}
        else:
            try:
                owned, notify = lock.update_state(
                    token, store, lambda state: state.mark_auth_required()
                )
                response = {"notify": notify} if owned else {"updated": False}
            finally:
                lock.release(token)
    elif args.command == "success":
        owned, _ = StateLock(args.state).update_state(
            args.token, store, lambda state: state.record_success()
        )
        response = {"ok": True} if owned else {"updated": False}
    else:
        owned, notify = StateLock(args.state).update_state(
            args.token, store, lambda state: state.record_error()
        )
        response = {"notify": notify} if owned else {"updated": False}
    stdout.write(json.dumps(response) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
