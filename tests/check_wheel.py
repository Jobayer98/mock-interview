"""Run after uv build --wheel. Test each installed distribution away from the source tree."""
import subprocess
import tempfile
from pathlib import Path


def check(live: bool):
    wheel = max(Path("dist").glob("mockinterview-*.whl"), key=lambda p: p.stat().st_mtime).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        deps = root / "requirements.txt"
        extras = ["--extra", "live"] if live else []
        subprocess.run(["uv", "export", "--frozen", "--no-emit-project", "--no-dev", *extras,
                        "--output-file", str(deps)], check=True, stdout=subprocess.DEVNULL)
        subprocess.run(["uv", "venv", str(root / "env"), "--python", "3.12"], check=True)
        python = next((root / "env").glob("*/python.exe"), root / "env/bin/python")
        subprocess.run(["uv", "pip", "install", "--python", str(python), "-r", str(deps),
                        str(wheel) + ("[live]" if live else "")], cwd=root, check=True)
        code = "from mockinterview.bank.loader import load_questions, validate_questions; " \
               "q = load_questions(); assert len(q) >= 10 and not validate_questions(q); " \
               "from mockinterview.cli import main; from mockinterview.interview.planning import phase_bank; " \
               "assert len(phase_bank()) >= 30; from mockinterview.web import server; " \
               "assert all(server.Path(server.__file__).with_name(name).is_file() for name, _ in server.ASSETS.values())"
        if live:
            code += "; import mockinterview.live.agent"
        subprocess.run([str(python), "-I", "-c", code], cwd=root, check=True)
        print("Installed wheel passed", "live" if live else "core", flush=True)


if __name__ == "__main__":
    check(False)
    check(True)
