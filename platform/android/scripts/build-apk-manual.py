#!/usr/bin/env python3
"""Manual (no-Gradle) debug APK build for the XSX Studio Android companion.

Why this exists: in the build VM, Java/Gradle cannot reach the network
(the egress proxy breaks JDK TCP tunneling) and free RAM is a few
hundred MB, so the normal Gradle/AGP build cannot run there. curl can
reach Google Maven + Maven Central. This script therefore:

  1. Resolves the compile/runtime dependency graph declared in
     app/build.gradle.kts by walking POMs fetched with curl
     (highest-version mediation, like Gradle), and downloads the
     AAR/JAR artifacts into .manual-cache/ (gitignored).
  2. Merges library AndroidManifest.xml entries (providers/receivers/
     meta-data/permissions) into the app manifest.
  3. Compiles + links resources with aapt2 (generates R.java for the
     app and every library package via --extra-packages).
  4. Compiles R.java with javac and the Kotlin sources with the
     Kotlin compiler embeddable jar (downloaded via curl, or
     $KOTLIN_COMPILER_JAR if set).
  5. Dexes app + library classes with d8, adds assets/jni/services,
     zipaligns, and signs with a generated debug keystore.
  6. Verifies the result with apksigner + aapt dump badging.

Each JVM step runs sequentially with a small heap so the build fits
in low-memory environments. This produces a *debug* APK only; the
Gradle build remains the canonical release path.

Usage:
  python3 scripts/build-apk-manual.py [--resolve-only] [--dry-run]
                                      [--output PATH] [--clean]

Environment:
  ANDROID_SDK_ROOT / ANDROID_HOME   SDK location (else local.properties
                                    sdk.dir, else ~/Android/Sdk, else the
                                    VM toolchain under ~/workspace/.tools)
  JAVA_HOME                         JDK 17 location (else java on PATH,
                                    else the VM toolchain JDK)
  KOTLIN_COMPILER_JAR               kotlin-compiler-embeddable jar to use
                                    instead of downloading 2.0.20
  XSX_MANUAL_JVM_XMX                heap cap per JVM step (default 384m)
  XSX_DEBUG_KEYSTORE                debug keystore to reuse (byte-
                                    comparable rebuilds); generated
                                    under .manual-cache if unset

Downloads are HTTPS-only and verified against the repositories'
published .sha1 checksums; a .sha256 sidecar is written beside the
APK. Gradle (gradlew assembleDebug) remains the normal-machine path.
"""

import argparse
import atexit
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ANDROID_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = ANDROID_DIR.parent.parent
CACHE = ANDROID_DIR / ".manual-cache"
APP_ID = "com.xshanex.xsxstudio"
VERSION_CODE = "1"
VERSION_NAME = "0.1.0"
MIN_SDK = "26"
TARGET_SDK = "34"
KOTLIN_VERSION = "2.0.20"
REPOS = [
    "https://dl.google.com/dl/android/maven2",
    "https://repo1.maven.org/maven2",
]
ANDROID_NS = "http://schemas.android.com/apk/res/android"
TOOLS_NS = "http://schemas.android.com/tools"
ET.register_namespace("android", ANDROID_NS)
ET.register_namespace("tools", TOOLS_NS)
ET.register_namespace("xliff", "urn:oasis:names:tc:xliff:document:1.2")


def log(msg):
    print(f"[manual-apk] {msg}", flush=True)


def run(cmd, env_extra=None, check=True):
    log("$ " + " ".join(str(c) for c in cmd))
    env = dict(os.environ)
    if env_extra:
        env.update(env_extra)
    proc = subprocess.run([str(c) for c in cmd], env=env)
    if check and proc.returncode != 0:
        raise SystemExit(f"command failed ({proc.returncode}): {cmd[0]}")
    return proc.returncode


def curl(url, dest):
    """Download url to dest with curl. Returns True on HTTP success.

    HTTPS only, including redirects: dependency artifacts must never
    arrive over a downgraded connection."""
    if not url.startswith("https://"):
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    rc = subprocess.run(
        ["curl", "-fsSL", "--proto", "=https", "--proto-redir",
         "=https", "--tlsv1.2", "--retry", "2", "--max-time", "300",
         "-o", str(tmp), url],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    ).returncode
    if rc != 0 or not tmp.exists() or tmp.stat().st_size == 0:
        tmp.unlink(missing_ok=True)
        return False
    tmp.replace(dest)
    return True


def _sha1_of(path):
    digest = hashlib.sha1()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_artifact_sha1(group, artifact, version, filename, dest):
    """Check dest against the repository's published .sha1.

    A mismatch is fatal (corrupt or tampered artifact).  A missing
    checksum file only warns: some Google Maven artifacts publish
    none, and refusing those would break the build for no gain."""
    checksum = dest.with_suffix(dest.suffix + ".sha1")
    if not checksum.exists():
        rel = artifact_path(group, artifact, version, filename)
        for repo in REPOS:
            if curl(f"{repo}/{rel}.sha1", checksum):
                break
    if not checksum.exists():
        log(f"WARN no published sha1 for {filename}; skipping check")
        return
    expected = checksum.read_text().split()[0].strip().lower()
    actual = _sha1_of(dest)
    if actual != expected:
        raise SystemExit(
            f"sha1 mismatch for {group}:{artifact}:{version} "
            f"{filename}: expected {expected}, got {actual}. "
            "Delete .manual-cache and rebuild; do not use this "
            "artifact.")


# Fixed zip timestamp for entries this script adds to the APK, so
# rebuilding the same inputs yields the same entry bytes/metadata
# instead of embedding the wall clock. (The debug signature still
# differs unless XSX_DEBUG_KEYSTORE points at a reused keystore.)
FIXED_ZIP_DATE = (2024, 1, 1, 0, 0, 0)


def deterministic_zip_info(arcname):
    info = zipfile.ZipInfo(arcname, date_time=FIXED_ZIP_DATE)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3
    info.external_attr = 0o644 << 16
    return info


_SECRET_ENTRY_SUFFIXES = (".keystore", ".jks", ".pem", ".key",
                          ".p12", ".pfx")


def acquire_build_lock():
    """Exclusive lock for the shared .manual-cache work directory.

    Two concurrent manual builds corrupt each other's work/ tree
    (observed: FileExistsError on work/dex, and worse, silently
    mixed classes).  Fail fast with the holder's pid instead; a
    lock left by a dead process is reclaimed."""
    CACHE.mkdir(parents=True, exist_ok=True)
    lock = CACHE / ".build-lock"
    for _attempt in range(2):
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                holder = int(lock.read_text().strip())
                os.kill(holder, 0)
            except (ValueError, OSError):
                lock.unlink(missing_ok=True)  # stale lock
                continue
            raise SystemExit(
                f"another manual APK build is already running "
                f"(pid {holder}, lock {lock}); wait for it or "
                "remove the lock if that process is gone")
        with os.fdopen(fd, "w") as handle:
            handle.write(str(os.getpid()))
        return lock
    raise SystemExit(f"could not acquire build lock {lock}")


def release_build_lock(lock):
    try:
        if lock and lock.read_text().strip() == str(os.getpid()):
            lock.unlink(missing_ok=True)
    except OSError:
        pass


def secret_entries(names):
    """APK entries that look like credential material."""
    out = []
    for name in names:
        base = Path(name).name.lower()
        if base.startswith(".env") or base == "local.properties" \
                or base.startswith("credentials") \
                or base.endswith(_SECRET_ENTRY_SUFFIXES):
            out.append(name)
    return out


def artifact_path(group, artifact, version, filename):
    return f"{group.replace('.', '/')}/{artifact}/{version}/{filename}"


def fetch_artifact_file(group, artifact, version, filename, dest):
    if dest.exists() and dest.stat().st_size > 0:
        # A truncated/corrupt cached jar/aar must be re-fetched, not
        # trusted forever and then fail obscurely at dex time.
        if dest.suffix in (".jar", ".aar") and \
                not zipfile.is_zipfile(dest):
            log(f"WARN cached {dest.name} is not a valid zip; "
                "re-downloading")
            dest.unlink()
        else:
            return True
    rel = artifact_path(group, artifact, version, filename)
    for repo in REPOS:
        if curl(f"{repo}/{rel}", dest):
            if dest.suffix in (".jar", ".aar", ".pom", ".module"):
                verify_artifact_sha1(group, artifact, version,
                                     filename, dest)
            return True
    return False


# ---------------------------------------------------------------- POM graph

def local(tag):
    return tag.rsplit("}", 1)[-1]


def child_text(elem, name):
    for c in elem:
        if local(c.tag) == name and c.text:
            return c.text.strip()
    return None


def children(elem, name):
    return [c for c in elem if local(c.tag) == name]


class Pom:
    def __init__(self, group, artifact, version):
        self.group, self.artifact, self.version = group, artifact, version
        self.packaging = "jar"
        self.properties = {}
        self.managed = {}          # (group, artifact) -> version
        self.dependencies = []     # dicts
        self.parent = None

    @property
    def coord(self):
        return f"{self.group}:{self.artifact}:{self.version}"


_pom_cache = {}


def load_pom(group, artifact, version):
    key = (group, artifact, version)
    if key in _pom_cache:
        return _pom_cache[key]
    dest = CACHE / "poms" / f"{group}__{artifact}__{version}.pom"
    if not fetch_artifact_file(group, artifact, version,
                               f"{artifact}-{version}.pom", dest):
        raise SystemExit(f"cannot fetch POM for {group}:{artifact}:{version}")
    root = ET.parse(dest).getroot()
    pom = Pom(group, artifact, version)
    pom.packaging = child_text(root, "packaging") or "jar"
    pom.properties = {
        "project.groupId": group, "pom.groupId": group,
        "project.artifactId": artifact, "pom.artifactId": artifact,
        "project.version": version, "pom.version": version,
    }
    for props in children(root, "properties"):
        for p in props:
            if p.text:
                pom.properties[local(p.tag)] = p.text.strip()
    for parent in children(root, "parent"):
        pg = child_text(parent, "groupId")
        pa = child_text(parent, "artifactId")
        pv = child_text(parent, "version")
        if pg and pa and pv:
            pom.parent = load_pom(pg, pa, pv)
            merged = dict(pom.parent.properties)
            merged.update(pom.properties)
            pom.properties = merged
            pom.managed.update(pom.parent.managed)
    for dm in children(root, "dependencyManagement"):
        for deps in children(dm, "dependencies"):
            for dep in children(deps, "dependency"):
                g = subst(child_text(dep, "groupId"), pom)
                a = subst(child_text(dep, "artifactId"), pom)
                v = subst(child_text(dep, "version"), pom)
                scope = child_text(dep, "scope")
                dtype = child_text(dep, "type") or "jar"
                if scope == "import" and dtype == "pom" and g and a and v:
                    bom = load_pom(g, a, v)
                    for k, mv in bom.managed.items():
                        pom.managed.setdefault(k, mv)
                elif g and a and v:
                    pom.managed[(g, a)] = v
    for deps in children(root, "dependencies"):
        for dep in children(deps, "dependency"):
            g = subst(child_text(dep, "groupId"), pom)
            a = subst(child_text(dep, "artifactId"), pom)
            v = subst(child_text(dep, "version"), pom)
            if not v and g and a:
                v = pom.managed.get((g, a))
            exclusions = set()
            for exs in children(dep, "exclusions"):
                for ex in children(exs, "exclusion"):
                    eg = subst(child_text(ex, "groupId"), pom)
                    ea = subst(child_text(ex, "artifactId"), pom)
                    if eg and ea:
                        exclusions.add((eg, ea))
            pom.dependencies.append({
                "group": g, "artifact": a, "version": clean_version(v),
                "scope": child_text(dep, "scope") or "compile",
                "type": child_text(dep, "type") or "jar",
                "optional": (child_text(dep, "optional") or "false") == "true",
                "exclusions": exclusions,
            })
    _pom_cache[key] = pom
    return pom


def subst(value, pom):
    if not value:
        return value
    for _ in range(5):
        m = re.search(r"\$\{([^}]+)\}", value)
        if not m:
            break
        value = value.replace(m.group(0), pom.properties.get(m.group(1), m.group(0)))
    return value.strip()


def clean_version(v):
    if not v:
        return v
    v = v.strip()
    if v.startswith("[") and v.endswith("]") and "," not in v:
        v = v[1:-1]
    return v


def version_key(v):
    parts = re.split(r"[.\-+_]", v)
    key = []
    for p in parts:
        key.append((0, int(p), "") if p.isdigit() else (1, 0, p))
    return key


def direct_dependencies():
    """Parse implementation("g:a:v") lines from app/build.gradle.kts."""
    text = (ANDROID_DIR / "app" / "build.gradle.kts").read_text()
    deps = []
    for m in re.finditer(r'implementation\("([^":]+):([^":]+):([^"]+)"\)', text):
        deps.append((m.group(1), m.group(2), m.group(3)))
    if not deps:
        raise SystemExit("no implementation(...) dependencies found")
    return deps


_module_cache = {}


def load_module(group, artifact, version):
    """Gradle module metadata (.module), or None if the repo has none.

    Needed for KMP artifacts such as androidx.annotation:annotation
    1.6.0, whose POM jar is an empty stub and whose real classes live
    in the annotation-jvm redirect target, and for dependency
    constraints (atomic-group version alignment) that POMs omit.
    """
    key = (group, artifact, version)
    if key in _module_cache:
        return _module_cache[key]
    dest = CACHE / "modules" / f"{group}__{artifact}__{version}.module"
    data = None
    if fetch_artifact_file(group, artifact, version,
                           f"{artifact}-{version}.module", dest):
        try:
            data = json.loads(dest.read_text())
        except (ValueError, OSError):
            data = None
    _module_cache[key] = data
    return data


def module_variants(data):
    """(redirect, dependencies, constraints) from api/runtime variants."""
    redirect, deps, constraints, platforms = None, [], [], []
    for variant in data.get("variants", []):
        attrs = variant.get("attributes", {})
        if attrs.get("org.gradle.usage") not in ("java-api", "java-runtime"):
            continue
        if attrs.get("org.gradle.category") not in (None, "library"):
            continue
        if "available-at" in variant:
            at = variant["available-at"]
            redirect = (at["group"], at["module"], at["version"])
            continue
        for dep in variant.get("dependencies", []):
            version = dep.get("version", {}).get("requires") or \
                dep.get("version", {}).get("prefers")
            entry = {
                "group": dep["group"], "artifact": dep["module"],
                "version": clean_version(version),
                "exclusions": {(e["group"], e["module"])
                               for e in dep.get("excludes", [])},
            }
            # Platform (BOM) dependencies only contribute version
            # constraints; they are not artifacts on the classpath.
            if dep.get("attributes", {}).get("org.gradle.category") \
                    == "platform":
                platforms.append(entry)
            else:
                deps.append(entry)
        for dep in variant.get("dependencyConstraints", []):
            version = dep.get("version", {}).get("requires") or \
                dep.get("version", {}).get("prefers")
            if version:
                constraints.append((dep["group"], dep["module"],
                                    clean_version(version)))
    return redirect, deps, constraints, platforms


def resolve_graph():
    """Highest-version mediation over compile/runtime dependencies.

    Uses Gradle module metadata when present (variant dependencies,
    available-at redirects, dependency constraints), else POM
    dependencies. The Kotlin Gradle plugin would also add
    kotlin-stdlib matching the compiler, so it is seeded directly.
    """
    selected = {}       # (group, artifact) -> version
    edges = {}          # (group, artifact) -> set of dependency modules
    redirects = {}      # source module -> redirect target module
    seen = {}           # highest version requested per module, incl.
                        # modules that redirect to a -jvm variant
    constraints = {}    # (group, artifact) -> minimum version
    queue = [(g, a, v, frozenset()) for g, a, v in direct_dependencies()]
    queue.append(("org.jetbrains.kotlin", "kotlin-stdlib",
                  KOTLIN_VERSION, frozenset()))
    while queue:
        group, artifact, version, excluded = queue.pop(0)
        if (group, artifact) in excluded:
            continue
        highest = seen.get((group, artifact))
        if highest and version_key(version) < version_key(highest):
            continue
        seen[(group, artifact)] = version
        module = load_module(group, artifact, version)
        deps = None
        if module is not None:
            redirect, deps, found, platforms = module_variants(module)
            for plat in platforms:
                bom = load_pom(plat["group"], plat["artifact"],
                               plat["version"])
                for (cg, ca), cv in bom.managed.items():
                    cur = constraints.get((cg, ca))
                    if not cur or version_key(cv) > version_key(cur):
                        constraints[(cg, ca)] = cv
            for cg, ca, cv in found:
                cur = constraints.get((cg, ca))
                if not cur or version_key(cv) > version_key(cur):
                    constraints[(cg, ca)] = cv
            if redirect:
                # A higher redirecting version supersedes an older
                # non-redirecting selection of the same module
                # (e.g. annotation 1.3.0 jar vs 1.6.0 -> annotation-jvm).
                old = selected.get((group, artifact))
                if old and version_key(old) < version_key(version):
                    del selected[(group, artifact)]
                redirects[(group, artifact)] = (redirect[0], redirect[1])
                queue.append((redirect[0], redirect[1], redirect[2],
                              excluded))
                continue
        current = selected.get((group, artifact))
        if current and version_key(current) >= version_key(version):
            continue
        selected[(group, artifact)] = version
        if deps is None:
            pom = load_pom(group, artifact, version)
            deps = [{
                "group": d["group"], "artifact": d["artifact"],
                "version": d["version"], "exclusions": d["exclusions"],
            } for d in pom.dependencies
                if d["scope"] in ("compile", "runtime")
                and not d["optional"] and d["type"] != "pom"]
        edges.setdefault((group, artifact), set()).update(
            (d["group"], d["artifact"]) for d in deps
            if d["group"] and d["artifact"])
        for dep in deps:
            if not dep["group"] or not dep["artifact"] or not dep["version"]:
                log(f"WARN unresolved dep of {group}:{artifact}: {dep}")
                continue
            if (dep["group"], dep["artifact"]) in excluded:
                continue
            queue.append((dep["group"], dep["artifact"], dep["version"],
                          excluded | dep["exclusions"]))
        # Apply constraints to already-selected modules (Gradle
        # constraints align versions; they do not add new modules).
        for (cg, ca), cv in list(constraints.items()):
            cur = selected.get((cg, ca))
            if cur and version_key(cv) > version_key(cur):
                queue.append((cg, ca, cv, frozenset()))
    result = []
    for (group, artifact), version in sorted(selected.items()):
        pom = load_pom(group, artifact, version)
        result.append((group, artifact, version, pom.packaging))
    # Resource overlay order: a library's resources override those of
    # libraries it depends on (e.g. material's SearchView styleable
    # over appcompat's), matching AGP. Topologically sort so every
    # module precedes its dependencies; break cycles alphabetically.
    def resolve_node(node):
        while node in redirects:
            node = redirects[node]
        return node
    remaining = set(selected)
    order = []
    while remaining:
        depended_on = set()
        for node in remaining:
            for dep in edges.get(node, ()):
                target = resolve_node(dep)
                if target in remaining and target != node:
                    depended_on.add(target)
        ready = sorted(remaining - depended_on) or sorted(remaining)
        pick = ready[0]
        order.append(pick)
        remaining.remove(pick)
    return result, order


def download_artifacts(graph):
    files = {}
    for group, artifact, version, packaging in graph:
        ext = "aar" if packaging == "aar" else "jar"
        dest = CACHE / "artifacts" / f"{artifact}-{version}.{ext}"
        if not fetch_artifact_file(group, artifact, version,
                                   f"{artifact}-{version}.{ext}", dest):
            # Some POMs declare jar but ship aar (or vice versa); try other.
            alt = "jar" if ext == "aar" else "aar"
            dest = CACHE / "artifacts" / f"{artifact}-{version}.{alt}"
            if not fetch_artifact_file(group, artifact, version,
                                       f"{artifact}-{version}.{alt}", dest):
                raise SystemExit(
                    f"cannot fetch artifact {group}:{artifact}:{version}")
            ext = alt
        files[(group, artifact)] = (version, ext, dest)
        log(f"  {group}:{artifact}:{version} ({ext}, "
            f"{dest.stat().st_size // 1024} KiB)")
    return files


# ---------------------------------------------------------------- toolchain

def find_sdk():
    for env in ("ANDROID_SDK_ROOT", "ANDROID_HOME"):
        if os.environ.get(env):
            return Path(os.environ[env])
    props = ANDROID_DIR / "local.properties"
    if props.exists():
        for line in props.read_text().splitlines():
            if line.startswith("sdk.dir="):
                # Java properties escaping: C\:\\Users\\... on Windows.
                value = line.split("=", 1)[1].strip()
                return Path(value.replace("\\:", ":")
                            .replace("\\\\", "\\"))
    for cand in (Path.home() / "Android" / "Sdk",
                 Path.home() / "workspace/.tools/android-toolchain/sdk"):
        if cand.exists():
            return cand
    raise SystemExit("Android SDK not found; set ANDROID_SDK_ROOT")


def find_java_home():
    if os.environ.get("JAVA_HOME"):
        return Path(os.environ["JAVA_HOME"])
    java = shutil.which("java")
    if java:
        return Path(java).resolve().parent.parent
    toolchain = Path.home() / "workspace/.tools/android-toolchain"
    for cand in sorted(toolchain.glob("jdk-*")):
        if (cand / "bin/java").exists():
            return cand
    raise SystemExit("JDK not found; set JAVA_HOME")


def kotlin_compiler_jar():
    env = os.environ.get("KOTLIN_COMPILER_JAR")
    if env:
        return Path(env)
    dest = (CACHE / "tools" /
            f"kotlin-compiler-embeddable-{KOTLIN_VERSION}.jar")
    if not fetch_artifact_file(
            "org.jetbrains.kotlin", "kotlin-compiler-embeddable",
            KOTLIN_VERSION,
            f"kotlin-compiler-embeddable-{KOTLIN_VERSION}.jar", dest):
        raise SystemExit("cannot fetch kotlin-compiler-embeddable")
    return dest


# ---------------------------------------------------------------- build steps

def extract_aars(files, order):
    """Return (library_jars, res_dirs, manifests, extra_apk_entries)."""
    jars, res_dirs, manifests, extras = [], [], [], {}
    ordered = [(node, files[node]) for node in order if node in files]
    ordered += [(node, files[node]) for node in sorted(files)
                if node not in order]
    for (group, artifact), (version, ext, path) in ordered:
        if ext == "jar":
            jars.append(path)
            continue
        out = CACHE / "aar" / f"{artifact}-{version}"
        if not (out / "classes.jar").exists():
            out.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(path) as zf:
                zf.extractall(out)
        if (out / "classes.jar").exists():
            jars.append(out / "classes.jar")
        for lib_jar in sorted((out / "libs").glob("*.jar")) \
                if (out / "libs").exists() else []:
            jars.append(lib_jar)
        if (out / "res").exists() and any((out / "res").iterdir()):
            res_dirs.append(out / "res")
        if (out / "AndroidManifest.xml").exists():
            manifests.append(out / "AndroidManifest.xml")
        assets = out / "assets"
        if assets.exists():
            for f in assets.rglob("*"):
                if f.is_file():
                    extras[f"assets/{f.relative_to(assets)}"] = f
        jni = out / "jni"
        if jni.exists():
            for f in jni.rglob("*.so"):
                extras[f"lib/{f.relative_to(jni)}"] = f
    return jars, res_dirs, manifests, extras


def merge_manifests(lib_manifests, dest):
    app_manifest = ANDROID_DIR / "app/src/main/AndroidManifest.xml"
    tree = ET.parse(app_manifest)
    root = tree.getroot()
    root.set("package", APP_ID)
    root.set(f"{{{ANDROID_NS}}}versionCode", VERSION_CODE)
    root.set(f"{{{ANDROID_NS}}}versionName", VERSION_NAME)
    app_elem = next(c for c in root if local(c.tag) == "application")
    existing_names = {
        c.get(f"{{{ANDROID_NS}}}name")
        for c in app_elem if c.get(f"{{{ANDROID_NS}}}name")
    }
    existing_perms = {
        c.get(f"{{{ANDROID_NS}}}name")
        for c in root if local(c.tag) == "uses-permission"
    }
    merged = 0
    for lib_path in lib_manifests:
        lib_root = ET.parse(lib_path).getroot()
        for child in lib_root:
            tag = local(child.tag)
            if tag == "uses-permission":
                name = child.get(f"{{{ANDROID_NS}}}name")
                if name and name not in existing_perms:
                    root.insert(0, clean_element(child))
                    existing_perms.add(name)
                    merged += 1
            elif tag in ("queries", "uses-feature", "permission"):
                root.append(clean_element(child))
                merged += 1
            elif tag == "application":
                for entry in child:
                    if local(entry.tag) in ("activity", "activity-alias",
                                            "provider", "receiver",
                                            "service", "meta-data",
                                            "uses-library"):
                        name = entry.get(f"{{{ANDROID_NS}}}name")
                        if name and name in existing_names:
                            # e.g. several libraries declare the same
                            # androidx.startup InitializationProvider,
                            # each with its own initializer meta-data;
                            # merge those children into the first copy.
                            existing = next(
                                c for c in app_elem
                                if c.get(f"{{{ANDROID_NS}}}name") == name)
                            have = {c.get(f"{{{ANDROID_NS}}}name")
                                    for c in existing}
                            for sub in entry:
                                sub_name = sub.get(
                                    f"{{{ANDROID_NS}}}name")
                                if sub_name not in have:
                                    existing.append(clean_element(sub))
                                    merged += 1
                            continue
                        app_elem.append(clean_element(entry))
                        if name:
                            existing_names.add(name)
                        merged += 1
    dest.parent.mkdir(parents=True, exist_ok=True)
    tree.write(dest, encoding="utf-8", xml_declaration=True)
    log(f"manifest merge: {merged} library entries merged")
    return dest


def clean_element(elem):
    """Deep-copy an element, dropping tools:* attrs, expanding placeholders."""
    new = ET.Element(elem.tag)
    for k, v in elem.attrib.items():
        if k.startswith(f"{{{TOOLS_NS}}}"):
            continue
        new.set(k, v.replace("${applicationId}", APP_ID)
                   .replace("${minSdkVersion}", MIN_SDK)
                   .replace("${targetSdkVersion}", TARGET_SDK))
    new.text = elem.text
    for child in elem:
        new.append(clean_element(child))
    return new


def library_packages(lib_manifests):
    packages = []
    for path in lib_manifests:
        pkg = ET.parse(path).getroot().get("package")
        if pkg and pkg != APP_ID and pkg not in packages:
            packages.append(pkg)
    return packages


def prepare_res_dirs(res_sources, work):
    """Copy res dirs, unioning duplicate <declare-styleable> definitions.

    AGP's resource merger unions styleables defined by several
    libraries (e.g. SearchView in both appcompat and material);
    aapt2 link alone rejects them as conflicting. Strip duplicates
    from the copies and inject one union definition into the app
    resources. Sources are in overlay-priority order (app first).
    """
    copied = []
    for name, res_dir in res_sources:
        dest = work / "res-src" / name
        shutil.copytree(res_dir, dest)
        copied.append((name, dest))
    definitions = {}   # styleable name -> list of (source, file, element)
    for name, res_dir in copied:
        for values in sorted(res_dir.glob("values*/*.xml")):
            root = ET.parse(values).getroot()
            for elem in root:
                if elem.tag == "declare-styleable" and elem.get("name"):
                    definitions.setdefault(elem.get("name"), []).append(
                        (name, values, elem))
    duplicates = {k: v for k, v in definitions.items() if len(v) > 1}
    if not duplicates:
        return copied
    union_root = ET.Element("resources")
    touched = set()
    for styleable, defs in sorted(duplicates.items()):
        merged = ET.SubElement(union_root, "declare-styleable",
                               {"name": styleable})
        seen_attrs = set()
        for _source, _file, elem in defs:   # priority order
            for attr in elem:
                if attr.get("name") not in seen_attrs:
                    seen_attrs.add(attr.get("name"))
                    merged.append(clean_element(attr))
        for _source, values, elem in defs:
            root = ET.parse(values).getroot()
            for child in list(root):
                if child.tag == "declare-styleable" and \
                        child.get("name") == styleable:
                    root.remove(child)
            ET.ElementTree(root).write(values, encoding="utf-8",
                                       xml_declaration=True)
            touched.add(values)
        log(f"styleable union: {styleable} from "
            f"{[d[0] for d in defs]} ({len(seen_attrs)} attrs)")
    app_values = copied[0][1] / "values"
    app_values.mkdir(exist_ok=True)
    ET.ElementTree(union_root).write(
        app_values / "xsx-merged-styleables.xml",
        encoding="utf-8", xml_declaration=True)
    return copied


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resolve-only", action="store_true",
                        help="resolve + download dependencies, then stop")
    parser.add_argument("--dry-run", action="store_true",
                        help="print the plan and direct dependencies only")
    parser.add_argument("--output", type=Path,
                        default=REPO_DIR / "dist" /
                        f"XSX-Studio-{VERSION_NAME}-android-debug.apk")
    parser.add_argument("--clean", action="store_true",
                        help="delete .manual-cache before building")
    args = parser.parse_args()

    if args.dry_run:
        log("dry run: direct dependencies from app/build.gradle.kts:")
        for g, a, v in direct_dependencies():
            log(f"  {g}:{a}:{v}")
        log("plan: curl POM graph -> AAR/JAR download -> manifest merge "
            "-> aapt2 compile/link -> javac R.java -> kotlinc -> d8 "
            "-> zipalign -> apksigner (debug) -> verify")
        return

    if args.clean and CACHE.exists():
        shutil.rmtree(CACHE)
    CACHE.mkdir(parents=True, exist_ok=True)
    atexit.register(release_build_lock, acquire_build_lock())

    log("resolving dependency graph via curl (Google Maven + Central)...")
    graph, order = resolve_graph()
    log(f"resolved {len(graph)} artifacts:")
    files = download_artifacts(graph)
    if args.resolve_only:
        log("resolve-only: stopping after download")
        return

    sdk = find_sdk()
    java_home = find_java_home()
    if not (sdk / "build-tools").is_dir():
        raise SystemExit(
            f"no build-tools under {sdk}; install Android SDK "
            "build-tools 34 via SDK Manager or set ANDROID_SDK_ROOT")
    build_tools = sorted((sdk / "build-tools").glob("*"))[-1]
    android_jar = sdk / f"platforms/android-{TARGET_SDK}/android.jar"
    exe = ".exe" if os.name == "nt" else ""
    aapt2 = build_tools / f"aapt2{exe}"
    aapt = build_tools / f"aapt{exe}"
    zipalign = build_tools / f"zipalign{exe}"
    for tool in (aapt2, android_jar):
        if not tool.exists():
            raise SystemExit(f"missing {tool}")
    xmx = os.environ.get("XSX_MANUAL_JVM_XMX", "384m")
    java = java_home / f"bin/java{exe}"
    javac = java_home / f"bin/javac{exe}"
    keytool = java_home / f"bin/keytool{exe}"
    log(f"SDK={sdk} build-tools={build_tools.name} JAVA_HOME={java_home} "
        f"jvm heap cap={xmx}")

    jars, lib_res, lib_manifests, extras = extract_aars(files, order)
    work = CACHE / "work"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)

    merged_manifest = merge_manifests(lib_manifests, work / "AndroidManifest.xml")
    packages = library_packages(lib_manifests)
    log(f"library packages for R generation: {len(packages)}")

    # aapt2 compile: app resources first (overlay priority), then libraries.
    flats = []
    res_sources = [("app", ANDROID_DIR / "app/src/main/res")]
    res_sources += [(p.parent.name, p) for p in lib_res]
    res_sources = prepare_res_dirs(res_sources, work)
    for name, res_dir in res_sources:
        flat = work / f"res-{name}.zip"
        run([aapt2, "compile", "--dir", res_dir, "-o", flat])
        flats.append(flat)

    gen_dir = work / "gen"
    unsigned = work / "unsigned.apk"
    run([aapt2, "link", "-o", unsigned,
         "-I", android_jar,
         "--manifest", merged_manifest,
         "--java", gen_dir,
         "--custom-package", APP_ID,
         "--extra-packages", ":".join(packages),
         "--auto-add-overlay",
         "--min-sdk-version", MIN_SDK,
         "--target-sdk-version", TARGET_SDK,
         "--version-code", VERSION_CODE,
         "--version-name", VERSION_NAME] + flats)

    classes = work / "classes"
    classes.mkdir()
    r_sources = sorted(str(p) for p in gen_dir.rglob("*.java"))
    log(f"compiling {len(r_sources)} generated R.java files")
    run([javac, f"-J-Xmx{xmx}", "-source", "17", "-target", "17",
         "-cp", android_jar, "-d", classes] + r_sources)

    kotlin_sources = sorted(
        str(p) for p in (ANDROID_DIR / "app/src/main/java").rglob("*.kt"))
    classpath = os.pathsep.join([str(android_jar), str(classes)] +
                         [str(j) for j in jars])
    log(f"compiling {len(kotlin_sources)} Kotlin sources")
    # The embeddable compiler also needs its own runtime deps
    # (stdlib, coroutines, annotations) on the launcher classpath.
    compiler_cp = [str(kotlin_compiler_jar())]
    for group, artifact, version in (
            ("org.jetbrains.intellij.deps", "trove4j", "1.0.20200330"),
            ("org.jetbrains.kotlin", "kotlin-daemon-embeddable",
             KOTLIN_VERSION),
            ("org.jetbrains.kotlin", "kotlin-script-runtime",
             KOTLIN_VERSION),
            ("org.jetbrains.kotlin", "kotlin-reflect", "1.6.10")):
        dest = CACHE / "tools" / f"{artifact}-{version}.jar"
        if not fetch_artifact_file(group, artifact, version,
                                   f"{artifact}-{version}.jar", dest):
            raise SystemExit(f"cannot fetch compiler dep {artifact}")
        compiler_cp.append(str(dest))
    compiler_cp += [
        str(j) for j in jars
        if j.name.startswith(("kotlin-stdlib-" + KOTLIN_VERSION,
                              "kotlinx-coroutines-core-jvm-",
                              "annotations-"))]
    run([java, f"-Xmx{xmx}", "-XX:+UseSerialGC",
         "-cp", os.pathsep.join(compiler_cp),
         "org.jetbrains.kotlin.cli.jvm.K2JVMCompiler",
         "-no-stdlib", "-no-reflect",
         "-jvm-target", "17",
         "-classpath", classpath,
         "-d", classes] + kotlin_sources)

    app_jar = work / "app-classes.jar"
    run([java_home / f"bin/jar{exe}", "cf", app_jar, "-C", classes, "."])

    dex_dir = work / "dex"
    dex_dir.mkdir()
    # build-tools 34.0.0 d8 (R8 8.2.2) crashes with an internal NPE
    # on appcompat 1.7.0 classes; AGP 8.5.2 dexes with R8 8.5, so
    # fetch that exact dexer via curl and fall back to build-tools.
    r8_jar = CACHE / "tools" / "r8-8.5.35.jar"
    if not fetch_artifact_file("com.android.tools", "r8", "8.5.35",
                               "r8-8.5.35.jar", r8_jar):
        r8_jar = build_tools / "lib/d8.jar"
    log(f"dexing app + {len(jars)} library jars with d8 ({r8_jar.name})")
    run([java, f"-Xmx{xmx}", "-XX:+UseSerialGC",
         "-cp", r8_jar,
         "com.android.tools.r8.D8",
         "--release", "--min-api", MIN_SDK,
         "--lib", android_jar,
         "--output", dex_dir, app_jar] + jars)

    # Assemble final APK zip: resources from aapt2 link + dex + extras.
    assembled = work / "assembled.apk"
    shutil.copy(unsigned, assembled)
    services = {}
    for jar in jars:
        with zipfile.ZipFile(jar) as zf:
            for name in zf.namelist():
                if name.startswith("META-INF/services/") and \
                        not name.endswith("/"):
                    services.setdefault(name, set()).update(
                        zf.read(name).decode("utf-8", "ignore").split())
    with zipfile.ZipFile(assembled, "a", zipfile.ZIP_DEFLATED,
                         compresslevel=9) as zf:
        # Deterministic entry metadata (fixed date/permissions):
        # ZipFile.write would embed each file's mtime.
        for dex in sorted(dex_dir.glob("*.dex")):
            zf.writestr(deterministic_zip_info(dex.name),
                        dex.read_bytes())
        for arcname, src in sorted(extras.items()):
            zf.writestr(deterministic_zip_info(arcname),
                        src.read_bytes())
        for arcname, providers in sorted(services.items()):
            zf.writestr(deterministic_zip_info(arcname),
                        "\n".join(sorted(providers)) + "\n")
    with zipfile.ZipFile(assembled) as zf:
        leaked = secret_entries(zf.namelist())
    if leaked:
        raise SystemExit(
            f"refusing to sign APK containing credential-looking "
            f"entries: {leaked}")

    aligned = work / "aligned.apk"
    run([zipalign, "-f", "-p", "4", assembled, aligned])

    # Reusing one debug keystore (XSX_DEBUG_KEYSTORE) makes rebuilds
    # byte-comparable; a fresh keystore changes the signature every
    # clean build. This is the standard Android *debug* key
    # (password "android"), never a release credential.
    keystore = Path(os.environ.get("XSX_DEBUG_KEYSTORE")
                    or CACHE / "debug.keystore")
    if not keystore.exists():
        run([keytool, "-genkeypair", "-keystore", keystore,
             "-storepass", "android", "-keypass", "android",
             "-alias", "androiddebugkey", "-keyalg", "RSA",
             "-keysize", "2048", "-validity", "10950",
             "-dname", "CN=Android Debug,O=Android,C=US"])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    run([java, f"-Xmx{xmx}", "-jar", build_tools / "lib/apksigner.jar",
         "sign", "--ks", keystore, "--ks-pass", "pass:android",
         "--key-pass", "pass:android",
         "--out", args.output, aligned])

    log("verifying APK...")
    run([java, f"-Xmx{xmx}", "-jar", build_tools / "lib/apksigner.jar",
         "verify", "--verbose", "--print-certs", args.output])
    run([zipalign, "-c", "-v", "4", args.output])
    badging = subprocess.run([str(aapt), "dump", "badging",
                              str(args.output)],
                             capture_output=True, text=True)
    print("\n".join(badging.stdout.splitlines()[:6]))
    if badging.returncode != 0 or APP_ID not in badging.stdout:
        raise SystemExit("aapt dump badging verification failed")
    size = args.output.stat().st_size
    digest = hashlib.sha256(args.output.read_bytes()).hexdigest()
    sidecar = args.output.with_name(args.output.name + ".sha256")
    sidecar.write_text(f"{digest}  {args.output.name}\n",
                       encoding="utf-8")
    log(f"APK built: {args.output} ({size} bytes)")
    log(f"sha256: {digest} (sidecar {sidecar})")


if __name__ == "__main__":
    main()
