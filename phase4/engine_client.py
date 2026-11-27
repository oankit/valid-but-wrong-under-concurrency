"""Python client for dw-serve (incremental official Dogwood v1.2.0 engine).

One long-lived `docker run -i dw-serve:v1.2.0` process; load a policy, then feed trace
lines one at a time and get each decision's verdict. Semantics are those of
`dogwood replay` on the same lines (checked by phase4/check_engine.py).
"""
from __future__ import annotations

import json
import os
import subprocess
from typing import Optional

IMAGE = "dw-serve:v1.2.0"


class EngineError(RuntimeError):
    pass


class Engine:
    def __init__(self, image: str = IMAGE):
        # DW_SERVE_BIN: run the dw-serve binary directly (no Docker), e.g. on a server. The
        # binary is the one copied out of the dw-serve:v1.2.0 image (checked by its sha256).
        native = os.environ.get("DW_SERVE_BIN")
        cmd = [native] if native else ["docker", "run", "--rm", "-i", image]
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1,
                                  encoding="utf-8")

    def _ask(self, msg: dict) -> dict:
        assert self.p.stdin and self.p.stdout
        try:
            self.p.stdin.write(json.dumps(msg) + "\n")
            self.p.stdin.flush()
            line = self.p.stdout.readline()
        except OSError as e:                      # broken pipe: the container is gone
            raise EngineError(f"engine exited: {e}") from e
        if not line:
            raise EngineError("engine exited: " + (self.p.stderr.read() if self.p.stderr else ""))
        out = json.loads(line)
        if not out.get("ok"):
            raise EngineError(out.get("error", "unknown error"))
        return out

    def load(self, policy: str, schema: str, event_schema: Optional[str]) -> None:
        self._ask({"op": "load", "policy": policy, "schema": schema, "event_schema": event_schema})

    def validate(self, policy: str, schema: str, event_schema: Optional[str]) -> tuple[bool, list[str]]:
        """As `dogwood validate`: (passed, error messages). Warnings do not fail."""
        out = self._ask({"op": "validate", "policy": policy, "schema": schema, "event_schema": event_schema})
        return bool(out["passed"]), list(out.get("errors", []))

    def reset(self) -> None:
        self._ask({"op": "reset"})

    def event(self, line: str) -> Optional[str]:
        """Feed one trace line. Returns 'ALLOW'/'DENY' for a decision, None otherwise.
        Raises if the engine rejected the event (non-conforming)."""
        out = self._ask({"op": "event", "line": line})
        if out.get("rejected"):
            raise EngineError("rejected: " + out["rejected"])
        if out.get("errors"):
            # an error-driven deny is not a policy verdict; surface it
            return "DENY_ERROR"
        return out.get("verdict")

    def close(self) -> None:
        if self.p.poll() is None:
            self.p.stdin.close()  # type: ignore[union-attr]
            self.p.wait(timeout=30)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
