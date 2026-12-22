"""radio-lxst as one program (the exe): no name = the launcher with the setup, else the program named first.
radio-lxst station | remote [CALLID] | player | relay | lrctool | server OPTIONS | client OPTIONS
           rnsd | rnstatus (Reticulum's own, for a computer with no Reticulum installed)"""
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")  # numpy: one BLAS thread, not ~350 MB reserved per process
import sys

import launch


def main():
    launch.std_to_nul()
    launch.std_replace()
    if os.path.isfile(os.path.join(launch.HERE, "ffmpeg.exe" if os.name == "nt" else "ffmpeg")):
        os.environ["PATH"] = launch.HERE + os.pathsep + os.environ.get("PATH", "")  # ffmpeg put beside the exe
    args = sys.argv[1:]
    name = args[0] if args and args[0] in launch.APPS else None
    if name is None:
        if args and args[0] in ("-h", "--help", "help"):
            print(__doc__)
            return 0
        import launcher
        return launcher.main(args)
    script, *first = launch.APPS[name]
    launch.APP = "station" if name == "remote" else name
    rest = args[1:]
    sys.argv = [sys.argv[0]] + list(first) + rest
    if name == "bpm-json":
        import json
        import bpm
        print(json.dumps(bpm.analyse(rest[0])), flush=True)
        return 0
    if name == "stamp":
        import client_lxmf
        client_lxmf.stamp_child(rest[0], rest[1])
        return 0
    if not script.endswith(".py"):
        import importlib
        sys.argv[0] = name
        return importlib.import_module(script).main()
    module = __import__(script[:-3])
    return module.main()


if __name__ == "__main__":
    if os.name == "nt":
        import multiprocessing
        multiprocessing.freeze_support()  # stamp workers of RNS start this exe again
    sys.exit(main() or 0)
