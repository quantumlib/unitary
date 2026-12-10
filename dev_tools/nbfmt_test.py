# Copyright 2026 The Unitary Authors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Tests for dev_tools/nbfmt pinned commit and SHA-256 verification (#232)."""

import hashlib
import os
import pathlib
import stat
import subprocess

_SCRIPT_PATH = pathlib.Path(__file__).resolve().parent / "nbfmt"


def _run_stubbed(
    tmp_path: pathlib.Path, nb_bytes: bytes, tf_bytes: bytes, nb_sha: str, tf_sha: str
):
    repo_root = tmp_path / "repo"
    (repo_root / "dev_tools").mkdir(parents=True)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    payloads = {
        "check/nbformat": nb_bytes,
        "dev_tools/requirements/deps/tensorflow-docs.txt": tf_bytes,
    }
    wget = bin_dir / "wget"
    wget.write_text(
        "#!/usr/bin/env python3\nimport sys, pathlib\n"
        f"payloads = {payloads!r}\n"
        "args = sys.argv[1:]\nout = args[args.index('-O') + 1]\n"
        "url = [a for a in args if not a.startswith('-') and a != out][0]\n"
        "for s, d in payloads.items():\n"
        "    if url.endswith(s): pathlib.Path(out).write_bytes(d); sys.exit(0)\n"
        "sys.exit(1)\n",
        encoding="utf-8",
    )
    wget.chmod(wget.stat().st_mode | stat.S_IXUSR)
    pip = bin_dir / "pip"
    pip.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
    pip.chmod(pip.stat().st_mode | stat.S_IXUSR)
    env = {
        **os.environ,
        "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
        "NBFMT_REPO_ROOT": str(repo_root),
        "NBFMT_CIRQ_BASE_URL": "https://example.invalid/Cirq/pinned",
        "NBFMT_NBFORMAT_SHA256": nb_sha,
        "NBFMT_TF_DOCS_SHA256": tf_sha,
    }
    return repo_root, subprocess.run(
        ["bash", str(_SCRIPT_PATH)], env=env, capture_output=True, text=True
    )


def test_nbfmt_pins_commit_and_verifies_sha256(tmp_path: pathlib.Path):
    script = _SCRIPT_PATH.read_text(encoding="utf-8")
    assert "raw.githubusercontent.com/quantumlib/Cirq/main" not in script
    assert 'cirq_commit="2975d10912acd4183838f5c1ddba8f278faedb2a"' in script

    nb = b'#!/usr/bin/env bash\necho "Run check/nbformat --apply to format"\nexit 0\n'
    tf = b"tensorflow-docs==2024.2.5.73858\n"
    root, ok = _run_stubbed(
        tmp_path / "ok",
        nb,
        tf,
        hashlib.sha256(nb).hexdigest(),
        hashlib.sha256(tf).hexdigest(),
    )
    assert ok.returncode == 0, ok.stderr
    assert "dev_tools/nbfmt --apply" in ok.stdout
    assert (root / "dev_tools" / "nbformat").is_file()

    bad_root, bad = _run_stubbed(
        tmp_path / "bad",
        b"#!/usr/bin/env bash\necho pwned\n",
        b"req\n",
        "0" * 64,
        "1" * 64,
    )
    assert bad.returncode != 0
    assert "SHA-256 mismatch" in bad.stderr
    assert not (bad_root / "dev_tools" / "nbformat").exists()
