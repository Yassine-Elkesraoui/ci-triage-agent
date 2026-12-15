"""Run an unchanged module's main() under an audit hook that records every file opened and every socket connect.

    python audit_open.py <module> <args...>      e.g. ci_triage.evaluation.hybrid_run --backend gemini ...
    python audit_open.py --import-only <module>  import the module only, run nothing

At the end it prints the data files opened (not Python code or DLLs), whether any is under the lab (labels and
lab records live there), and the number of socket connects. It never prints file contents.
"""
import os
import sys

REPO = os.path.normcase(r"C:\Users\Pitbull\Documents\ci-triage-agent")
LAB = os.path.join(REPO, "lab")
CODE = (".py", ".pyc", ".pyd", ".dll", ".pth", ".so", ".zip", ".typed")
opened: dict[str, set[str]] = {}
connects = [0]


def hook(event: str, args: tuple) -> None:
    if event == "open" and args and isinstance(args[0], (str, bytes, os.PathLike)):
        path = os.fsdecode(args[0])
        mode = args[1] if len(args) > 1 and isinstance(args[1], str) else "r"
        full = os.path.normcase(os.path.abspath(path))
        if not full.endswith(CODE) and not any(k in full for k in ("__pycache__", "dist-info", "egg-info")):
            opened.setdefault(full, set()).add(mode)
    elif event == "socket.connect":
        connects[0] += 1


def report() -> None:
    print("--- audit: data files opened (path, modes)")
    for full in sorted(opened):
        shown = os.path.relpath(full, REPO) if full.startswith(REPO) else full
        print(f"  {shown}  {sorted(opened[full])}")
    in_lab = [p for p in opened if p.startswith(os.path.normcase(LAB) + os.sep)]
    label_like = [p for p in opened if any(k in p for k in ("injections", "ground_truth", "label"))]
    print(f"--- audit: files under lab/ opened: {bool(in_lab)} ({len(in_lab)}); "
          f"label-like paths opened: {bool(label_like)} ({len(label_like)}); socket connects: {connects[0]}")


def main() -> None:
    sys.addaudithook(hook)
    import_only = sys.argv[1] == "--import-only"
    module = sys.argv[2] if import_only else sys.argv[1]
    args = [] if import_only else sys.argv[2:]
    try:
        mod = __import__(module, fromlist=["main"])
        if not import_only:
            mod.main(args)
    finally:
        report()


if __name__ == "__main__":
    main()
