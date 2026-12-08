"""PreToolUse guard (Listing 7, in Python so it also runs on Windows).
Exit code 2 blocks the call when the target is the risk file or a secret."""
import json, re, sys

try:
    data = json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
except Exception:
    sys.exit(0)
f = (data.get("tool_input") or {}).get("file_path") or ""
p = f.replace("\\", "/")
if re.search(r"(^|/)(risk|signatures)/", p) or re.search(r"(^|/)[^/]*\.env[^/]*$", p):
    print(f"blocked: {f} is operator-only", file=sys.stderr)
    sys.exit(2)
sys.exit(0)
