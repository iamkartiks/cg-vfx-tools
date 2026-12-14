"""Run the official image model out of process without shell interpolation."""
import os
from pathlib import Path
import tempfile
import subprocess


def start(python, repo, data, image, output, variations, seed):
    exe, repo, data, image, output = [Path(s).expanduser().absolute()
                                      for s in (python, repo, data, image, output)]
    script = repo / "scripts" / "image_to_hair.py"
    for path in (exe, script, image):
        if not path.is_file():
            raise ValueError("File not found — " + str(path))
    if not (data / "ckpt").is_dir():
        raise ValueError("Select the HairDeck workspace containing ckpt, data and third_party.")
    if not 1 <= variations <= 4 or not 0 <= seed <= 2**31:
        raise ValueError("Invalid seed or variation count.")
    output.mkdir(parents=True, exist_ok=True)
    job = Path(tempfile.mkdtemp(prefix="clumpkit_", dir=str(output)))
    command = [str(exe), "-u", str(script), str(image), "--out", str(job),
               "--n", str(variations), "--seed", str(seed)]
    env = {k:v for k,v in os.environ.items()
           if k not in ("PYTHONHOME", "PYTHONPATH", "QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH",
                        "PYTHONEXECUTABLE", "__PYVENV_LAUNCHER__", "VIRTUAL_ENV")}
    env["HAIRDECK_ROOT"] = str(data)
    env["PATH"] = str(exe.parent) + os.pathsep + env.get("PATH", "")
    with (job / "generation.log").open("w", encoding="utf-8") as log:
        process = subprocess.Popen(command, cwd=str(repo), env=env, stdout=log, stderr=subprocess.STDOUT,
                                   stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return process, job, job / image.stem

