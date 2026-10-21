from __future__ import annotations

import subprocess
import sys


CASES = {
    "proactor_loop": "import asyncio,faulthandler; faulthandler.dump_traceback_later(2,repeat=True); print('before_loop',flush=True); loop=asyncio.new_event_loop(); print('created',type(loop).__name__,flush=True); loop.close()",
    "selector_loop": "import asyncio,faulthandler; asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy()); faulthandler.dump_traceback_later(2,repeat=True); print('before_loop',flush=True); loop=asyncio.new_event_loop(); print('created',type(loop).__name__,flush=True); loop.close()",
    "socketpair": "import socket,faulthandler; faulthandler.dump_traceback_later(2,repeat=True); print('before_socketpair',flush=True); pair=socket.socketpair(); print('socketpair_created',flush=True); pair[0].close(); pair[1].close()",
}


def as_text(value: str | bytes | None) -> str:
    if value is None:
        return ""
    return value.decode(errors="replace") if isinstance(value, bytes) else value


for name, code in CASES.items():
    try:
        result = subprocess.run(
            [sys.executable, "-u", "-c", code],
            capture_output=True,
            text=True,
            timeout=7,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        print(f"CASE={name} RESULT=TIMEOUT_7S", flush=True)
        print(as_text(exc.stdout), end="", flush=True)
        print(as_text(exc.stderr), end="", flush=True)
    else:
        print(f"CASE={name} RESULT=EXIT_{result.returncode}", flush=True)
        print(result.stdout, end="", flush=True)
        print(result.stderr, end="", flush=True)
