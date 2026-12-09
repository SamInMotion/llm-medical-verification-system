"""Rebuild the README frontmatter for the Hugging Face Space release.

Takes the frontmatter currently on hf/main, adds `license: mit` if it is missing,
and puts it on top of the README. Run from the repository root with --write.
"""
import re, subprocess, sys

hf = subprocess.run(["git", "show", "hf/main:README.md"], capture_output=True, text=True, encoding="utf-8").stdout.replace("\r\n", "\n")
m = re.match(r"---\n(.*?)\n---\n", hf, re.S)
assert m, "no frontmatter on hf/main"
fm = m.group(1).splitlines()
if not any(l.startswith("license:") for l in fm):
    fm.append("license: mit")
ours = open("README.md", encoding="utf-8", newline="").read()
assert "\r" not in ours
m2 = re.match(r"---\n.*?\n---\n+", ours, re.S)
body = ours[m2.end():] if m2 else ours
new = "---\n" + "\n".join(fm) + "\n---\n\n" + body.lstrip("\n")
print("our README had frontmatter:", bool(m2))
print("frontmatter used:\n" + "\n".join(fm))
if "--write" in sys.argv:
    open("README.md", "w", encoding="utf-8", newline="").write(new)
    print("WRITTEN")
