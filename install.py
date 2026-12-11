"""One-command setup: virtual environment, dependencies, OCR model and .env.

Usage:
    python install.py [--models-dir DIR] [--run]
"""

import argparse
import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
BIN = VENV / ("Scripts" if os.name == "nt" else "bin")
PYTHON = BIN / ("python.exe" if os.name == "nt" else "python")
LIT = BIN / ("lit.exe" if os.name == "nt" else "lit")
MIN_PYTHON = (3, 12)

TESSERACT_PATHS = [
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    "/opt/homebrew/bin/tesseract",
    "/usr/local/bin/tesseract",
]
TESSERACT_HELP = {
    "nt": "winget install UB-Mannheim.TesseractOCR",
    "posix": "brew install tesseract   (macOS)  or  sudo apt install tesseract-ocr   (Ubuntu/Debian)",
}


def step(message: str) -> None:
    print(f"\n==> {message}", flush=True)


def run(cmd: list, **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run([str(part) for part in cmd], cwd=ROOT, **kwargs)


def set_env_value(env_file: Path, key: str, value: str) -> None:
    """Set KEY=value in .env unless the user already gave it a value."""
    lines = env_file.read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines):
        if line.startswith(f"{key}="):
            if line.split("=", 1)[1].strip():
                return
            lines[i] = f"{key}={value}"
            break
    else:
        lines.append(f"{key}={value}")
    env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")


def find_tesseract() -> str | None:
    found = shutil.which("tesseract")
    if found:
        return found
    return next((p for p in TESSERACT_PATHS if Path(p).exists()), None)


def model_installed(models_dir: Path) -> bool:
    return (models_dir / "ocria-nano" / "manifest.json").exists()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--models-dir", type=Path, default=ROOT / "models" / "liteparse",
                        help="where the OCR model is stored (default: ./models/liteparse)")
    parser.add_argument("--no-demo", action="store_true", help="skip the demo users, clients and sample invoices")
    parser.add_argument("--run", action="store_true", help="start the app when setup finishes")
    args = parser.parse_args()
    models_dir = args.models_dir.resolve()

    if sys.version_info < MIN_PYTHON:
        print(f"Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]} or newer is needed; this is {sys.version.split()[0]}.")
        return 1

    step("Creating the virtual environment (.venv)")
    if not PYTHON.exists():
        venv.create(VENV, with_pip=True)
    else:
        print("already exists")

    step("Installing the app's packages")
    run([PYTHON, "-m", "pip", "install", "--quiet", "--upgrade", "pip"])
    if run([PYTHON, "-m", "pip", "install", "--quiet", "-r", "requirements.txt"]).returncode:
        print("Installing requirements.txt failed; see the error above.")
        return 1

    step("Installing the OCR engine (OCRia-nano) and its model, about 80 MB")
    ocr_ready = False
    if run([PYTHON, "-m", "pip", "install", "--quiet", "-r", "requirements-optional.txt"]).returncode:
        print("OCRia-nano could not be installed; the app will use Tesseract instead.")
    elif model_installed(models_dir):
        print(f"model already in {models_dir}")
        ocr_ready = True
    else:
        models_dir.mkdir(parents=True, exist_ok=True)
        env = {**os.environ, "LITEPARSE_MODEL_DIR": str(models_dir)}
        if run([LIT, "models", "pull", "ocria-nano"], env=env).returncode or not model_installed(models_dir):
            print("The OCR model could not be downloaded (network?); the app will use Tesseract instead.")
        else:
            ocr_ready = True

    step("Looking for Tesseract (backup OCR)")
    tesseract = find_tesseract()
    if tesseract:
        print(tesseract)
    else:
        print("not found. " + ("Fine, OCRia-nano is installed." if ocr_ready else "Scans and photos need an OCR engine."))
        print("To install it:", TESSERACT_HELP.get(os.name, TESSERACT_HELP["posix"]))

    step("Writing .env")
    env_file = ROOT / ".env"
    if not env_file.exists():
        shutil.copyfile(ROOT / ".env.example", env_file)
        print("created from .env.example")
    if ocr_ready:
        set_env_value(env_file, "LITEPARSE_MODEL_DIR", str(models_dir))
    if tesseract and not shutil.which("tesseract"):
        set_env_value(env_file, "TESSERACT_CMD", tesseract)

    step("Checking the installation")
    check = "import fastapi, sqlalchemy, pymupdf, pytesseract, app.main"
    if run([PYTHON, "-c", check], stdout=subprocess.DEVNULL).returncode:
        print("The app could not be imported; see the error above.")
        return 1

    if not args.no_demo:
        step("Loading the demo data: 3 clients, 150 sample invoices, 3 logins (about 3 minutes)")
        if run([PYTHON, "-m", "app.cli", "seed-demo"], env={**os.environ, "EXTRACTOR": "local"}).returncode:
            print("The demo data could not be loaded; the app still works. Retry: python -m app.cli seed-demo")

    start = f"{PYTHON} -m uvicorn app.main:app --port 8000"
    print(f"\nSetup finished. Start the app with:\n    {start}\nthen open http://localhost:8000")
    if not args.no_demo:
        print("Sign in as admin / Admin@demo1 (sees every client), asha / Asha@demo1 (two clients) or "
              "ravi / Ravi@demo1 (one client). These are demo accounts: change them before real use.")
    else:
        print("Create the first administrator: python -m app.cli create-user NAME --name \"Full Name\" --role admin")
    print("Optional: add SARVAM_API_KEY to .env for the paid second reading of doubtful invoices.")
    if args.run:
        return run([PYTHON, "-m", "uvicorn", "app.main:app", "--port", "8000"]).returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())
