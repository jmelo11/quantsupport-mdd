"""Reconcile the cited Rust tests with the test runner output at a pinned commit."""
import argparse
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SHA = "cf113f7fb3a077482f9bd4e3616cb0431cce926f"
BASE = f"https://github.com/jmelo11/quantsupport/blob/{SHA}/"


def inventory():
    items = [item for path in sorted((ROOT / "src").glob("*.json"))
             for item in json.loads(path.read_text(encoding="utf-8"))]
    items.sort(key=lambda item: item["id"])
    assert len(items) == len({item['id'] for item in items})
    return items


def reconcile(engine, log):
    def git(*args):
        return subprocess.check_output(["git", "-C", engine, *args], text=True).strip()

    assert git("rev-parse", "HEAD") == SHA and not git("status", "--porcelain", "--untracked-files=no")
    output = log.read_text(encoding="utf-8")
    passed = sorted(re.findall(r"^test (\S+) \.\.\. ok$", output, re.MULTILINE))
    assert f"test result: ok. {len(passed)} passed; 0 failed" in output and len(passed) == len(set(passed)) and passed
    index = {}
    for item in inventory():
        for path in item["source"]:
            assert (engine / path).is_file(), path
        for path, test, _ in item["checks"]:
            lines = (engine / path).read_text(encoding="utf-8").splitlines()
            numbers = [n for n, line in enumerate(lines, 1)
                       if re.search(r"\bfn\s+" + re.escape(test) + r"\s*\(", line)]
            names = [name for name in passed if name.endswith("::" + test)]
            if len(names) > 1:
                names = [name for name in names if Path(path).stem in name.split("::")]
            assert len(numbers) == len(names) == 1, (path, test, numbers, names)
            index[path + "#" + test] = {"line": numbers[0], "test": names[0]}
    evidence = ROOT / "evidence"
    (evidence / "passed.txt").write_text("\n".join(passed) + "\n")
    (evidence / "references.json").write_text(
        json.dumps({"commit": SHA, "references": index}, ensure_ascii=False, indent=2) + "\n")
    print(f"{len(passed)} tests passed, {len(index)} distinct references verified")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", type=Path, required=True)
    parser.add_argument("--log", type=Path, required=True)
    options = parser.parse_args()
    reconcile(options.engine, options.log)
