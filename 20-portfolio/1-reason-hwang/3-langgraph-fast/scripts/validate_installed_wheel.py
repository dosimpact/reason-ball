"""Build and start the installed wheel in an isolated environment."""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from importlib.util import find_spec
from pathlib import Path
from tarfile import open as open_tar
from urllib.error import URLError
from urllib.request import Request, urlopen

PACKAGE = Path(__file__).resolve().parents[1]


def verify_installation():
    from graph.subgraphs.openui_output.prompts.catalog import load_openui_catalog
    from server.postgres_run_manager import execution_version
    from settings import DEFAULT_BFF_URL, DEFAULT_UI_VALIDATOR_URL

    for module in ("settings", "server.server", "graph.subgraphs.openui_output.prompts.catalog"):
        spec = find_spec(module)
        assert spec and spec.origin
        assert Path(spec.origin).resolve().is_relative_to(Path(sys.prefix).resolve()), spec.origin
    assert len(execution_version()) == 64
    assert load_openui_catalog().strip()
    assert DEFAULT_BFF_URL == "http://127.0.0.1:2980"
    assert DEFAULT_UI_VALIDATOR_URL == "http://127.0.0.1:2983/api/sec-ui/validate"


def get_json(url, *, data=None):
    request = Request(url, data=data, headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=5) as response:
        return json.load(response)


def verify_server(python, workspace, env):
    with (
        socket.socket() as listener,
        (workspace / "uvicorn.log").open("w+") as log,
    ):
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        fd = listener.fileno()
        process = subprocess.Popen(
            [str(python), "-I", "-m", "uvicorn", "server.server:app", "--fd", str(fd)],
            cwd=workspace,
            env=env,
            pass_fds=(fd,),
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        listener.close()
        try:
            deadline = time.monotonic() + 120
            while process.poll() is None and time.monotonic() < deadline:
                try:
                    assert get_json(url + "/health") == {"status": "ok"}
                except (URLError, TimeoutError):
                    time.sleep(0.2)
                else:
                    break
            else:
                raise RuntimeError("The installed FastAPI server did not start")
            assert get_json(url + "/health/runtime")["mode"] == "memory"
            assert "/assistants/search" in get_json(url + "/openapi.json")["paths"]
            assistants = get_json(url + "/assistants/search", data=b'{"limit":100}')
            assert {"main_graph", "research_canvas_agent"} <= {row["graph_id"] for row in assistants}
        except BaseException:
            log.seek(0)
            print(log.read(), file=sys.stderr)
            raise
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


def main():
    with tempfile.TemporaryDirectory(prefix="langgraph-wheel-") as temporary:
        workspace = Path(temporary)
        venv = workspace / "venv"
        requirements = workspace / "requirements.txt"
        subprocess.run(
            ["uv", "build", "--out-dir", str(workspace)],
            cwd=PACKAGE,
            check=True,
        )
        source_archive, = workspace.glob("*.tar.gz")
        with open_tar(source_archive) as archive:
            assert all(
                not any(part.startswith(".env") and part != ".env.example" for part in Path(name).parts)
                for name in archive.getnames()
            ), "Source distribution contains a local environment file"
        subprocess.run(
            [
                "uv", "export", "--locked", "--no-dev", "--no-emit-project",
                "--output-file", str(requirements), "--quiet",
            ],
            cwd=PACKAGE,
            check=True,
        )
        wheel, = workspace.glob("*.whl")
        subprocess.run(["uv", "venv", "--python", sys.executable, str(venv)], cwd=workspace, check=True)
        python = venv / "bin" / "python"
        subprocess.run(
            ["uv", "pip", "install", "--quiet", "--python", str(python), "-c", str(requirements), str(wheel)],
            cwd=workspace,
            check=True,
        )
        # White-list basic process settings to exclude .env, PYTHONPATH and service configuration.
        env = {key: os.environ[key] for key in ("PATH", "TMPDIR", "LANG") if key in os.environ}
        env["HOME"] = str(workspace)
        verifier = workspace / Path(__file__).name
        shutil.copyfile(__file__, verifier)
        subprocess.run(
            [str(python), "-I", str(verifier), "--verify-installation"],
            cwd=workspace,
            env=env,
            check=True,
            timeout=120,
        )
        verify_server(python, workspace, env)
    print("Installed-wheel startup, OpenAPI, OpenUI catalog and execution version passed.")


if __name__ == "__main__":
    if sys.argv[1:] == ["--verify-installation"]:
        verify_installation()
    else:
        main()
