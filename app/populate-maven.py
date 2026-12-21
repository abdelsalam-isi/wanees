#!/usr/bin/env python3
"""Populate a local file Maven repo by iterating Gradle resolution.

Runs `gradle :app:assembleDebug`, parses missing coordinates from the
output, fetches POM/.module/JAR/AAR via curl from the public repos
(google, mavenCentral, plugin portal, jitpack), repeats until resolution
passes or a non-resolution error remains. Clean logs: coordinates only.
"""
import os, re, subprocess, sys, xml.etree.ElementTree as ET

REPO = "/home/hatch/workspace/tools/local-maven"
APP = "/home/hatch/workspace/wanees-app/android/src/android"
GRADLE = "/home/hatch/workspace/tools/gradle-8.11.1/bin/gradle"
ENV = dict(os.environ)
ENV.update({
    "https_proxy": "http://198.19.0.1:3128",
    "http_proxy": "http://198.19.0.1:3128",
    "NO_PROXY": "localhost,127.0.0.1",
    "JAVA_HOME": "/home/hatch/workspace/tools/jdk-21",
    "ANDROID_HOME": "/home/hatch/workspace/tools/android-sdk",
    "ANDROID_SDK_ROOT": "/home/hatch/workspace/tools/android-sdk",
    "GRADLE_USER_HOME": "/home/hatch/workspace/tools/gradle-home",
    "GRADLE_OPTS": "-Djava.net.preferIPv4Stack=true",
})

BASES = {
    "google": "https://dl.google.com/dl/android/maven2",
    "central": "https://repo.maven.apache.org/maven2",
    "portal": "https://plugins.gradle.org/m2",
    "jitpack": "https://jitpack.io",
}

def order_for(group, name):
    if group.startswith("com.github."):
        return ["jitpack", "central"]
    if name.endswith(".gradle.plugin"):
        return ["portal", "google", "central"]
    if group.startswith(("androidx.", "com.android", "com.google.android", "com.google.gms", "com.google.firebase")):
        return ["google", "central", "portal"]
    return ["central", "google", "portal", "jitpack"]

def path_of(group, name, version):
    return f"{group.replace('.', '/')}/{name}/{version}"

def curl(url, dest):
    r = subprocess.run(["curl", "-sfL", "--max-time", "120", "-o", dest, url],
                       env=ENV, capture_output=True)
    return r.returncode == 0 and os.path.exists(dest) and os.path.getsize(dest) > 0

NATIVE_MARKERS = ("ios", "macos", "tvos", "watchos", "linux", "mingw", "wasm", "native", "js")

def variant_wanted(var):
    """Android builds only select android/jvm variants. Redirects
    (available-at) are followed only for android/jvm/common variants."""
    attrs = var.get("attributes", {})
    ptype = str(attrs.get("org.jetbrains.kotlin.platform.type", "")).lower()
    if ptype:
        return ptype in ("android", "jvm", "common")
    vname = str(var.get("name", "")).lower()
    return not any(m in vname for m in NATIVE_MARKERS)

FAILFILE = os.path.join(REPO, ".fetch-fails.json")
_failed = set()
try:
    import json as _j
    _failed = set(_j.load(open(FAILFILE)))
except Exception:
    pass

def _mark_failed(key):
    _failed.add(key)
    try:
        import json as _j
        _j.dump(sorted(_failed), open(FAILFILE, "w"))
    except Exception:
        pass

_visited = set()

def fetch(group, name, version, depth=0):
    key = f"{group}:{name}:{version}"
    if key in _failed:
        return False
    if key in _visited:
        return True
    _visited.add(key)
    rel = path_of(group, name, version)
    d = os.path.join(REPO, rel)
    os.makedirs(d, exist_ok=True)
    pom = os.path.join(d, f"{name}-{version}.pom")
    got_base = None
    if os.path.exists(pom):
        got_base = order_for(group, name)[0]
    else:
        for b in order_for(group, name):
            if curl(f"{BASES[b]}/{rel}/{name}-{version}.pom", pom):
                got_base = b
                break
        if not got_base:
            print(f"  FETCH-FAIL pom {group}:{name}:{version}", flush=True)
            _mark_failed(key)
            return False
    # optional Gradle module metadata
    mod = os.path.join(d, f"{name}-{version}.module")
    if not os.path.exists(mod):
        curl(f"{BASES[got_base]}/{rel}/{name}-{version}.module", mod)
    # follow .module redirects (available-at), variant files, variant deps
    if os.path.exists(mod) and depth < 8:
        try:
            import json as _json
            mdata = _json.load(open(mod))
            for var in mdata.get("variants", []):
                if not variant_wanted(var):
                    continue
                aa = var.get("available-at")
                if aa:
                    fetch(aa["group"], aa["module"], aa["version"], depth=depth + 1)
                for f in var.get("files", []):
                    fname = f.get("name")
                    if fname and not fname.endswith(("-sources.jar", "-javadoc.jar")):
                        dest = os.path.join(d, fname)
                        if not os.path.exists(dest):
                            curl(f"{BASES[got_base]}/{rel}/{fname}", dest)
                for dep in var.get("dependencies", []):
                    dg, dn = dep.get("group"), dep.get("module")
                    dv = (dep.get("version") or {}).get("requires")
                    if dg and dn and dv:
                        fetch(dg, dn, dv, depth=depth + 1)
        except Exception:
            pass
    # packaging from pom
    packaging = "jar"
    parent = None
    try:
        root = ET.parse(pom).getroot()
        ns = {"m": "http://maven.apache.org/POM/4.0.0"}
        pk = root.find("m:packaging", ns)
        if pk is not None and pk.text:
            packaging = pk.text.strip()
        par = root.find("m:parent", ns)
        if par is not None:
            pg = par.findtext("m:groupId", namespaces=ns)
            pn = par.findtext("m:artifactId", namespaces=ns)
            pv = par.findtext("m:version", namespaces=ns)
            if pg and pn and pv:
                parent = (pg.strip(), pn.strip(), pv.strip())
    except Exception:
        pass
    if packaging not in ("pom",):
        exts = [packaging] if packaging in ("jar", "aar") else ["jar", "aar"]
        ok = False
        for ext in exts:
            dest = os.path.join(d, f"{name}-{version}.{ext}")
            if os.path.exists(dest) and os.path.getsize(dest) > 0:
                ok = True
                break
            if curl(f"{BASES[got_base]}/{rel}/{name}-{version}.{ext}", dest):
                ok = True
                break
        if not ok:
            print(f"  FETCH-FAIL artifact {group}:{name}:{version} ({packaging})", flush=True)
    print(f"  fetched {group}:{name}:{version} [{got_base}]", flush=True)
    if parent and depth < 6:
        fetch(*parent, depth=depth + 1)
    # prefetch POM dependencies recursively (front-runs Gradle discovery)
    if depth < 8:
        try:
            root = ET.parse(pom).getroot()
            ns = {"m": "http://maven.apache.org/POM/4.0.0"}
            props = {}
            pel = root.find("m:properties", ns)
            if pel is not None:
                for child in pel:
                    tag = child.tag.split("}")[-1]
                    props[tag] = (child.text or "").strip()
            # inherit properties from parent pom if present
            if parent:
                ppom = os.path.join(REPO, path_of(*parent), f"{parent[1]}-{parent[2]}.pom")
                if os.path.exists(ppom):
                    proot = ET.parse(ppom).getroot()
                    ppel = proot.find("m:properties", ns)
                    if ppel is not None:
                        for child in ppel:
                            tag = child.tag.split("}")[-1]
                            props.setdefault(tag, (child.text or "").strip())
            def resolve(v):
                if v and v.startswith("${") and v.endswith("}"):
                    return props.get(v[2:-1], v)
                return v
            for dep in root.findall("m:dependencies/m:dependency", ns):
                scope = dep.findtext("m:scope", default="compile", namespaces=ns).strip()
                optional = dep.findtext("m:optional", default="false", namespaces=ns).strip()
                if scope in ("test", "provided") or optional == "true":
                    continue
                dg = dep.findtext("m:groupId", namespaces=ns)
                dn = dep.findtext("m:artifactId", namespaces=ns)
                dv = dep.findtext("m:version", namespaces=ns)
                if dg and dn and dv:
                    dv = resolve(dv.strip())
                    if dv.startswith("[") or dv.startswith("(") or "${" in dv:
                        continue
                    if any(m in dn.strip().lower() for m in NATIVE_MARKERS):
                        continue
                    fetch(dg.strip(), dn.strip(), dv, depth=depth + 1)
        except Exception:
            pass
    return True

COORD = re.compile(r"Could not (?:find|resolve) ([\w.\-]+):([\w.\-]+):([\w.\-+]+)")
PLUGIN = re.compile(r"Plugin \[id: '([\w.\-]+)', version: '([\w.\-+]+)'")
FAILED = re.compile(r"Failed to resolve: ([\w.\-]+):([\w.\-]+):([\w.\-+]+)")

def run_gradle():
    cmd = [GRADLE, ":app:assembleDebug", "--console=plain", "--no-daemon",
           "--offline", "--max-workers=1",
           "-Dorg.gradle.jvmargs=-Xmx2560m -Djava.net.preferIPv4Stack=true -Dfile.encoding=UTF-8",
           "-Pkotlin.compiler.execution.strategy=in-process"]
    r = subprocess.run(cmd, cwd=APP, env=ENV, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr

def failed_coords():
    coords = set()
    for conf in ("debugRuntimeClasspath", "debugCompileClasspath", "debugUnitTestRuntimeClasspath", "ksp", "kotlinCompilerPluginClasspath", "kotlinCompilerClasspath", "kspPluginClasspath"):
        cmd = [GRADLE, ":app:dependencies", "--configuration", conf, "--console=plain",
               "--no-daemon", "--offline",
               "-Dorg.gradle.jvmargs=-Xmx1536m -Djava.net.preferIPv4Stack=true -Dfile.encoding=UTF-8"]
        r = subprocess.run(cmd, cwd=APP, env=ENV, capture_output=True, text=True)
        out = r.stdout + r.stderr
        for m in re.finditer(r"([\w.\-]+):([\w.\-]+):([\w.\-+]+)(?:\s*->\s*([\w.\-+]+))?\s+FAILED", out):
            v = (m.group(4) or m.group(3)).rstrip(".")
            coords.add((m.group(1), m.group(2), v))
    return coords

def seed():
    seeds = set()
    for fname in ("build.gradle.kts", "app/build.gradle.kts"):
        p = os.path.join(APP, fname)
        if not os.path.exists(p):
            continue
        text = open(p, encoding="utf-8").read()
        for m in re.finditer(r'"([\w.\-]+):([\w.\-]+):([\w.\-+]+)"', text):
            v = m.group(3)
            if "$" not in v:
                seeds.add((m.group(1), m.group(2), v))
        for m in re.finditer(r'id\("([\w.\-]+)"\)\s*version\s*"([\w.\-+]+)"', text):
            seeds.add((m.group(1), f"{m.group(1)}.gradle.plugin", m.group(2)))
        for m in re.finditer(r'val\s+(\w+)\s*=\s*"([\w.\-+]+)"', text):
            pass
    # version variables like $cameraX: resolve simple val definitions
    text = open(os.path.join(APP, "app/build.gradle.kts"), encoding="utf-8").read()
    vals = dict(re.findall(r'val\s+(\w+)\s*=\s*"([\w.\-+]+)"', text))
    for m in re.finditer(r'"([\w.\-]+):([\w.\-]+):\$(\w+)"', text):
        if m.group(3) in vals:
            seeds.add((m.group(1), m.group(2), vals[m.group(3)]))
    print(f"seeding {len(seeds)} direct coordinates", flush=True)
    for g, n, v in sorted(seeds):
        fetch(g, n, v)

def repair():
    import json as _json
    count = 0
    for root, _dirs, files in os.walk(REPO):
        for fn in files:
            if not fn.endswith(".module"):
                continue
            count += 1
            modpath = os.path.join(root, fn)
            rel = os.path.relpath(root, REPO)
            parts = rel.split(os.sep)
            if len(parts) < 3:
                continue
            version = parts[-1]
            name = parts[-2]
            group = ".".join(parts[:-2])
            try:
                mdata = _json.load(open(modpath))
            except Exception:
                continue
            bases = order_for(group, name)
            for var in mdata.get("variants", []):
                if not variant_wanted(var):
                    continue
                aa = var.get("available-at")
                if aa:
                    fetch(aa["group"], aa["module"], aa["version"])
                for f in var.get("files", []):
                    fname = f.get("name")
                    if fname and not fname.endswith(("-sources.jar", "-javadoc.jar")):
                        dest = os.path.join(root, fname)
                        if not os.path.exists(dest):
                            for b in bases:
                                if curl(f"{BASES[b]}/{rel.replace(os.sep, '/')}/{fname}", dest):
                                    print(f"  repair fetched file {fname} [{b}]", flush=True)
                                    break
                for dep in var.get("dependencies", []):
                    dg, dn = dep.get("group"), dep.get("module")
                    dv = (dep.get("version") or {}).get("requires")
                    if dg and dn and dv:
                        fetch(dg, dn, dv)
    print(f"repair scanned {count} module files", flush=True)

def main():
    if "repair" in sys.argv:
        repair()
    if os.environ.get("POPULATE_SKIP_SEED") == "1":
        print("seed skipped (POPULATE_SKIP_SEED=1)", flush=True)
    else:
        seed()
    max_iter = int(sys.argv[1]) if len(sys.argv) > 1 else 60
    for i in range(1, max_iter + 1):
        print(f"=== iteration {i} ===", flush=True)
        rc, out = run_gradle()
        if "BUILD SUCCESSFUL" in out:
            print("BUILD_SUCCESSFUL", flush=True)
            return 0
        coords = set()
        for m in COORD.finditer(out):
            coords.add((m.group(1), m.group(2), m.group(3).rstrip(".")))
        for m in FAILED.finditer(out):
            coords.add((m.group(1), m.group(2), m.group(3).rstrip(".")))
        for m in PLUGIN.finditer(out):
            pid, ver = m.group(1), m.group(2)
            coords.add((pid, f"{pid}.gradle.plugin", ver))
        # also: "Could not resolve all artifacts for configuration" style with ">" lines
        for m in re.finditer(r"> Could not (?:find|resolve) ([\w.\-]+):([\w.\-]+):([\w.\-+]+)", out):
            coords.add((m.group(1), m.group(2), m.group(3).rstrip(".")))
        # classifier/file misses: "Could not find X.jar (g:n:v)"
        filemiss = []
        for m in re.finditer(r"Could not find ([\w.\-+]+\.(?:jar|aar)) \(([\w.\-]+):([\w.\-]+):([\w.\-+]+)\)", out):
            filemiss.append((m.group(1), m.group(2), m.group(3), m.group(4).rstrip(".")))
        if filemiss:
            print(f"file misses: {len(filemiss)}", flush=True)
            progressed = False
            for fname, g, n, v in filemiss:
                rel = path_of(g, n, v)
                d = os.path.join(REPO, rel)
                os.makedirs(d, exist_ok=True)
                dest = os.path.join(d, fname)
                if os.path.exists(dest):
                    continue
                for b in order_for(g, n):
                    if curl(f"{BASES[b]}/{rel}/{fname}", dest):
                        print(f"  fetched file {fname} [{b}]", flush=True)
                        progressed = True
                        break
                else:
                    print(f"  FETCH-FAIL file {fname}", flush=True)
            if progressed:
                continue
        if not coords:
            fc = failed_coords()
            if fc:
                print(f"FAILED coords from dependency reports: {len(fc)}", flush=True)
                progressed = False
                for g, n, v in sorted(fc):
                    if fetch(g, n, v):
                        progressed = True
                if progressed:
                    continue
            print("NO_MISSING_COORDS — non-resolution failure; tail:", flush=True)
            print("\n".join(out.splitlines()[-40:]), flush=True)
            return 2
        print(f"missing: {len(coords)}", flush=True)
        progressed = False
        for g, n, v in sorted(coords):
            if fetch(g, n, v):
                progressed = True
        if not progressed:
            print("NO_PROGRESS", flush=True)
            print("\n".join(out.splitlines()[-40:]), flush=True)
            return 3
    print("MAX_ITER", flush=True)
    return 4

if __name__ == "__main__":
    sys.exit(main())
