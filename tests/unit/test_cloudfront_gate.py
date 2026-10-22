"""Exercise the CloudFront invite gate with a synthetic credential."""

from __future__ import annotations

import base64
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest


def test_invite_gate_rejects_missing_or_wrong_password_and_strips_headers() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is needed to execute the CloudFront function locally")

    root = Path(__file__).resolve().parents[2]
    template = (
        root / "infra" / "terraform" / "aws" / "templates" / "invite-gate.js.tftpl"
    ).read_text(encoding="utf-8")
    valid_header = (
        "Basic " + base64.b64encode(b"glassbox:synthetic-test-secret").decode()
    )
    digest = hashlib.sha256(valid_header.encode()).hexdigest()
    function = template.replace("${invite_digest}", digest)
    harness = """
const vm = require('vm');
const sandbox = {require};
vm.runInNewContext(process.argv[1], sandbox);
function call(value) {
  const headers = {'x-glassbox-authenticated-user': {value: 'forged'},
                   'x-glassbox-expected-origin': {value: 'https://evil.test'},
                   'x-glassbox-origin-verify': {value: 'forged'}};
  if (value) headers.authorization = {value};
  return sandbox.handler({request: {headers}});
}
const results = [call(''), call('Basic invalid'), call(process.argv[2])];
console.log(JSON.stringify(results));
"""
    completed = subprocess.run(
        [node, "-e", harness, function, valid_header],
        capture_output=True,
        check=True,
        text=True,
    )
    missing, wrong, accepted = json.loads(completed.stdout)
    assert missing["statusCode"] == 401
    assert wrong["statusCode"] == 401
    assert "authorization" not in accepted["headers"]
    assert "x-glassbox-authenticated-user" not in accepted["headers"]
    assert "x-glassbox-expected-origin" not in accepted["headers"]
    assert "x-glassbox-origin-verify" not in accepted["headers"]
