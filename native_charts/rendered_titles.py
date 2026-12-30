"""Record titles actually rendered by native charts when they differ from interactive JSON."""
from __future__ import annotations

import atexit
import functools
import json
import os
import re
import sys

PENDING = {}
_INSTALLED = False
PATH = re.compile(r"^(.*)/static/sheets/full/(bot[0-9]+)/([0-9]+)(?:_([0-9]+))?\.png$")


def norm(s):
    return " ".join(str(s or "").split())


def candidates(fig):
    """Ordered title candidates, most likely overall chart title first."""
    out = []

    def add(text):
        text = norm(text)
        if text and text not in out:
            out.append(text)

    st = getattr(fig, "_suptitle", None)
    if st is not None:
        add(st.get_text())

    figtexts = []
    for t in fig.texts:
        try:
            if not t.get_visible() or not norm(t.get_text()):
                continue
            x, y = t.get_position()
            if t.get_transform() is fig.transFigure or t.get_transform() == fig.transFigure:
                top = y >= 0.78
            else:
                top = False
            weight = t.get_fontweight()
            bold = weight in ("bold", "heavy", "black", "semibold", "demibold") or (
                isinstance(weight, (int, float)) and weight >= 600
            )
            if top and t.get_fontsize() >= 18 and bold:
                figtexts.append((-t.get_fontsize(), -y, x, t.get_text()))
        except (AttributeError, TypeError, ValueError):
            continue

    axes = []
    for ax in fig.axes:
        for loc in ("left", "center", "right"):
            add_title = ax.get_title(loc=loc)
            if add_title:
                axes.append(add_title)

    # A figure-level heading is the overall title when it sits above panel titles.
    if figtexts and not axes:
        figtexts.sort()
        add(figtexts[0][3])
    for title in axes:
        add(title)
    for item in sorted(figtexts):
        add(item[3])
    return out


def _all_texts(fig):
    texts = set(candidates(fig))
    for t in fig.texts:
        try:
            texts.add(norm(t.get_text()))
        except Exception:
            pass
    for ax in fig.axes:
        for t in ax.texts:
            try:
                if t.get_fontsize() >= 18:
                    texts.add(norm(t.get_text()))
            except Exception:
                pass
    return texts


def record(fig, fname):
    if not isinstance(fname, (str, os.PathLike)):
        return
    path = os.path.abspath(os.fsdecode(os.fspath(fname))).replace(os.sep, "/")
    m = PATH.match(path)
    if not m:
        return
    repo, book, gid, n = m.group(1), m.group(2), int(m.group(3)), int(m.group(4) or 1)
    if not os.path.isfile(os.path.join(repo, "static", "sheets", "catalog.json")):
        return
    found = candidates(fig)
    if not found:
        return
    PENDING[(repo, f"{book}/{gid}/{n}")] = (found, list(_all_texts(fig)))


def flush():
    if not PENDING:
        return
    by_repo = {}
    for (repo, key), value in PENDING.items():
        by_repo.setdefault(repo, {})[key] = value
    PENDING.clear()
    for repo, entries in by_repo.items():
        try:
            catalog_path = os.path.join(repo, "static", "sheets", "catalog.json")
            with open(catalog_path, encoding="utf-8") as f:
                catalog = json.load(f)
            listed = set()
            for t in catalog.get("tabs") or []:
                for ch in t.get("chartList") or []:
                    listed.add(f'{t.get("book")}/{t.get("gid")}/{ch.get("n", 1)}')
            dest = os.path.join(repo, "config", "rendered_titles.json")
            data = {}
            if os.path.isfile(dest):
                with open(dest, encoding="utf-8") as f:
                    data = json.load(f)
            changed = False
            for key, (found, texts) in entries.items():
                if key not in listed:
                    continue
                book, gid, n = key.split("/")
                name = gid + ("" if n == "1" else "_" + n) + ".json"
                jp = os.path.join(repo, "static", "sheets", "data", book, name)
                interactive = ""
                if os.path.isfile(jp):
                    with open(jp, encoding="utf-8") as f:
                        interactive = norm(json.load(f).get("title"))
                if interactive and interactive in texts:
                    if key in data:
                        del data[key]
                        changed = True
                    continue
                title = found[0]
                # Tables and multi-panel charts without interactive data: keep a
                # captured title only when recording already tracks that chart,
                # or when the builder rendered a real chart title.
                rec = {"title": title, "interactive": interactive}
                if data.get(key) != rec:
                    data[key] = rec
                    changed = True
            if changed:
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                tmp = dest + f".{os.getpid()}.tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(dict(sorted(data.items())), f, indent=1, ensure_ascii=False)
                    f.write("\n")
                os.replace(tmp, dest)
        except Exception as exc:
            print(f"rendered_titles: skipped ({exc})", file=sys.stderr)


def install():
    global _INSTALLED
    if _INSTALLED:
        return
    _INSTALLED = True
    import matplotlib.figure

    orig = matplotlib.figure.Figure.savefig

    @functools.wraps(orig)
    def savefig(self, fname, *args, **kwargs):
        result = orig(self, fname, *args, **kwargs)
        try:
            record(self, fname)
        except Exception as exc:
            print(f"rendered_titles: skipped ({exc})", file=sys.stderr)
        return result

    matplotlib.figure.Figure.savefig = savefig
    atexit.register(flush)
