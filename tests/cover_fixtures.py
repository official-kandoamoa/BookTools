"""Builds small EPUBs whose cover is wired in the many different ways real books do it (used by test_cover.py)."""
import io, os, posixpath, random, re, zipfile
import xml.etree.ElementTree as ET
from PIL import Image

COLORS = {"red": (200, 30, 30), "blue": (30, 30, 200), "green": (30, 170, 30)}

def picture(color, fmt="JPEG", size=(120, 180), seed=1):
    """A photo-like picture (noisy, so it can be compressed) whose dominant colour is `color`."""
    rng = random.Random(seed)
    base = COLORS[color]
    img = Image.new("RGB", size)
    px = img.load()
    for y in range(size[1]):
        for x in range(size[0]):
            n = rng.randint(-25, 25)
            px[x, y] = tuple(max(0, min(255, c + n)) for c in base)
    buf = io.BytesIO(); img.save(buf, fmt, **({"quality": 95} if fmt == "JPEG" else {})); return buf.getvalue()

def dominant(data):
    try:
        im = Image.open(io.BytesIO(data)).convert("RGB").resize((8, 8))
    except Exception:
        return "UNREADABLE"
    r = sum(p[0] for p in im.getdata()); g = sum(p[1] for p in im.getdata()); b = sum(p[2] for p in im.getdata())
    return max((("red", r), ("green", g), ("blue", b)), key=lambda t: t[1])[0]

CONTAINER = ('<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
             '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')

def page(body):
    return ('<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml" xmlns:xlink="http://www.w3.org/1999/xlink">'
            f'<head><title>t</title></head><body>{body}</body></html>')

def make(path, *, title="Book", version="2.0", meta_cover=None, prop_cover=(), guide=None, images=None,
         first_page="cover", cover_page_img=None, extra_manifest="", dangling=None, media_override=None,
         bytes_override=None, svg_cover_page=False, pages=None):
    """images: {href: (color, fmt)} ; prop_cover: hrefs that get properties=cover-image ;
    meta_cover: value of <meta name=cover content=...> (an id, or whatever string you want to test) ;
    guide: href of the guide cover reference ; first_page: 'cover' page wrapping cover_page_img, or 'text'"""
    images = images or {}
    items, files = [], {}
    ids = {}
    for n, (href, (color, fmt)) in enumerate(images.items()):
        iid = f"img{n}"; ids[href] = iid
        data = bytes_override.get(href) if bytes_override and href in bytes_override else picture(color, fmt, seed=n + 7)
        files["OEBPS/" + href] = data
        mt = (media_override or {}).get(href) or ("image/jpeg" if fmt == "JPEG" else "image/png")
        props = ' properties="cover-image"' if (href in prop_cover and version.startswith("3")) else ""
        items.append(f'<item id="{iid}" href="{href}" media-type="{mt}"{props}/>')
    if dangling:
        items.append(f'<item id="ghost" href="{dangling}" media-type="image/jpeg"/>')
    spine = []
    if pages:
        for pid, href, body in pages:
            files["OEBPS/" + href] = page(body)
            items.append(f'<item id="{pid}" href="{href}" media-type="application/xhtml+xml"/>'); spine.append(pid)
    elif first_page == "cover":
        img = cover_page_img or next(iter(images), None)
        body = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 500 750"><image width="500" height="750" xlink:href="{img}"/></svg>'
                if svg_cover_page else f'<div><img src="{img}" alt="cover"/></div>')
        files["OEBPS/cover.xhtml"] = page(body)
        items.append('<item id="coverpage" href="cover.xhtml" media-type="application/xhtml+xml"/>'); spine.append("coverpage")
    files["OEBPS/ch1.xhtml"] = page("<h1>Chapter 1</h1><p>text</p>")
    items.append('<item id="ch1" href="ch1.xhtml" media-type="application/xhtml+xml"/>'); spine.append("ch1")
    items.append('<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>')
    files["OEBPS/toc.ncx"] = ('<?xml version="1.0"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1"><head/>'
        '<docTitle><text>t</text></docTitle><navMap><navPoint id="n1" playOrder="1"><navLabel><text>Chapter 1</text></navLabel>'
        '<content src="ch1.xhtml"/></navPoint></navMap></ncx>')
    if version.startswith("3"):
        files["OEBPS/nav.xhtml"] = page('<nav xmlns:epub="http://www.idpf.org/2007/ops" epub:type="toc"><ol><li><a href="ch1.xhtml">Chapter 1</a></li></ol></nav>')
        items.append('<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>')
    meta = ""
    if meta_cover is not None:
        meta = f'<meta name="cover" content="{meta_cover}"/>'
    guide_xml = f'<guide><reference type="cover" title="Cover" href="{guide}"/></guide>' if guide else ""
    opf = (f'<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="{version}" unique-identifier="i">'
           f'<metadata xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:opf="http://www.idpf.org/2007/opf">'
           f'<dc:title>{title}</dc:title><dc:creator>A</dc:creator><dc:identifier id="i">id-{title}</dc:identifier><dc:language>en</dc:language>{meta}</metadata>'
           f'<manifest>{"".join(items)}{extra_manifest}</manifest><spine toc="ncx">{"".join(f"<itemref idref=%s/>" % chr(34)+i+chr(34) if False else f"<itemref idref={chr(34)}{i}{chr(34)}/>" for i in spine)}</spine>{guide_xml}</package>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", CONTAINER, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/content.opf", opf, compress_type=zipfile.ZIP_DEFLATED)
        for name, data in files.items():
            z.writestr(name, data, compress_type=zipfile.ZIP_DEFLATED)

# ---- reading back -------------------------------------------------------------------------------------
def _local(t): return t.rsplit("}", 1)[-1]

def inspect(path):
    """What different readers would conclude about the cover of `path`, plus integrity problems."""
    out = {"problems": []}
    z = zipfile.ZipFile(path)
    names = set(z.namelist())
    cont = ET.fromstring(z.read("META-INF/container.xml"))
    opf_path = next(e.get("full-path") for e in cont.iter() if _local(e.tag) == "rootfile")
    base = posixpath.dirname(opf_path)
    root = ET.fromstring(z.read(opf_path))
    items = {}; guide = None; meta_cover = []
    for el in root.iter():
        t = _local(el.tag)
        if t == "item": items[el.get("id")] = el
        elif t == "meta" and el.get("name") == "cover": meta_cover.append(el.get("content"))
        elif t == "reference" and (el.get("type") or "").lower() == "cover": guide = el.get("href")
    def path_of(el): return posixpath.normpath(posixpath.join(base, el.get("href")))
    def color(p):
        return dominant(z.read(p)) if p in names else "MISSING-FILE"
    prop = [i for i in items.values() if "cover-image" in (i.get("properties") or "").split()]
    out["property(epub3)"] = [color(path_of(i)) for i in prop] or None
    out["meta(epub2)"] = [color(path_of(items[m])) if m in items else f"NO-SUCH-ID({m})" for m in meta_cover] or None
    def img_in_page(p):
        if p not in names: return "MISSING-PAGE"
        h = z.read(p).decode("utf-8", "ignore")
        m = re.search(r'(?:src|xlink:href|href)="([^"]+\.(?:jpe?g|png|gif|webp))"', h)
        if not m: return "NO-IMG-IN-PAGE"
        return color(posixpath.normpath(posixpath.join(posixpath.dirname(p), m.group(1).replace("%20", " "))))
    if guide:
        gp = posixpath.normpath(posixpath.join(base, guide.split("#")[0]))
        out["guide"] = color(gp) if gp.lower().endswith((".jpg", ".jpeg", ".png")) else img_in_page(gp)
    else:
        out["guide"] = None
    spine = [i.get("idref") for i in root.iter() if _local(i.tag) == "itemref"]
    firsts = []
    for sid in spine[:3]:
        el = items.get(sid)
        if el is not None and "html" in (el.get("media-type") or ""):
            firsts.append(img_in_page(path_of(el)))
    out["first pages"] = firsts
    # integrity of every image: file exists, bytes decode, declared type matches the bytes
    for el in items.values():
        mt = el.get("media-type") or ""
        if mt.startswith("image/"):
            p = path_of(el)
            if p not in names: out["problems"].append(f"{el.get('href')}: in manifest but file missing"); continue
            data = z.read(p)
            try:
                kind = Image.open(io.BytesIO(data)).format.lower()
            except Exception:
                out["problems"].append(f"{el.get('href')}: bytes are not a readable image"); continue
            kind = {"jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}.get(kind, kind)
            if kind != mt: out["problems"].append(f"{el.get('href')}: declared {mt} but bytes are {kind}")
            ext = p.rsplit(".", 1)[-1].lower()
            if {"jpeg": "jpg"}.get(kind.split("/")[1], kind.split("/")[1]) != {"jpeg": "jpg"}.get(ext, ext):
                out["problems"].append(f"{el.get('href')}: file name ends .{ext} but bytes are {kind}")
    # every html page's <img>/<image> must resolve
    for el in items.values():
        if "html" in (el.get("media-type") or ""):
            p = path_of(el)
            if p in names:
                h = z.read(p).decode("utf-8", "ignore")
                for src in re.findall(r'(?:src|xlink:href)="([^"#]+)"', h):
                    tgt = posixpath.normpath(posixpath.join(posixpath.dirname(p), src.replace("%20", " ")))
                    if tgt not in names: out["problems"].append(f"{el.get('href')}: points at {src} which is missing")
    return out

def fmt(res):
    parts = [f"property={res['property(epub3)']}", f"meta={res['meta(epub2)']}", f"guide={res['guide']}", f"first={res['first pages']}"]
    return "  ".join(parts) + (f"   PROBLEMS: {res['problems']}" if res["problems"] else "")
R, B, G = ("red","JPEG"), ("blue","JPEG"), ("green","JPEG")
VARIANTS = {
 # name: (description, kwargs)
 "01_normal_calibre":   ("meta cover=id, guide->cover page (the common case, control)",
      dict(version="2.0", meta_cover="img0", images={"images/cover.jpg": R}, guide="cover.xhtml")),
 "02_epub3_property":   ("EPUB3 properties=cover-image only (control)",
      dict(version="3.0", prop_cover=("images/cover.jpg",), images={"images/cover.jpg": R})),
 "03_html_only":        ("cover only inside cover.xhtml <img>, image named image_0001.jpg, guide->cover.xhtml, no meta/property",
      dict(version="2.0", images={"images/image_0001.jpg": R}, guide="cover.xhtml")),
 "04_html_only_epub3":  ("EPUB3, cover only inside first html page, no guide, no meta/property, generic image name",
      dict(version="3.0", images={"Images/p001.jpg": R})),
 "05_meta_is_filename": ("<meta name=cover content=\"images/p001.jpg\"> (a file name, not a manifest id)",
      dict(version="2.0", meta_cover="images/p001.jpg", images={"images/p001.jpg": R}, guide="cover.xhtml")),
 "06_conflict":         ("EPUB3: property cover-image -> BLUE picture, meta cover -> RED picture, cover page shows RED",
      dict(version="3.0", prop_cover=("images/b.jpg",), meta_cover="img0", images={"images/a.jpg": R, "images/b.jpg": B}, cover_page_img="images/a.jpg")),
 "07_two_properties":   ("EPUB3: TWO items carry properties=cover-image (red first, blue second)",
      dict(version="3.0", prop_cover=("images/a.jpg", "images/b.jpg"), images={"images/a.jpg": R, "images/b.jpg": B})),
 "08_dangling_meta":    ("meta cover -> manifest item whose file is not in the zip",
      dict(version="2.0", meta_cover="ghost", images={"images/other.jpg": G}, dangling="images/ghost.jpg", first_page="text")),
 "09_guide_to_image":   ("guide cover points straight at the image, generic file name",
      dict(version="2.0", images={"images/p001.jpg": R}, guide="images/p001.jpg", first_page="text")),
 "10_wrong_mediatype":  ("cover.jpg is really PNG data but declared image/jpeg",
      dict(version="2.0", meta_cover="img0", images={"images/cover.jpg": R}, guide="cover.xhtml",
           bytes_override={"images/cover.jpg": picture("red", "PNG")})),
 "11_svg_cover_page":   ("cover page uses <svg><image xlink:href>, meta cover present",
      dict(version="2.0", meta_cover="img0", images={"images/cover.jpg": R}, svg_cover_page=True)),
 "13_cover_page_not_first": ("meta cover; spine = [title text page, cover page with the picture]",
      dict(version="2.0", meta_cover="img0", images={"images/cover.jpg": R}, first_page="x",
           pages=[("t","title.xhtml","<h1>Title</h1>"),("cp","cover.xhtml",'<img src="images/cover.jpg"/>')])),
 "14_similar_names":    ("cover is images/1.jpg (red, meta cover); first page shows a DIFFERENT picture images/11.jpg (blue)",
      dict(version="2.0", meta_cover="img0", images={"images/1.jpg": R, "images/11.jpg": B}, first_page="x",
           pages=[("p","p.xhtml",'<img src="images/11.jpg"/>')])),
 "12_cover_name_only":  ("no pointers at all, but file is images/cover.jpg (guessed by name)",
      dict(version="2.0", images={"images/cover.jpg": R}, first_page="text")),
}


def build(dirpath):
    os.makedirs(dirpath, exist_ok=True)
    for name, (_description, kwargs) in VARIANTS.items():
        make(os.path.join(dirpath, name + ".epub"), title=name, **kwargs)


def simple_epub(path, title, files, items, nav_property=True):
    """A small EPUB 3 with the given pages. files: {name: text}; items: [(id, name)] of its (x)html pages in reading order.
    With nav_property=False the contents page nav.xhtml exists but is not labelled as the contents page."""
    names = dict(items)
    entries = [(i, n) for i, n in items]
    nav_body = "".join(f'<li><a href="{n}">{i.upper()}</a></li>' for i, n in entries)
    all_files = dict(files)
    all_files["nav.xhtml"] = page(f'<nav xmlns:epub="http://www.idpf.org/2007/ops" epub:type="toc"><ol>{nav_body}</ol></nav>')
    manifest = "".join(f'<item id="{i}" href="{n}" media-type="application/xhtml+xml"/>' for i, n in names.items())
    manifest += f'<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml"{" properties=" + chr(34) + "nav" + chr(34) if nav_property else ""}/>'
    spine = "".join(f'<itemref idref="{i}"/>' for i, _n in entries)
    opf = ('<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="i">'
           '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
           f'<dc:title>{title}</dc:title><dc:creator>A</dc:creator><dc:identifier id="i">id-{title}</dc:identifier>'
           '<dc:language>en</dc:language><meta property="dcterms:modified">2020-01-01T00:00:00Z</meta></metadata>'
           f'<manifest>{manifest}</manifest><spine>{spine}</spine></package>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", CONTAINER)
        z.writestr("OEBPS/content.opf", opf)
        for name, data in all_files.items():
            z.writestr("OEBPS/" + name, data)
