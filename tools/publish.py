#!/usr/bin/env python3
"""Writes Open Bay's lists from apps/*.ini and each app's latest release: python tools/publish.py

For each app: takes the latest release of its releases repo, packs the zip's files into a .7z Aurora can install (it
does not unpack .zip; the Dashboard's updater only takes .zip), and writes openbay.ini and a list for each category.
Run it after releasing an app, then commit and push.

Two things about that .7z, both learned the hard way when Aurora crashed on install:

- Format: plain LZMA1 with an 8 MB dictionary, files at the root. Aurora's extractor is an old 7z SDK; the LZMA2
  archives made here before (16 MB dictionary, solid) did not survive it.
- Address: a GitHub release link answers with a redirect to a signed CDN address, which Aurora's HTTP does not
  follow, so the "download" came back empty and extraction took Aurora down. Packages under GitHub's 100 MB push
  limit are committed in packages/ and served straight from raw.githubusercontent.com (Aurora already fetches the
  lists from there); only a larger one (PowerFox) stays on its release, rebuilt in the same format.
"""
import base64, hashlib, json, pathlib, subprocess, sys, tempfile, zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = "https://raw.githubusercontent.com/chrisdlb1/Open-Bay-Xbox/main/"
# a copy of openbay.ini at an address short enough to type into Aurora: https://chrisdlb1.github.io/ob360.ini
SHORT = "repos/chrisdlb1/chrisdlb1.github.io/contents/ob360.ini"
SEVEN = r"C:\Program Files\7-Zip\7z.exe"
# section, file, name, the Aurora script's kind of install
LISTS = [("apps", "apps.ini", "Apps", "App"), ("games", "games.ini", "Games", "Homebrew"),
         ("dashboards", "dashboards.ini", "Dashboards", "App")]
KEEP = {"title", "author", "description", "category", "repo", "titleid", "xex", "order", "path", "release",
        "shortdescription", "fonts", "buttons"}


def run(*args, **kw):
    return subprocess.run(args, check=True, capture_output=True, text=True, encoding="utf-8", **kw).stdout


def listing(path):
    out = dict(line.split("=", 1) for line in path.read_text(encoding="utf-8").splitlines() if "=" in line)
    missing = {"title", "author", "description", "category", "repo"} - set(out)
    if missing or set(out) - KEEP:
        sys.exit(f"{path.name}: missing {sorted(missing)}, unknown {sorted(set(out) - KEEP)}")
    return out


def release(app, key):
    """(version, the .7z's download address, its size, its tag), packing the release's zip into an Aurora-ready .7z:
    committed in packages/ under the push limit, else uploaded to the release to replace the old .7z"""
    wanted = []
    if "release" in app:  # the newest release tagged "<release>-<version>", which is never the repo's latest
        tags = json.loads(run("gh", "release", "list", "-R", app["repo"], "--limit", "100", "--json", "tagName"))
        wanted = [t["tagName"] for t in tags if t["tagName"].startswith(app["release"] + "-")][:1]
        if not wanted:
            sys.exit(f"{app['repo']}: no release tagged {app['release']}-")
    info = json.loads(run("gh", "release", "view", *wanted, "-R", app["repo"], "--json", "tagName,assets"))
    tag = info["tagName"]
    assets = {a["name"]: a["size"] for a in info["assets"]}
    zips = [n for n in assets if n.lower().endswith(".zip")]
    if len(zips) != 1:
        sys.exit(f"{app['repo']} {tag}: expected one zip, found {zips}")
    name = zips[0][:-4] + ".7z"
    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        run("gh", "release", "download", tag, "-R", app["repo"], "-p", zips[0], "-D", str(tmp))
        with zipfile.ZipFile(tmp / zips[0]) as z:
            for member in z.namelist():
                parts = member.rstrip("/").split("/")
                if ".." in parts or ":" in member or member.startswith(("/", "\\")):
                    sys.exit(f"{zips[0]}: unsafe path {member}")
                if any(len(p) > 42 for p in parts):  # the console drive's limit
                    sys.exit(f"{zips[0]}: name over 42 characters: {member}")
            z.extractall(tmp / "files")
        # the files at the root, as Aurora needs them; plain LZMA1, 8 MB dictionary: Aurora's extractor is old
        run(SEVEN, "a", "-t7z", "-m0=lzma", "-mx=7", "-md=8m", "-mf=off", str(tmp / name), ".", cwd=tmp / "files")
        size = (tmp / name).stat().st_size
        if size <= 95_000_000:  # fits a push; served straight, no release redirect for Aurora to trip on
            packages = ROOT / "packages"
            packages.mkdir(exist_ok=True)
            for old in packages.glob(name.rsplit("-", 1)[0] + "-*.7z"):  # last version's package
                if old.name != name:
                    old.unlink()
            (packages / name).write_bytes((tmp / name).read_bytes())
            address = RAW + "packages/" + name
        else:  # too big to commit (PowerFox): replace the release's .7z with the LZMA1 one
            run("gh", "release", "upload", tag, str(tmp / name), "-R", app["repo"], "--clobber")
            address = f"https://github.com/{app['repo']}/releases/download/{tag}/{name}"
    return tag.split("-")[-1].lstrip("v"), address, size, tag, assets[zips[0]]


def art(key):
    """the art keys for one app; the address changes with the picture, so that nobody keeps an old one"""
    folder, lines = ROOT / "art" / key, []

    def address(file):
        return f"{RAW}art/{key}/{file.name}?v={hashlib.sha1(file.read_bytes()).hexdigest()[:8]}"

    for key_name, file in (("artCover", "cover.png"), ("artTileSmall", "square.png"), ("artTileMedium", "wide.png"),
                           ("artTileLarge", "square.png")):
        if (folder / file).exists():
            lines.append(f"{key_name}={address(folder / file)}")
    for n, file in enumerate(sorted(folder.glob("shot*.jpg")), 1):
        lines.append(f"screenshot{n}={address(file)}")
    return lines


def short_copy(text):
    there = json.loads(run("gh", "api", SHORT))
    if base64.b64decode(there["content"]).replace(b"\r\n", b"\n") == text.encode():
        return
    who = {"name": "chrisdlb1", "email": "93797645+chrisdlb1@users.noreply.github.com"}
    body = {"message": "Open Bay's lists changed", "content": base64.b64encode(text.encode()).decode(),
            "sha": there["sha"], "author": who, "committer": who}
    run("gh", "api", "-X", "PUT", SHORT, "--input", "-", input=json.dumps(body))
    print("short address updated")


def main():
    apps = sorted(((p.stem, listing(p)) for p in (ROOT / "apps").glob("*.ini")), key=lambda a: int(a[1].get("order", 99)))
    repo_file = ["[update]", f"repourl={RAW}openbay.ini", ""]
    installer = []  # BB-Installer's list of the apps, written below in its own shape
    for section, file, name, kind in LISTS:
        out = []
        for key, app in apps:
            if app["category"] != section:
                continue
            version, package, size, tag, zip_size = release(app, key)
            path = app.get("path", app["title"]) + "\\"  # a renamed app keeps its folder
            out += [f"[{key}]", f"itemTitle={app['title']}", f"itemVersion={version}", f"itemAuthor={app['author']}",
                    f"itemSize={size / 1048576:.1f} MB", f"itemDescription={app['description']}",
                    f"dataurl={package}", f"path={path}",
                    f"releases=https://api.github.com/repos/{app['repo']}/releases/latest"]
            out += [f"titleId={app['titleid']}"] if "titleid" in app else []
            out += [f"xex={app['xex']}"] if "xex" in app else []
            out += art(key) + [""]
            if section == "apps" and "xex" in app:  # what BB-Installer offers its first run
                short = app.get("shortdescription", app["description"].split("\\n")[0])
                installer += [f"[{key}]", f"name={app['title']}", f"description={short}",
                              f"releases=https://api.github.com/repos/{app['repo']}/releases/latest",
                              f"folder={app.get('path', app['title'])}", f"xex={app['xex']}",
                              f"icon=art/apps/{key}.png", f"size={zip_size}"]
                if "fonts" in app:
                    installer.append(f"fonts={app['fonts']}")
                if "buttons" in app:
                    installer.append(f"buttons={app['buttons']}")
                installer.append("")
            print(f"{app['title']} {version}: {package} {size} bytes")
        target = ROOT / file
        if out:
            target.write_text("\n".join(out), encoding="utf-8", newline="\n")
            repo_file += [f"[{section}]", f"name=Open Bay - {name}", f"iniurl={RAW}{file}", f"type={kind}",
                          "reload=false", ""]
        elif target.exists():
            target.unlink()
    (ROOT / "openbay.ini").write_text("\n".join(repo_file), encoding="utf-8", newline="\n")
    if installer:
        (ROOT / "installer.ini").write_text("\n".join(installer), encoding="utf-8", newline="\n")
    short_copy("\n".join(repo_file))


main()
