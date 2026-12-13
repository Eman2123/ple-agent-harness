#!/usr/bin/env python3
"""Generic deliverable checks, run inside the task container (stdlib only).

Usage: c01_validate.py ROOT MARKER
Checks files under ROOT (and the usual output folders) that were created or
changed after MARKER's modification time. Exit code 0: nothing wrong found,
1: problems found (listed on stdout), 2: could not run the check.
"""
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
import zipfile

ROOT = sys.argv[1] if len(sys.argv) > 1 else "."
MARKER = sys.argv[2] if len(sys.argv) > 2 else ""
EXTRA = ["/app/output", "/filesystem", "/app/files"]
SKIP = {".git", "node_modules", "__pycache__", ".venv", "venv", "site-packages"}
MAX_BYTES = 60 * 1024 * 1024
MAX_SEEN = 20000
OFFICE = (".docx", ".xlsx", ".pptx")

try:
    SINCE = os.path.getmtime(MARKER)
except OSError:
    sys.exit(2)

problems = []


def fail(label, msg):
    problems.append("%s: %s" % (label, msg))


def near(text, pos, width=60):
    return repr(text[max(0, pos - width):pos + width])


def json_error(text):
    try:
        json.loads(text)
    except ValueError as exc:
        pos = getattr(exc, "pos", 0)
        return "invalid JSON (%s) near %s" % (exc, near(text, pos))
    return None


def check_ifc_text(label, text):
    stripped = text.strip()
    if not stripped.startswith("ISO-10303-21;"):
        fail(label, "a STEP file must start with ISO-10303-21;")
    if not stripped.endswith("END-ISO-10303-21;"):
        fail(label, "a STEP file must end with END-ISO-10303-21;")
    defined, refs = set(), set()
    buf, cur, strings = [], [], []
    in_str, depth, start, i, n = False, 0, 0, 0, len(text)
    while i < n:
        c = text[i]
        if in_str:
            if c == "'":
                if i + 1 < n and text[i + 1] == "'":
                    cur.append("'")
                    i += 2
                    continue
                in_str = False
                strings.append("".join(cur))
                cur = []
                buf.append("''")
            else:
                cur.append(c)
        elif c == "'":
            in_str = True
        elif c == ";":
            stmt = "".join(buf).strip()
            if depth != 0:
                fail(label, "unbalanced parentheses (%+d) in the statement at char %d: %s" % (depth, start, stmt[:80]))
            m = re.match(r"#(\d+)\s*=", stmt)
            if m:
                defined.add(int(m.group(1)))
                refs.update(int(r) for r in re.findall(r"#(\d+)", stmt[m.end():]))
            for sv in strings:
                if sv.lstrip()[:1] in ("{", "["):
                    err = json_error(sv)
                    if err:
                        fail(label, "JSON text inside a STEP string (statement at char %d): %s" % (start, err))
            buf, strings, depth, start = [], [], 0, i + 1
        else:
            buf.append(c)
            if c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
        i += 1
    if in_str:
        fail(label, "a string literal is never closed")
    missing = sorted(refs - defined)
    if missing:
        fail(label, "references to undefined entities: %s" % ", ".join("#%d" % r for r in missing[:10]))


def read_text(path):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return f.read()


def check_zip(path):
    try:
        z = zipfile.ZipFile(path)
    except Exception as exc:
        fail(path, "not a valid zip or office file (%s)" % exc)
        return
    with z:
        bad = z.testzip()
        if bad:
            fail(path, "corrupt member %s" % bad)
        names = z.namelist()
        if path.lower().endswith(OFFICE) and "[Content_Types].xml" not in names:
            fail(path, "office file without [Content_Types].xml")
        for name in names:
            low = name.lower()
            if z.getinfo(name).file_size > 20 * 1024 * 1024:
                continue
            if low.endswith(".json"):
                err = json_error(z.read(name).decode("utf-8", "replace"))
                if err:
                    fail(path, "%s: %s" % (name, err))
            elif low.endswith(".ifc"):
                check_ifc_text("%s!%s" % (path, name), z.read(name).decode("utf-8", "replace"))
            elif low.endswith(".py"):
                try:
                    compile(z.read(name).decode("utf-8", "replace"), name, "exec")
                except SyntaxError as exc:
                    fail(path, "%s: Python syntax error line %s: %s" % (name, exc.lineno, exc.msg))
            elif low.endswith(".xml") or low.endswith(".rels"):
                try:
                    ET.fromstring(z.read(name))
                except ET.ParseError as exc:
                    fail(path, "%s: bad XML (%s)" % (name, exc))


def check_file(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".json":
        err = json_error(read_text(path))
        if err:
            fail(path, err)
    elif ext == ".py":
        try:
            compile(read_text(path), path, "exec")
        except SyntaxError as exc:
            fail(path, "Python syntax error line %s: %s" % (exc.lineno, exc.msg))
    elif ext == ".ifc":
        check_ifc_text(path, read_text(path))
    elif ext == ".xml":
        try:
            ET.parse(path)
        except ET.ParseError as exc:
            fail(path, "bad XML (%s)" % exc)
    elif ext in (".zip",) + OFFICE:
        check_zip(path)
    else:
        return False
    return True


roots = []
for r in [ROOT] + EXTRA:
    r = os.path.realpath(r)
    if os.path.isdir(r) and r not in roots:
        roots.append(r)
seen, files = set(), []
for r in roots:
    for d, dirs, names in os.walk(r):
        dirs[:] = [x for x in dirs if x not in SKIP]
        for nm in names:
            p = os.path.join(d, nm)
            if p in seen or len(seen) > MAX_SEEN:
                continue
            seen.add(p)
            try:
                st = os.stat(p)
            except OSError:
                continue
            if st.st_mtime > SINCE and st.st_size <= MAX_BYTES:
                files.append(p)

checked = 0
for p in files:
    try:
        if check_file(p):
            checked += 1
    except Exception:
        pass

if problems:
    print("PROBLEMS FOUND (%d):" % len(problems))
    for line in problems[:12]:
        print("- " + line[:500])
    sys.exit(1)
print("OK: %d file(s) checked" % checked)
sys.exit(0)

