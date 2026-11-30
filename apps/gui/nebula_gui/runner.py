"""Run a typed Nebula command from inside a GUI: leave the GUI, run it in the real terminal (so you see every step, exactly like the CLI),
then come back when you press Enter."""
import os
import shlex
import subprocess

from nebula_core import paths


def run_command(ui, line):
    line = (line or "").strip().lstrip(":!/ ").strip()
    if not line:
        return False
    try:
        args = shlex.split(line)
    except ValueError as e:
        ui.message("Could not read that command", [str(e)])
        return False
    env = dict(os.environ, NEBULA_HOME=paths.home(), NEBULA_CFG=paths.cfg())

    def go():
        print("\n\x1b[2m$ nebula %s\x1b[0m\n" % line)
        subprocess.call(["bash", os.path.join(paths.home(), "bin", "nebula")] + args, env=env)
        try:
            input("\n\x1b[2mPress Enter to return to the GUI \x1b[0m")
        except EOFError:
            pass
    ui.suspend(go)
    return True


def ask_and_run(ui, hint="e.g. battery · svn <link> -a · weather nairobi · help"):
    line = ui.prompt("Run a Nebula command", "", hint)
    return run_command(ui, line) if line else False
