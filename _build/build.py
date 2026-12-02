"""
Incus Data static site generator.

Reads the scraped live site in  ../../incus-data ref  and renders every page
into the Eduleb template layout in  ../  (the incus-data folder).

    python _build/build.py            (run from the incus-data folder)

Needs: beautifulsoup4, lxml   (pip install -r _build/requirements.txt)

Hand-written content (homepage copy, contact details, navigation) lives in
_build/site_data.py. Everything else comes from the reference scrape.
"""
import html as H
import json
import os
import posixpath
import re
import shutil
import sys
from collections import Counter, OrderedDict
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse, unquote, quote

from bs4 import BeautifulSoup, Comment, NavigableString, Tag

sys.path.insert(0, str(Path(__file__).parent))
import site_data as SD  # noqa: E402

SITE = Path(__file__).resolve().parents[1]
REF = SITE.parent / "incus-data ref"
PAGES_DIR = REF / "02-pages"
API = REF / "99-raw-data" / "wp-api"
UPLOADS = REF / "04-media" / "uploads"
PDFS = REF / "04-media" / "pdf"
LIVE = "https://incusdata.com"

OUT = OrderedDict()          # out path (posix, relative to SITE) -> html
SITEMAP = []                 # (path, lastmod)
WARN = Counter()
COPIED = set()

# Pages that are WooCommerce/LMS/system pages or expired one-offs -> not rebuilt
SKIP_PAGES = {"cart", "checkout", "my-account", "login", "shop", "academy", "academy/profile",
              "welcome-to-jumpstart-python-programming", "thank-you-for-enrolling"}
# Old URLs found in content that point at pages under a new name
ALIASES = {"resources/virtual-classroom": "resources/virtual-training",
           "categories": "blog", "blog/categories": "blog",
           "courses/html5-css-course": "courses/html-css-course",
           "courses/object-oriented-analysis-design-course": "courses/oo-analysis-design-course"}
POST_SLUGS = set()
POSTS_PER_PAGE = 12


# --------------------------------------------------------------------------- routing
def route_for_path(path):
    """Live URL path -> output file (posix, relative to site root) or None."""
    p = unquote(path).strip("/")
    p = re.sub(r"/+", "/", p)
    p = ALIASES.get(p, p)
    if p in ("", "index.php", "home"):
        return "index.html"
    if p.startswith("categories/"):
        return f"blog/category/{p.split('/')[1]}.html"
    if p.startswith("blog/page/"):
        n = p.split("/")[2]
        return "blog.html" if n == "1" else f"blog/page/{n}.html"
    return p + ".html"


def rel(target, current):
    """Relative link from page `current` to file `target` (both relative to site root)."""
    r = os.path.relpath(target, os.path.dirname(current) or ".").replace("\\", "/")
    return r


def link_for(url, current):
    """Rewrite any URL found in content to a local relative link where possible."""
    if not url:
        return url
    url = url.strip().lstrip("(")
    if re.fullmatch(r"(www\.)?[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.(com|org|net|io|co\.za|gov|edu)(/\S*)?", url):
        url = "https://" + url   # bare domain typed without a scheme
    if url.startswith(("mailto:", "tel:", "#", "javascript:", "data:")):
        return url
    if url.startswith("//"):
        url = "https:" + url
    bare = url.split("#")[0].strip("/")
    if bare and "/" not in bare and ":" not in bare and "." not in bare and bare in POST_SLUGS:
        return rel(f"blog/{bare}.html", current) + (url[url.index("#"):] if "#" in url else "")
    if url.startswith("/"):
        url = LIVE + url
    u = urlparse(url)
    if u.netloc.replace("www.", "") != "incusdata.com":
        return url
    path = unquote(u.path)
    frag = f"#{u.fragment}" if u.fragment else ""
    if "/wp-content/uploads/" in path:
        local = copy_upload(url)
        return rel(local, current) if local else url
    if path.startswith("/pdf/"):
        local = copy_pdf(path)
        return rel(local, current) if local else url
    if path.startswith(("/wp-", "/feed", "/tag/")) or re.search(r"\.(php|xml|zip|exe)$", path):
        return url
    target = route_for_path(path)
    if target in KNOWN_ROUTES:
        return rel(target, current) + frag
    key = path.strip("/")
    # WordPress also resolves posts at /<slug> and by slug prefix (/blog/java-assert -> java-assertions)
    last = key.split("/")[-1]
    if key.count("/") <= 1 and last:
        if last in POST_SLUGS:
            return rel(f"blog/{last}.html", current) + frag
        guess = [s for s in POST_SLUGS if s.startswith(last) or s.endswith("-" + last)]
        if len(guess) == 1:
            return rel(f"blog/{guess[0]}.html", current) + frag
    if key in SKIP_PAGES or key.startswith(("academy", "shop", "product")):
        return rel("contact.html", current)
    WARN[f"unresolved link {path}"] += 1
    return url


def copy_upload(url):
    path = unquote(urlparse(url).path)
    m = re.search(r"/wp-content/uploads/(.+)$", path)
    if not m:
        return None
    sub = m.group(1)
    src = UPLOADS / sub
    if not src.exists():
        alt = re.sub(r"-\d+x\d+(\.\w+)$", r"\1", sub)   # fall back to the original size
        if (UPLOADS / alt).exists():
            sub, src = alt, UPLOADS / alt
        else:
            WARN[f"missing image {sub}"] += 1
            return None
    dest = f"assets/img/uploads/{sub}"
    if src.suffix.lower() in (".png", ".jpg", ".jpeg") and src.stat().st_size > OPTIMISE_OVER and Image:
        dest = str(Path(dest).with_suffix(".webp")).replace("\\", "/")
        if dest not in COPIED:
            optimise_image(src, SITE / dest)
            COPIED.add(dest)
        return dest
    if dest not in COPIED:
        (SITE / dest).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, SITE / dest)
        COPIED.add(dest)
    return dest


OPTIMISE_OVER = 250_000   # bytes: larger PNG/JPEGs are resized and saved as WebP
MAX_WIDTH = 1400
try:
    from PIL import Image
except ImportError:      # Pillow is optional; without it images are copied as-is
    Image = None


def optimise_image(src, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_mtime >= src.stat().st_mtime:
        return
    with Image.open(src) as im:
        im = im.convert("RGBA") if im.mode in ("P", "LA") else im
        if im.width > MAX_WIDTH:
            im = im.resize((MAX_WIDTH, round(im.height * MAX_WIDTH / im.width)), Image.LANCZOS)
        im.save(dest, "WEBP", quality=82, method=6)


def copy_pdf(path):
    name = os.path.basename(path)
    src = PDFS / name
    if not src.exists():
        WARN[f"missing pdf {name}"] += 1
        return None
    dest = f"assets/pdf/{name}"
    if dest not in COPIED:
        (SITE / "assets/pdf").mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, SITE / dest)
        COPIED.add(dest)
    return dest


# --------------------------------------------------------------------------- content cleaning
KEEP_TAGS = {"h2", "h3", "h4", "h5", "h6", "p", "ul", "ol", "li", "a", "strong", "b", "em", "i", "img",
             "table", "thead", "tbody", "tfoot", "tr", "th", "td", "blockquote", "figure", "figcaption",
             "br", "hr", "pre", "code", "sup", "sub", "dl", "dt", "dd", "iframe", "small", "u", "s", "mark", "cite"}
KEEP_ATTRS = {"a": {"href", "title", "target"}, "img": {"src", "alt", "title"},
              "td": {"colspan", "rowspan"}, "th": {"colspan", "rowspan"},
              "iframe": {"src", "title", "allow", "allowfullscreen"}}
DROP_TAGS = ["script", "style", "noscript", "svg", "form", "input", "select", "textarea", "button",
             "link", "meta", "label", "nav"]


def accordion_html(items, uid):
    """items: [(question, answer_html)] -> Bootstrap accordion matching the template FAQ styles."""
    out = [f'<div class="accordion" id="acc-{uid}">']
    for i, (q, a) in enumerate(items):
        cid = f"c-{uid}-{i}"
        out.append(
            f'<div class="accordion-item"><h2 class="accordion-header" id="h-{cid}">'
            f'<button class="accordion-button collapsed" type="button" data-bs-toggle="collapse" '
            f'data-bs-target="#{cid}" aria-expanded="false" aria-controls="{cid}">{H.escape(q)}</button></h2>'
            f'<div id="{cid}" class="accordion-collapse collapse" aria-labelledby="h-{cid}" data-bs-parent="#acc-{uid}">'
            f'<div class="accordion-body">{a}</div></div></div>')
    out.append("</div>")
    return "".join(out)


def clean(node_html, current, drop_first_h1=True, keep_testimonial_marker=False):
    """Turn Elementor/WordPress markup into clean semantic HTML for the template."""
    soup = BeautifulSoup(node_html, "lxml")
    body = soup.body or soup
    for c in body.find_all(string=lambda t: isinstance(t, Comment)):
        c.extract()
    # testimonial widgets are rendered separately
    for w in body.select(".tss-wrapper"):
        if keep_testimonial_marker:
            w.replace_with(soup.new_tag("testimonials"))
        else:
            w.decompose()
    # Elementor toggles / accordions -> template accordion. They are inserted after cleaning
    # (as @@ACCn@@ markers), otherwise the cleaner would strip their <button> headers.
    accs = []
    for n, tog in enumerate(body.select(".elementor-toggle, .elementor-accordion")):
        items = []
        for it in tog.select(".elementor-toggle-item, .elementor-accordion-item"):
            t = it.select_one(".elementor-toggle-title, .elementor-accordion-title, .elementor-tab-title")
            c = it.select_one(".elementor-tab-content")
            if t and c:
                items.append((t.get_text(" ", strip=True), clean(str(c), current, drop_first_h1=False)))
        marker = f"@@ACC{len(accs)}@@"
        accs.append(accordion_html(items, f"{abs(hash(str(tog)[:200])) % 10**6}{n}"))
        tog.replace_with(NavigableString(marker))
    # Elementor buttons -> template buttons
    for a in body.select("a.elementor-button, a.elementor-button-link, a.showContactPopup, .showContactPopup a"):
        text = a.get_text(" ", strip=True)
        href = a.get("href", "#")
        if href in ("#", "") or "showContactPopup" in " ".join(a.get("class", [])) or "#elementor-action" in href:
            href = LIVE + "/contact"
        new = soup.new_tag("a", href=href)
        new["data-btn"] = "1"
        new.string = text or "Contact us"
        a.replace_with(new)
    for t in body.find_all(DROP_TAGS):
        t.decompose()
    for t in body.select(".screen-reader-text, .elementor-hidden-desktop, .elementor-widget-theme-site-logo, "
                         ".elementor-widget-search-form, .elementor-widget-social-icons, .tss-readmore-toggle"):
        t.decompose()
    for ifr in body.find_all("iframe"):
        if not re.search(r"youtube|vimeo|google\.com/maps", ifr.get("src", "")):
            ifr.decompose()
    # icon <i> elements
    for i in body.find_all("i"):
        if i.get("class") or not i.get_text(strip=True):
            i.decompose()
    # code blocks: keep text exactly
    for pre in body.find_all("pre"):
        txt = pre.get_text()
        pre.clear()
        code = soup.new_tag("code")
        code.string = txt
        pre.append(code)
    if drop_first_h1:
        h1 = body.find("h1")
        if h1:
            h1.decompose()
    for h1 in body.find_all("h1"):
        h1.name = "h2"
    # unwrap anything not whitelisted (keeps our generated accordions)
    for t in list(body.find_all(True)):
        if t.parent is None:
            continue
        if t.find_parent(class_="accordion") or "accordion" in (t.get("class") or [""])[0:1][0]:
            continue
        if t.name in ("testimonials",):
            continue
        if t.name not in KEEP_TAGS:
            t.unwrap()
    # attributes
    for t in body.find_all(True):
        if t.find_parent(class_="accordion") or (t.get("class") and any("accordion" in c for c in t["class"])):
            continue
        is_btn = t.get("data-btn")
        allowed = KEEP_ATTRS.get(t.name, set())
        for a in list(t.attrs):
            if a not in allowed:
                del t[a]
        if t.name == "a":
            t["href"] = link_for(t.get("href", ""), current)
            if not t["href"].strip():
                # WordPress buttons with no link: quote buttons go to the contact page, the rest become text
                if "quote" in t.get_text().lower() or is_btn:
                    t["href"] = rel("contact.html", current)
                else:
                    t.unwrap()
                    continue
            if is_btn:
                t["class"] = "btn_one"
            if t["href"].startswith("http") and "incusdata.com" not in t["href"]:
                t["target"] = "_blank"
                t["rel"] = "noopener"
        elif t.name == "img":
            src = t.get("src", "")
            t["src"] = link_for(src, current) if src else ""
            t["class"] = "img-fluid"
            t["loading"] = "lazy"
            if not t["src"]:
                t.decompose()
        elif t.name == "table":
            t["class"] = "table table-bordered table-sm incus-table"
        elif t.name == "iframe":
            t["loading"] = "lazy"
    # remove empty elements
    for _ in range(3):
        for t in body.find_all(["p", "h2", "h3", "h4", "h5", "h6", "li", "strong", "em", "a", "figure", "ul"]):
            if not t.get_text(strip=True) and not t.find(["img", "iframe", "br", "hr"]):
                t.decompose()
    out = "".join(str(c) for c in body.contents)
    out = re.sub(r"\n\s*\n+", "\n", out)
    # wrap stray top-level text in <p>
    frag = BeautifulSoup(out, "lxml")
    root = frag.body or frag
    block = {"h2", "h3", "h4", "h5", "h6", "p", "ul", "ol", "table", "blockquote", "figure", "pre", "div",
             "hr", "dl", "iframe", "testimonials"}
    new, buf = [], []

    def flush():
        txt = "".join(buf).strip()
        if BeautifulSoup(txt, "lxml").get_text(strip=True) or "<img" in txt:
            new.append(f"<p>{txt}</p>")
        buf.clear()
    for c in list(root.contents):
        if isinstance(c, Tag) and c.name in block:
            flush()
            new.append(str(c))
        else:
            buf.append(str(c))
    flush()
    out = "\n".join(new)
    # Elementor often puts several paragraphs in one <p> separated by line breaks: split them
    def split_p(m):
        inner = m.group(1).strip()
        parts = [x.strip() for x in re.split(r"\s*\n\s*|<br\s*/?>\s*<br\s*/?>", inner) if x.strip()]
        return "".join(f"<p>{x}</p>" for x in parts) if len(parts) > 1 else m.group(0)
    out = re.sub(r"<p>((?:(?!</?p\b|<pre|<code).)*?\n(?:(?!</?p\b|<pre|<code).)*?)</p>", split_p, out, flags=re.S)
    out = re.sub(r"(<table\b.*?</table>)", r'<div class="table-responsive">\1</div>', out, flags=re.S)
    for i, a in enumerate(accs):
        out = out.replace(f"<p>@@ACC{i}@@</p>", a).replace(f"@@ACC{i}@@", a)
    return out


def split_sections(clean_html):
    """Split clean HTML into [(h2 title or '', html)] by <h2>."""
    soup = BeautifulSoup(clean_html, "lxml")
    root = soup.body or soup
    secs, title, buf = [], "", []
    for c in root.contents:
        if isinstance(c, Tag) and c.name == "h2":
            if title or "".join(buf).strip():
                secs.append((title, "".join(buf)))
            title, buf = c.get_text(" ", strip=True), []
        else:
            buf.append(str(c))
    secs.append((title, "".join(buf)))
    return secs


def collapsible(html_frag, level="h2", min_sections=3, cls="c_section"):
    """Wrap each <level> section in <details> (open by default). incus.js collapses all but the
    first on phones, so long pages show their headings first and nothing is hidden on desktop."""
    soup = BeautifulSoup(html_frag, "lxml")
    root = soup.body or soup
    intro, secs, title, buf = [], [], None, []
    for c in root.contents:
        if isinstance(c, Tag) and c.name == level:
            if title is not None:
                secs.append((title, "".join(buf)))
            title, buf = c.decode_contents(), []
        elif title is None:
            intro.append(str(c))
        else:
            buf.append(str(c))
    if title is not None:
        secs.append((title, "".join(buf)))
    # the live site repeats some sections (responsive copies): drop a later section whose heading
    # and text match an earlier one
    seen, kept = {}, []
    for t, body in secs:
        key = BeautifulSoup(t, "lxml").get_text(" ", strip=True).lower()
        words = set(re.findall(r"\w+", BeautifulSoup(body, "lxml").get_text(" ").lower()))
        prev = seen.get(key)
        if prev is not None and words and len(words & prev) / len(words | prev) > 0.8:
            continue
        seen[key] = words
        kept.append((t, body))
    secs = kept
    if len(secs) < min_sections:
        return html_frag
    out = "".join(intro)
    used = {"overview", "curriculum", "booking", "reviews", "main", "site-header"}   # tab / page ids
    for t, body in secs:
        sid = slugify(t)
        if cls == "c_module" or sid in used:
            sid = (cls.replace("c_", "") + "-" + sid) if cls == "c_module" else sid
        base, n = sid, 2
        while sid in used:
            sid, n = f"{base}-{n}", n + 1
        used.add(sid)
        out += (f'<details class="{cls}" id="{sid}" open><summary><{level}>{t}</{level}></summary>'
                f'<div class="c_body">{body}</div></details>')
    return out


def read_more(html_frag, keep=1, label="Read more"):
    """Show the first `keep` paragraphs; tuck the rest behind a 'Read more' toggle (no content is lost)."""
    soup = BeautifulSoup(html_frag, "lxml")
    blocks = [c for c in (soup.body or soup).contents if isinstance(c, Tag)]
    if len(blocks) <= keep:
        return html_frag
    head = "".join(str(b) for b in blocks[:keep])
    rest = "".join(str(b) for b in blocks[keep:])
    return f'{head}<details class="read_more"><summary>{label}</summary>{rest}</details>'


def text(html_frag):
    return BeautifulSoup(html_frag, "lxml").get_text(" ", strip=True)


# --------------------------------------------------------------------------- data loading
def load_json(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def page_key(link):
    return urlparse(link).path.strip("/")


def ref_page(key):
    d = PAGES_DIR / (key or "home")
    meta = load_json(d / "meta.json")
    raw = (d / "page.html").read_text(encoding="utf-8") if (d / "page.html").exists() else None
    return meta, raw


def main_html(raw):
    s = BeautifulSoup(raw, "lxml")
    m = s.find(attrs={"data-elementor-type": "wp-page"}) or s.find("main")
    return str(m)


def bio_of(item):
    """'Renier, Private, Classroom training' from the testimonial's author-bio spans."""
    el = item.select_one(".author-bio")
    if not el:
        return ""
    parts = [x.strip(" ,") for x in el.stripped_strings]
    return ", ".join(x for x in parts if x)


def load_testimonials():
    """All testimonials from /resources/testimonials, tagged with course names."""
    meta, raw = ref_page("resources/testimonials")
    s = BeautifulSoup(raw, "lxml")
    iso = {o.get("value", "").lstrip("."): o.get_text(strip=True) for o in s.select(".filters-select option")}
    out, seen = [], set()
    for it in s.select(".tss-grid-item"):
        name = it.select_one(".author-name")
        body = it.select_one(".item-content")
        if not name or not body:
            continue
        cls = it.get("class", [])
        t = {"name": name.get_text(strip=True),
             "bio": bio_of(it),
             "text": body.get_text(" ", strip=True),
             "rating": next((int(c.split("_")[1]) for c in cls if re.fullmatch(r"rating_\d", c)), 5),
             "courses": [iso[c] for c in cls if c in iso],
             "front": "front-page-testimonials" in cls}
        key = (t["name"], t["text"][:60])
        if key not in seen:
            seen.add(key)
            out.append(t)
    return out


def course_testimonials(raw):
    s = BeautifulSoup(raw, "lxml")
    out = []
    for it in s.select(".tss-grid-item"):
        n, b = it.select_one(".author-name"), it.select_one(".item-content")
        if n and b:
            out.append({"name": n.get_text(strip=True),
                        "bio": bio_of(it),
                        "text": b.get_text(" ", strip=True), "rating": 5})
    return out


def load_schedule():
    """Price / days / dates per course from the schedule table."""
    meta, raw = ref_page("schedule")
    s = BeautifulSoup(raw, "lxml")
    info = {}
    for tr in s.select("table tr"):
        tds = tr.find_all(["td", "th"])
        a = tr.find("a", href=True)
        if not a or len(tds) < 3:
            continue
        key = page_key(a["href"])
        info[key] = {"days": tds[1].get_text(strip=True), "price": tds[2].get_text(strip=True)}
    return info


def load_course_catalogue():
    """Categories and their courses, from the course list page."""
    meta, raw = ref_page("courses")
    m = BeautifulSoup(main_html(raw), "lxml")
    cats, cur = OrderedDict(), None
    for el in m.find_all(["h2", "a"]):
        if el.name == "h2":
            a = el.find("a", href=True)
            name = el.get_text(" ", strip=True)
            key = page_key(a["href"]) if a else "courses/courses-on-request"
            if "older" in name.lower():
                name = "Courses on request"
            cur = cats.setdefault(key, {"name": name, "courses": []})
        elif cur is not None and el.find_parent("h2") is None:
            k = page_key(el["href"]) if el.get("href") else ""
            if k.startswith("courses/") and k not in cur["courses"] and k != "courses/custom-courses":
                cur["courses"].append(k)
    return cats


# --------------------------------------------------------------------------- layout
def nav_active(cur, target, children):
    """True when the current page belongs to this top-level menu item."""
    if cur == target or cur in {t for _, t in children}:
        return True
    section = target[:-5] if target.endswith(".html") else target
    return section not in ("", "index") and cur.startswith(section + "/")


def nav_html(cur):
    """Desktop menu items (with dropdown panels) and the mobile slide-menu items."""
    def L(target):
        return rel(target, cur)
    desk, mob = [], []
    for item in SD.NAV:
        label, target, children = item[0], item[1], item[2] if len(item) > 2 else []
        href = L(target) if target else "#"
        active = nav_active(cur, target, children)
        cls = "nav_item" + (" has_dd" if children else "") + (" is_active" if active else "")
        aria = ' aria-current="page"' if cur == target else ""
        if children:
            def lis(items):
                return "".join(f'<li><a href="{L(t)}"{current if cur == t else ""}>{H.escape(l)}</a></li>' for l, t in items)
            current = ' aria-current="page"'
            sub = lis(children)
            wide = len(children) > 6
            if wide:   # e.g. Courses: categories in two columns, "all courses" links in a footer row
                panel = (f'<div class="dd_panel dd_wide"><ul>{lis(children[:-2])}</ul>'
                         f'<ul class="dd_foot">{lis(children[-2:])}</ul></div>')
            else:
                panel = f'<div class="dd_panel"><ul>{sub}</ul></div>'
            desk.append(f'<li class="{cls}"><a class="nav_link" href="{href}" aria-haspopup="true"{aria}>{H.escape(label)}'
                        f'<i class="ti-angle-down" aria-hidden="true"></i></a>{panel}</li>')
            mob.append(f'<li><a href="{href}">{H.escape(label)}</a><ul class="sub-menu">{sub}</ul></li>')
        else:
            desk.append(f'<li class="{cls}"><a class="nav_link" href="{href}"{aria}>{H.escape(label)}</a></li>')
            mob.append(f'<li><a href="{href}">{H.escape(label)}</a></li>')
    c = SD.CONTACT
    mob.append(f'<li class="mm_contact"><a href="tel:{c["office_tel"]}">Call {c["office"]}</a></li>')
    mob.append(f'<li class="mm_contact"><a href="{c["whatsapp_link"]}" target="_blank" rel="noopener">WhatsApp us</a></li>')
    mob.append(f'<li class="mm_cta"><a href="{L("contact.html")}">Get a quote</a></li>')
    return "".join(desk), "".join(mob)


def footer_html(cur):
    L = lambda t: rel(t, cur)  # noqa: E731
    cols = []
    for title, links in SD.FOOTER_COLUMNS:
        lis = "".join(f'<li><a href="{L(t)}">{H.escape(l)}</a></li>' for l, t in links)
        cols.append(f'<div class="col-lg-2 col-sm-6 col-xs-12"><div class="single_footer"><h4>{title}</h4><ul>{lis}</ul></div></div>')
    c = SD.CONTACT
    return f"""
		<!-- START FOOTER -->
		<div class="footer section-padding">
			<div class="container">
				<div class="row">
					<div class="col-lg-3 col-sm-6 col-xs-12">
						<div class="single_footer">
							<a href="{L('index.html')}"><img src="{L('assets/img/brand/logo.png')}?v={ASSET_VERSION}" alt="Incus Data Programming Courses" width="{LOGO_SIZE[0]}" height="{LOGO_SIZE[1]}"></a>
							<p>{SD.FOOTER_BLURB}</p>
							<div class="social_profile">
								<ul>
									<li><a class="f_facebook" href="{c['facebook']}" target="_blank" rel="noopener" aria-label="Facebook"><i class="fa-brands fa-facebook-f"></i></a></li>
									<li><a class="f_linkedin" href="{c['linkedin']}" target="_blank" rel="noopener" aria-label="LinkedIn"><i class="fa-brands fa-linkedin-in"></i></a></li>
									<li><a class="f_instagram" href="{c['whatsapp_link']}" target="_blank" rel="noopener" aria-label="WhatsApp"><i class="fa-brands fa-whatsapp"></i></a></li>
								</ul>
							</div>
						</div>
					</div><!--- END COL -->
					{''.join(cols)}
					<div class="col-lg-3 col-sm-6 col-xs-12">
						<div class="single_footer">
							<h4>Contact Info</h4>
							<div class="sf_contact"><span class="ti-map"></span><p>{c['address']}</p></div>
							<div class="sf_contact"><span class="ti-mobile"></span><p><a href="tel:{c['office_tel']}">{c['office']}</a> (office)</p></div>
							<div class="sf_contact"><span class="ti-comment"></span><p><a href="{c['whatsapp_link']}" target="_blank" rel="noopener">Contact us on WhatsApp</a></p></div>
							<div class="sf_contact"><span class="ti-email"></span><p><a href="mailto:{c['email']}">{c['email']}</a></p></div>
						</div>
					</div><!--- END COL -->
				</div><!--- END ROW -->
			</div><!--- END CONTAINER -->
		</div>
		<!-- END FOOTER -->

		<!-- START FOOTER COPYRIGHT -->
		<div class="foot_copy">
			<div class="footer_copyright">
				<p>&copy; {datetime.now().year} Incus Data (Pty) Ltd. All rights reserved. &bull; <a href="{L('about/legal.html')}">Legal</a> &bull; <a href="{L('about/website-policy.html')}">Website policy</a></p>
				<p class="theme_credit">Template by <a href="https://bestwpware.com/" target="_blank" rel="noopener">Bestwpware</a> &bull; Distributed by <a href="https://themewagon.com" target="_blank" rel="noopener">ThemeWagon</a></p>
			</div>
		</div>
		<!-- END FOOTER COPYRIGHT -->"""


def layout(cur, title, body, desc="", og_image=None, canonical_path=None, body_class="", mobile_bar=""):
    P = lambda t: rel(t, cur)  # noqa: E731
    desk, mob = nav_html(cur)
    if canonical_path is None:
        canonical_path = "" if cur == "index.html" else cur[:-5]
    canonical = f"{LIVE}/{canonical_path}".rstrip("/") if canonical_path else LIVE + "/"
    og = f'\n\t\t<meta property="og:image" content="{og_image}">' if og_image else ""
    desc = H.escape(desc or SD.DEFAULT_DESCRIPTION, quote=True)
    c = SD.CONTACT
    floating = (f'\t\t<a class="wa_float" href="{c["whatsapp_link"]}" target="_blank" rel="noopener" '
                f'aria-label="Chat to us on WhatsApp"><i class="fa-brands fa-whatsapp"></i></a>\n\t\t{mobile_bar}')
    return f"""<!DOCTYPE html>
<html lang="en">

	<head>
		<!-- Meta -->
		<meta charset="utf-8">
		<script>document.documentElement.classList.add('js');</script>
		<meta http-equiv="X-UA-Compatible" content="IE=edge">
		<meta name="viewport" content="width=device-width, initial-scale=1, shrink-to-fit=no">
		<meta name="description" content="{desc}">
		<!-- SITE TITLE -->
		<title>{H.escape(title)}</title>
		<link rel="canonical" href="{canonical}">
		<meta property="og:type" content="website">
		<meta property="og:site_name" content="Incus Data">
		<meta property="og:title" content="{H.escape(title, quote=True)}">
		<meta property="og:description" content="{desc}">
		<meta property="og:url" content="{canonical}">{og}
		<link rel="icon" href="{P('assets/img/brand/favicon-48.png')}?v={ASSET_VERSION}" sizes="48x48" type="image/png">
		<link rel="icon" href="{P('assets/img/brand/favicon.png')}?v={ASSET_VERSION}" sizes="192x192" type="image/png">
		<link rel="apple-touch-icon" href="{P('assets/img/brand/apple-touch-icon.png')}?v={ASSET_VERSION}">
		<!-- Latest Bootstrap min CSS -->
		<link rel="stylesheet" href="{P('assets/bootstrap/css/bootstrap.min.css')}">
		<!-- Google Font -->
		<link href="https://fonts.googleapis.com/css2?family=DM+Sans:ital,opsz,wght@0,9..40,100..1000;1,9..40,100..1000&display=swap" rel="stylesheet">
		<link href="https://fonts.googleapis.com/css2?family=Jost:ital,wght@0,100..900;1,100..900&display=swap" rel="stylesheet">
		<link href="https://fonts.googleapis.com/css2?family=Roboto+Mono:wght@400;500&display=swap" rel="stylesheet">
		<!-- Font Awesome CSS -->
		<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.2/css/all.min.css">
		<link rel="stylesheet" href="{P('assets/fonts/font-awesome.min.css')}">
		<link rel="stylesheet" href="{P('assets/fonts/themify-icons.css')}">
		<!--- owl carousel Css-->
		<link rel="stylesheet" href="{P('assets/owlcarousel/css/owl.carousel.css')}">
		<link rel="stylesheet" href="{P('assets/owlcarousel/css/owl.theme.css')}">
		<!--jquery-simple-mobilemenu Css-->
		<link rel="stylesheet" href="{P('assets/css/jquery-simple-mobilemenu.css')}?v={ASSET_VERSION}">
		<!-- MAGNIFIC CSS -->
		<link rel="stylesheet" href="{P('assets/css/magnific-popup.css')}">
		<!-- animate CSS -->
		<link rel="stylesheet" href="{P('assets/css/animate.css')}">
		<!-- Style CSS -->
		<link rel="stylesheet" href="{P('assets/css/style.css')}?v={ASSET_VERSION}">
		<!-- Incus Data brand + content styles -->
		<link rel="stylesheet" href="{P('assets/css/incus.css')}?v={ASSET_VERSION}">
		<link rel="stylesheet" href="{P('assets/css/incus-responsive.css')}?v={ASSET_VERSION}">
		<link rel="stylesheet" href="{P('assets/css/incus-header.css')}?v={ASSET_VERSION}">
		<link rel="stylesheet" href="{P('assets/css/incus-system.css')}?v={ASSET_VERSION}">
		<link rel="stylesheet" href="{P('assets/css/incus-layout.css')}?v={ASSET_VERSION}">
		<link rel="stylesheet" href="{P('assets/css/incus-mobile.css')}?v={ASSET_VERSION}">
		<link rel="stylesheet" href="{P('assets/css/incus-motion.css')}?v={ASSET_VERSION}">
	</head>

	<body data-spy="scroll" data-offset="80" class="{body_class}">

		<a class="skip_link" href="#main">Skip to content</a>

		<!-- START TOP BAR (desktop) -->
		<div class="topbar">
			<div class="container topbar_inner">
				<ul class="topbar_info">
					<li><i class="ti-mobile" aria-hidden="true"></i><a href="tel:{c['office_tel']}">{c['office']}</a></li>
					<li><i class="ti-email" aria-hidden="true"></i><a href="mailto:{c['email']}">{c['email']}</a></li>
					<li class="topbar_hours"><i class="ti-time" aria-hidden="true"></i>Mon–Thu 08:00–16:30 &middot; Fri 08:00–16:00</li>
				</ul>
				<ul class="topbar_social">
					<li><a href="{c['whatsapp_link']}" target="_blank" rel="noopener"><i class="fa-brands fa-whatsapp" aria-hidden="true"></i> WhatsApp</a></li>
					<li><a href="{c['linkedin']}" target="_blank" rel="noopener" aria-label="LinkedIn"><i class="fa-brands fa-linkedin-in" aria-hidden="true"></i></a></li>
					<li><a href="{c['facebook']}" target="_blank" rel="noopener" aria-label="Facebook"><i class="fa-brands fa-facebook-f" aria-hidden="true"></i></a></li>
				</ul>
			</div>
		</div>
		<!-- END TOP BAR -->

		<!-- START HEADER -->
		<header class="incus_header" id="site-header">
			<div class="container header_inner">
				<a class="header_logo" href="{P('index.html')}" aria-label="Incus Data – home">
					<img src="{P('assets/img/brand/logo.png')}?v={ASSET_VERSION}" alt="Incus Data Programming Courses" width="{LOGO_SIZE[0]}" height="{LOGO_SIZE[1]}">
				</a>
				<nav class="main_nav" aria-label="Main menu">
					<ul class="nav_list">{desk}</ul>
				</nav>
				<div class="header_actions">
					<a href="{P('contact.html')}" class="btn_one header_cta">Get a quote</a>
				</div>
				<ul class="mobile_menu">{mob}</ul>
			</div>
		</header>
		<!-- END HEADER -->
		<main id="main">
{body}
		</main>
{footer_html(cur)}
{floating}

		<!-- Latest jQuery -->
		<script src="{P('assets/js/jquery-1.12.4.min.js')}"></script>
		<!-- Latest compiled and minified Bootstrap -->
		<script src="{P('assets/bootstrap/js/bootstrap.min.js')}"></script>
		<!-- modernizer JS -->
		<script src="{P('assets/js/modernizr-2.8.3.min.js')}"></script>
		<!-- jquery-simple-mobilemenu.min -->
		<script src="{P('assets/js/jquery-simple-mobilemenu.js')}"></script>
		<!-- owl-carousel min js  -->
		<script src="{P('assets/owlcarousel/js/owl.carousel.min.js')}"></script>
		<!-- magnific-popup js -->
		<script src="{P('assets/js/jquery.magnific-popup.min.js')}"></script>
		<!-- countTo js -->
		<script src="{P('assets/js/jquery.inview.min.js')}"></script>
		<!-- scrolltopcontrol js -->
		<script src="{P('assets/js/scrolltopcontrol.js')}"></script>
		<!-- scripts js -->
		<script src="{P('assets/js/scripts.js')}?v={ASSET_VERSION}"></script>
		<script src="{P('assets/js/incus.js')}?v={ASSET_VERSION}"></script>
	</body>
</html>
"""


def section_top(cur, title, crumbs, lead="", extra=""):
    """Compact page header: breadcrumb, title, optional one-line lead and an extra block (facts / buttons).
    crumbs: [(label, target or None)]"""
    parts = [f'<li><a href="{rel("index.html", cur)}">Home</a></li>']
    for label, target in crumbs:
        if target:
            parts.append(f'<li><a href="{rel(target, cur)}">{H.escape(label)}</a></li>')
        else:
            parts.append(f'<li><span aria-current="page">{H.escape(label)}</span></li>')
    lead_html = f'<p class="ph_lead">{lead}</p>' if lead else ""
    return f"""
		<!-- START PAGE HEADER -->
		<section class="page_head">
			<div class="container">
				<nav class="ph_crumbs" aria-label="Breadcrumb"><ol>{''.join(parts)}</ol></nav>
				<div class="ph_row">
					<div class="ph_main"><h1>{H.escape(title)}</h1>{lead_html}</div>
					{extra}
				</div>
			</div>
		</section>
		<!-- END PAGE HEADER -->
"""


def lead_from(desc, limit=170):
    """A one-sentence summary for the page header, from the page's meta description."""
    desc = H.unescape(desc or "").strip()
    if not desc or desc.endswith(":"):
        return ""
    m = re.match(r"(.+?[.!?])(\s|$)", desc)
    s_ = m.group(1) if m and len(m.group(1)) > 40 else desc
    if len(s_) > limit:
        s_ = s_[:limit].rsplit(" ", 1)[0] + "…"
    return H.escape(s_)


def slugify(t):
    return re.sub(r"[^a-z0-9]+", "-", BeautifulSoup(t, "lxml").get_text(" ").lower()).strip("-")[:60] or "section"


def section_links(cur):
    """The other pages in the same menu section as `cur` (e.g. all About pages)."""
    for item in SD.NAV:
        children = item[2] if len(item) > 2 else []
        if cur in {t for _, t in children} or cur == item[1]:
            return item[0], children
    return None, []


def page_aside(cur, content_html, show_help=True):
    """Sidebar for content pages: on-this-page links, section pages, and a help card."""
    soup = BeautifulSoup(content_html, "lxml")
    toc = []
    for d in soup.select("details.c_section[id], section.faq_group[id]"):
        h = d.find(["h2", "h3"])
        toc.append((d["id"], h.get_text(" ", strip=True) if h else d["id"]))
    cards = []
    if len(toc) >= 2:
        cards.append('<div class="aside_card toc_card"><h4>On this page</h4><ol>'
                     + "".join(f'<li><a href="#{i}">{H.escape(t)}</a></li>' for i, t in toc) + "</ol></div>")
    label, links = section_links(cur)
    if links:
        here = ' aria-current="page"'
        cards.append(f'<div class="aside_card"><h4>{H.escape(label)}</h4><ul class="aside_links">'
                     + "".join(f'<li><a href="{rel(t, cur)}"{here if t == cur else ""}>{H.escape(l)}</a></li>'
                               for l, t in links) + "</ul></div>")
    if show_help:
        c = SD.CONTACT
        cards.append(f"""<div class="aside_card help_card">
							<h4>Talk to a lecturer</h4>
							<p>Not sure which course fits? We'll help you choose.</p>
							<a class="btn_one w-100" href="{rel('contact.html', cur)}">Contact us</a>
							<div class="help_links">
								<a href="tel:{c['office_tel']}"><i class="ti-mobile" aria-hidden="true"></i> {c['office']}</a>
								<a href="{c['whatsapp_link']}" target="_blank" rel="noopener"><i class="fa-brands fa-whatsapp" aria-hidden="true"></i> WhatsApp</a>
							</div>
						</div>""")
    return f'<aside class="page_aside">{"".join(cards)}</aside>'



def cta_band(cur, heading="Not sure which course is right for you?",
             text_="Talk to one of our lecturers. We'll help you choose the right course for your experience and goals."):
    return f"""
		<!-- START CTA -->
		<section class="incus_cta">
			<div class="container">
				<div class="row align-items-center">
					<div class="col-lg-8 col-sm-12"><h2>{heading}</h2><p>{text_}</p></div>
					<div class="col-lg-4 col-sm-12 text-lg-end">
						<a class="btn_one btn_light" href="{rel('contact.html', cur)}">Contact us <i class="ti-arrow-top-right"></i></a>
						<a class="btn_one btn_outline" href="{rel('schedule.html', cur)}">See schedule</a>
					</div>
				</div>
			</div>
		</section>
		<!-- END CTA -->
"""


def emit(path, html, lastmod=None, sitemap=True):
    # template's wow.js reveal (big 1s slides) is replaced by incus.js's subtle reveal
    html = re.sub(r' wow fadeIn\w*| data-wow-[a-z]+="[^"]*"', "", html)
    OUT[path] = html
    if sitemap:
        SITEMAP.append((path, (lastmod or datetime.now().isoformat())[:10]))


# --------------------------------------------------------------------------- components
def stars(n=5):
    return "".join('<i class="fa fa-star"></i>' for _ in range(n))


def testimonial_cards(items, cur, cols="col-lg-4 col-sm-6 col-xs-12", with_filter=False):
    out = []
    for t in items:
        data = f' data-courses="{H.escape("|".join(t.get("courses", [])), quote=True)}"' if with_filter else ""
        bio = H.escape(t["bio"])
        out.append(f"""<div class="{cols} testi_col"{data}>
							<div class="incus_testi">
								<div class="testimonial_content">{stars(t.get('rating', 5))}<p>{H.escape(t['text'])}</p></div>
								<div class="testi_pic_title"><h4>{H.escape(t['name'])}</h4><p>{bio}</p></div>
							</div>
						</div>""")
    return "\n".join(out)


def course_card(key, C, cur, cols="col-lg-4 col-sm-6 col-xs-12"):
    c = C["courses"][key]
    # the rating line is always present (empty when there are no reviews) so card contents line up
    rating = '<div class="course_rating is_empty" aria-hidden="true">&nbsp;</div>'
    if c["reviews"]:
        rating = f'<div class="course_rating">{stars(5)} <span>{len(c["reviews"])} reviews</span></div>'
    price = f'R{c["price"]} <small>excl. VAT</small>' if c["price"] else "Price on request"
    days = f'<p><span class="ti-alarm-clock"> </span> {H.escape(c["days"])}</p>' if c["days"] else ""
    avail = "Virtual classroom" if not c["on_request"] else "Available on request"
    return f"""<div class="{cols}">
						<div class="single_course">
							<div class="single_c_img course_thumb thumb-{c['cat_slug']}" aria-hidden="true">
								<b>{H.escape(c['badge'])}</b>
								<span>{H.escape(c['cat_name'])}</span>
							</div>
							{rating}
							<h4><a class="card_link" href="{rel(c['out'], cur)}">{H.escape(c['short_title'])}</a></h4>
							{days}
							<p><span class="ti-desktop"> </span> {avail}</p>
							<div class="price">{price}</div>
						</div>
					</div>"""


def blog_card(p, cur, cols="col-lg-4 col-sm-6 col-xs-12"):
    img = (f'<img src="{rel(p["image"], cur)}" class="img-fluid" alt="{H.escape(p["image_alt"], quote=True)}" loading="lazy" />'
           if p["image"] else '<div class="blog_thumb_fallback"><span>Coding Matters</span></div>')
    cat = p["cats"][0] if p["cats"] else None
    cat_html = f' | <a href="{rel(cat["out"], cur)}">{H.escape(cat["name"])}</a>' if cat else ""
    return f"""<div class="{cols} wow fadeInUp" data-wow-duration="1s" data-wow-delay="0.1s" data-wow-offset="0">
						<div class="single_blog">
							<a href="{rel(p['out'], cur)}">{img}</a>
							<div class="content_box">
								<span>{p['date_h']}{cat_html}</span>
								<h2><a href="{rel(p['out'], cur)}">{H.escape(p['title'])}</a></h2>
								<a class="btn_one" href="{rel(p['out'], cur)}">Read More <i class="ti-arrow-top-right"></i></a>
							</div>
						</div>
					</div>"""


def pagination(cur, page, pages, base_first, base_n):
    if pages <= 1:
        return ""
    def u(n):
        return rel(base_first if n == 1 else base_n.format(n=n), cur)
    items = []
    if page > 1:
        items.append(f'<li class="page-item"><a class="page-link" href="{u(page-1)}">&laquo; Newer</a></li>')
    window = sorted({1, pages, *range(max(1, page - 2), min(pages, page + 2) + 1)})
    last = 0
    for n in window:
        if n - last > 1:
            items.append('<li class="page-item disabled"><span class="page-link">&hellip;</span></li>')
        cls = " active" if n == page else ""
        items.append(f'<li class="page-item{cls}"><a class="page-link" href="{u(n)}">{n}</a></li>')
        last = n
    if page < pages:
        items.append(f'<li class="page-item"><a class="page-link" href="{u(page+1)}">Older &raquo;</a></li>')
    return f'<nav class="incus_pagination" aria-label="Blog pages"><ul class="pagination justify-content-center">{"".join(items)}</ul></nav>'


# --------------------------------------------------------------------------- builders
def build_catalogue():
    pages = load_json(API / "pages.json")
    by_key = {page_key(p["link"]): p for p in pages}
    sched = load_schedule()
    cats = load_course_catalogue()
    allt = load_testimonials()
    C = {"cats": OrderedDict(), "courses": OrderedDict(), "testimonials": allt}
    # course detail pages that the course list doesn't link to (retired / rarely run courses):
    # rendered with the course layout and filed under "courses on request", but not shown in grids
    listed = {k for cat in cats.values() for k in cat["courses"]}
    unlisted = [k for k in by_key if k.startswith("courses/") and k not in listed and k not in cats
                and k not in ("courses/custom-courses", "courses/courses-on-request")]
    for ckey, cat in cats.items():
        slug = ckey.split("/")[-1]
        C["cats"][ckey] = {"name": SD.CATEGORY_NAMES.get(slug, cat["name"]), "slug": slug,
                           "badge": SD.CATEGORY_BADGES.get(slug, cat["name"]), "courses": cat["courses"],
                           "out": route_for_path(ckey)}
        extra = unlisted if slug == "courses-on-request" else []
        for k in cat["courses"] + extra:
            if k not in by_key:
                continue
            meta, raw = ref_page(k)
            details = text(clean(main_html(raw), "x.html"))
            m_price = re.search(r"Price:\s*R\s?([\d,]+)", details)
            m_days = re.search(r"Duration:\s*([\w\s]+?days?)\b", details, re.I)
            s = sched.get(k, {})
            title = H.unescape(by_key[k]["title"]["rendered"])
            short = re.sub(r"\s+Course$", "", title)
            C["courses"][k] = {
                "key": k, "title": title, "short_title": short, "out": route_for_path(k),
                "cat_key": ckey, "cat_name": C["cats"][ckey]["name"], "cat_slug": slug,
                "badge": SD.COURSE_BADGES.get(k.split("/")[-1], C["cats"][ckey]["badge"]),
                "price": (s.get("price") or (m_price.group(1) if m_price else "")).replace("R", ""),
                "days": s.get("days") or (m_days.group(1) if m_days else ""),
                "on_request": slug == "courses-on-request" or "On request" in str(s) or k not in sched,
                "reviews": course_testimonials(raw), "meta": meta, "raw": raw}
    return C


def build_course_page(k, C):
    c = C["courses"][k]
    cur = c["out"]
    meta = c["meta"]
    body = clean(main_html(c["raw"]), cur)
    secs = split_sections(body)
    about, overview, contents, booking, details, outline, other = "", [], "", "", "", "", []
    review_note = ""
    for title, h in secs:
        tl = title.lower()
        if not title:
            about += h
        elif tl.startswith("about") or tl in ("important!", "no longer available"):
            about += f"<h3>{H.escape(title)}</h3>{h}" if not tl.startswith("about") else h
        elif "review" in tl or "what others say" in tl:
            continue
        elif "feedback" in tl:
            # "Delegate feedback": the reviews live in their own tab, so its note goes there
            review_note = re.sub(r"<p>[^<]*feedback from delegates[^<]*</p>", "", h, flags=re.I).strip()
        elif "content" in tl:
            contents = h
        elif "booking" in tl or "how to book" in tl:
            booking = h
        elif "course details" in tl or "price and duration" in tl:
            details = h
        elif "outline" in tl:
            outline = h
        else:
            overview.append(f'<details class="c_section" open><summary><h3>{H.escape(title)}</h3></summary>'
                            f'<div class="c_body">{h}</div></details>')
    pdf = re.search(r'href="([^"]+\.pdf)"', outline)
    # the page header + booking card already offer "get a quote": drop the duplicate in-text button
    about = re.sub(r'<p>(?:\s|<br\s*/?>)*<a[^>]*>\s*Get a quote[^<]*</a>(?:\s|<br\s*/?>)*</p>', "", about, flags=re.I)
    first_sentence = re.match(r"\s*<p>(.*?[.!?])(\s|</p>)", about, re.S)
    course_lead = BeautifulSoup(first_sentence.group(1), "lxml").get_text() if first_sentence else ""
    cat = C["cats"][c["cat_key"]]
    related = [x for x in cat["courses"] if x != k and x in C["courses"]][:3]
    rel_html = "".join(f"""<div class="single_rc">
								<div class="rc_img course_thumb_sm thumb-{C['courses'][r]['cat_slug']}"><b>{H.escape(C['courses'][r]['badge'])}</b></div>
								<h4><a href="{rel(C['courses'][r]['out'], cur)}">{H.escape(C['courses'][r]['short_title'])}</a></h4>
								<span>{('R' + C['courses'][r]['price']) if C['courses'][r]['price'] else 'On request'}</span>
							</div>""" for r in related)
    cat_list = "".join(f'<li><a href="{rel(v["out"], cur)}">{H.escape(v["name"])} <sup>{len(v["courses"])}</sup></a></li>'
                       for kk, v in C["cats"].items())
    reviews = c["reviews"]
    rev_html = ((f'<div class="review_note">{review_note}</div>' if review_note else "") + f'<div class="row">{testimonial_cards(reviews, cur, cols="col-lg-6 col-sm-12")}</div>'
                if reviews else "")   # no reviews for this course: the Reviews tab is left out
    contents = collapsible(contents, level="h3", min_sections=2, cls="c_module")
    tabs = [("overview", "Overview", about + "".join(overview)), ("curriculum", "Course contents", contents),
            ("booking", "Booking", details + booking), ("reviews", f"Reviews ({len(reviews)})", rev_html)]
    tabs = [t for t in tabs if t[2].strip()]
    tab_nav = "".join(f'<li class="nav-item"><a href="#{i}" class="nav-link{" active" if n == 0 else ""}" data-bs-toggle="tab">{l}</a></li>'
                      for n, (i, l, _) in enumerate(tabs))
    tab_body = "".join(f'<div class="tab-pane fade{" show active" if n == 0 else ""}" id="{i}"><div class="overview incus-content">{h}</div></div>'
                       for n, (i, l, h) in enumerate(tabs))
    price = f'R{c["price"]} <small>excl. VAT, per delegate</small>' if c["price"] else "Price on request"
    feats = []
    if c["days"]:
        feats.append(f'<li><i class="fa fa-calendar"></i> Duration <b>{H.escape(c["days"])}</b></li>')
    feats += [f'<li><i class="fa fa-desktop"></i> Delivery <b>{"Virtual classroom" if not c["on_request"] else "On request"}</b></li>',
              '<li><i class="fa fa-book"></i> Course material <b>Electronic</b></li>',
              '<li><i class="fa fa-trophy"></i> Certificate <b>Attendance (PDF)</b></li>']
    if reviews:
        feats.append(f'<li><i class="fa fa-star"></i> Delegate reviews <b>{len(reviews)}</b></li>')
    outline_btn = (f'<a class="btn_one btn_outline w-100 mt-2" href="{pdf.group(1)}" target="_blank" rel="noopener"><i class="ti-download"></i> Download course outline (PDF)</a>'
                   if pdf else "")
    facts = []
    if c["days"]:
        facts.append(f'<li><i class="ti-time" aria-hidden="true"></i>{H.escape(c["days"])}</li>')
    facts.append(f'<li><i class="ti-desktop" aria-hidden="true"></i>{"Live virtual classroom" if not c["on_request"] else "On request for groups"}</li>')
    if c["price"]:
        facts.append(f'<li><i class="ti-tag" aria-hidden="true"></i>R{c["price"]} <small>excl. VAT</small></li>')
    if reviews:
        facts.append(f'<li><i class="fa fa-star" aria-hidden="true"></i>{len(reviews)} delegate reviews</li>')
    head_extra = f'<ul class="ph_facts">{"".join(facts)}</ul>'
    # booking opens the contact form with the course already filled in (not a blank email)
    book = rel("contact.html", cur) + "?book=" + quote(c["short_title"]) + "#contact"
    body_html = section_top(cur, c["title"], [("Courses", "courses.html"), (cat["name"], cat["out"]), (c["short_title"], None)],
                            extra=head_extra) + f"""
		<!-- START COURSE -->
		<section class="course_body">
			<div class="container">
				<div class="row">
					<div class="col-lg-8 col-sm-12 col-xs-12">
						<div class="course-details-content">
							<ul class="nav nav-tabs" role="tablist">{tab_nav}</ul>
							<div class="tab-content">{tab_body}</div>
						</div>
						{f'<div class="related_block"><h4>More {H.escape(cat["name"])} courses</h4><div class="related_grid">{rel_html}</div></div>' if rel_html else ''}
					</div><!--- END COL -->
					<div class="col-lg-4 col-sm-12 col-xs-12">
						<div class="book_card">
							<div class="bc_price">{price}</div>
							<ul class="bc_feats">{''.join(feats)}</ul>
							<div class="bc_actions">
								<a class="btn_one w-100" href="{book}">Book this course</a>
								<a class="btn_one btn_outline w-100" href="{rel('contact.html', cur)}">Get a quote or more info</a>
							</div>
							<div class="bc_links">
								{f'<a href="{pdf.group(1)}" target="_blank" rel="noopener"><i class="ti-download" aria-hidden="true"></i> Course outline (PDF)</a>' if pdf else ''}
								<a href="{rel('schedule.html', cur)}"><i class="ti-calendar" aria-hidden="true"></i> Upcoming dates</a>
							</div>
						</div>
					</div><!--- END COL -->
				</div><!-- END ROW -->
			</div><!-- END CONTAINER -->
		</section>
		<!-- END COURSE -->
"""
    bar = (f'<div class="mobile_book_bar"><div><b>{("R" + c["price"]) if c["price"] else "On request"}</b>'
           f'<small>{H.escape(c["days"]) + " · excl. VAT" if c["price"] else "Contact us for a quote"}</small></div>'
           f'<a class="btn_one" href="{book}">Book now</a></div>')
    emit(cur, layout(cur, meta.get("seo_title") or c["title"], body_html, meta.get("meta", {}).get("description", ""),
                     canonical_path=k, body_class="has_book_bar", mobile_bar=bar), meta.get("modified"))


def course_grid(keys, C, cur, swipe=False, cols="col-lg-4 col-sm-6 col-xs-12"):
    """swipe=True: becomes a horizontal swipe row on phones (homepage); otherwise a compact list on phones."""
    cls = "row m_swipe" if swipe else "row course_list"
    return f'<div class="{cls}">' + "".join(course_card(k, C, cur, cols=cols) for k in keys if k in C["courses"]) + "</div>"


def build_courses_index(C):
    cur = "courses.html"
    meta, raw = ref_page("courses")
    blocks = []
    for ck, cat in C["cats"].items():
        n = len([k for k in cat["courses"] if k in C["courses"]])
        note = ('<p class="cat_note">Not on the public schedule – we present these for groups. '
                f'<a href="{rel("courses/courses-on-request.html", cur)}">How it works</a></p>'
                if cat["slug"] == "courses-on-request" else "")
        blocks.append(f"""
					<div class="course_cat_block" id="{cat['slug']}">
						<div class="cat_head">
							<h2>{H.escape(cat['name'])} <span class="cat_count">{n} courses</span></h2>
							{'' if cat['slug'] == 'courses-on-request' else f'<a class="cat_more" href="{rel(cat["out"], cur)}">About {H.escape(cat["name"])} <i class="ti-arrow-right" aria-hidden="true"></i></a>'}
						</div>
						{note}
						{course_grid(cat['courses'], C, cur, cols="col-xl-4 col-md-6 col-sm-12")}
					</div>""")
    side = "".join(f'<li><a href="#{v["slug"]}">{H.escape(v["name"])} <span>{len([k for k in v["courses"] if k in C["courses"]])}</span></a></li>'
                   for v in C["cats"].values())
    pdf = rel("assets/pdf/courselist.pdf", cur) if (SITE / "assets/pdf/courselist.pdf").exists() or (PDFS / "courselist.pdf").exists() else ""
    if pdf:
        copy_pdf("/pdf/courselist.pdf")
    head_extra = (f'<div class="ph_actions">'
                  + (f'<a class="btn_one btn_outline" href="{pdf}" target="_blank" rel="noopener"><i class="ti-download" aria-hidden="true"></i> Course list (PDF)</a>' if pdf else '')
                  + f'<a class="btn_one" href="{rel("courses/custom-courses.html", cur)}">Custom courses</a></div>')
    body = section_top(cur, "Programming courses", [("Courses", None)],
                       lead="Live, virtual instructor-led courses – designed and presented by our own full-time lecturers.",
                       extra=head_extra) + f"""
		<section class="courses_body">
			<div class="container">
				<div class="row">
					<div class="col-lg-3">
						<nav class="cat_side" aria-label="Course categories">
							<h4>Categories</h4>
							<ul>{side}</ul>
						</nav>
					</div>
					<div class="col-lg-9">{''.join(blocks)}
					</div>
				</div>
			</div>
		</section>
""" + cta_band(cur)
    emit(cur, layout(cur, meta.get("seo_title", "Courses"), body, meta.get("meta", {}).get("description", "")), meta.get("modified"))


FAQ_ICONS = {"choos": "ti-direction-alt", "virtual": "ti-desktop", "train": "ti-blackboard", "book": "ti-calendar",
             "pric": "ti-money", "pay": "ti-money", "cert": "ti-medall", "exam": "ti-medall", "material": "ti-book"}


def faq_groups(content, lead):
    """FAQ page: each "FAQ: topic" heading + its questions becomes one titled group (with an id for the sidebar)."""
    soup = BeautifulSoup(content, "lxml")
    root = soup.body or soup
    first = root.find("p")
    if first and first.find_previous_sibling("h2") is None:
        lead = H.escape(first.get_text(" ", strip=True))
        first.decompose()
    out, cur_h, buf = [], None, []
    def flush():
        if cur_h is None:
            out.extend(buf)
            return
        t = re.sub(r"^\s*FAQ\s*[:–-]\s*", "", cur_h, flags=re.I).strip()
        n = sum(x.count('class="accordion-item"') for x in buf)
        icon = next((v for k, v in FAQ_ICONS.items() if k in t.lower()), "ti-help-alt")
        out.append(f'<section class="faq_group" id="{slugify(t)}"><div class="faq_head"><i class="{icon}" aria-hidden="true"></i>'
                   f'<h2>{H.escape(t)}</h2><span class="faq_n">{n} question{"s" if n != 1 else ""}</span></div>{"".join(buf)}</section>')
    for c in list(root.contents):
        if isinstance(c, Tag) and c.name == "h2" and not c.get("class"):
            flush()
            cur_h, buf = c.get_text(" ", strip=True), []
        else:
            buf.append(str(c))
    flush()
    return "".join(out), lead


def generic_page(key, C, title=None, crumbs=None, extra_after="", wide=False, transform=None, before=""):
    meta, raw = ref_page(key)
    cur = route_for_path(key)
    title = title or meta["title"]
    content = clean(main_html(raw), cur, keep_testimonial_marker=True)
    if transform:
        content = transform(content, cur)
    content = content.replace("<testimonials></testimonials>", "")
    lead = lead_from(meta.get("meta", {}).get("description", ""))
    if key == "faq":
        content, lead = faq_groups(content, lead)
    elif key != "schedule":
        content = collapsible(content, min_sections=2)
    if crumbs is None:
        crumbs = []
        parts = key.split("/")
        for i in range(1, len(parts)):
            pk = "/".join(parts[:i])
            pm = PAGES_DIR / pk / "meta.json"
            if pm.exists() and pk not in SKIP_PAGES:
                crumbs.append((load_json(pm)["title"], route_for_path(pk)))
        crumbs.append((title, None))
    body = section_top(cur, title, crumbs, lead=lead) + f"""
		{before}
		<section class="incus_page page_body">
			<div class="container">
				<div class="row">
					<div class="col-lg-8 col-sm-12">
						<div class="incus-content">
{content}
						</div>
					</div>
					<div class="col-lg-4 col-sm-12">{page_aside(cur, content)}</div>
				</div>
				{extra_after}
			</div>
		</section>
"""
    emit(cur, layout(cur, meta.get("seo_title") or title, body, meta.get("meta", {}).get("description", "")),
         meta.get("modified"))


GALLERY_GROUPS = [  # photo file numbers on the live site: 0x/1x venue, 2x classroom, 3x virtual, 5x fun
    ("venue", "Venue & garden", "ti-home", ("0", "1")),
    ("classroom", "Classrooms", "ti-blackboard", ("2",)),
    ("virtual", "Virtual set-up", "ti-video-camera", ("3",)),
    ("fun", "Behind the scenes", "ti-face-smile", ("4", "5", "6", "7", "8", "9")),
]


def build_gallery(C):
    """Photo gallery: the venue story as two short cards, then every photo in a filterable grid with a lightbox."""
    key = "about/photo-gallery-venue"
    meta, raw = ref_page(key)
    cur = route_for_path(key)
    soup = BeautifulSoup(clean(main_html(raw), cur), "lxml")
    root = soup.body or soup
    intro, story, photos, sec, pre_gallery = [], {}, [], None, ""
    for el in root.find_all(["h2", "p", "figure"], recursive=True):
        if el.name == "h2":
            sec = el.get_text(" ", strip=True)
        elif el.name == "figure":
            img, cap = el.find("img"), el.find("figcaption")
            if img:
                photos.append((img.get("src"), img.get("alt", ""), cap.get_text(" ", strip=True) if cap else ""))
        elif el.find_parent("figure") is None:
            if sec is None:
                intro.append(str(el))
            elif "gallery" in sec.lower():
                pre_gallery = el.get_text(" ", strip=True)
            else:
                story.setdefault(sec, []).append(str(el))
    lead = H.escape(BeautifulSoup(intro[0], "lxml").get_text(" ", strip=True)) if intro else lead_from(meta.get("meta", {}).get("description", ""))
    icons = ["ti-home", "ti-video-camera"]
    cards = "".join(f"""
						<article class="gal_story_card">
							<i class="{icons[i % 2]}" aria-hidden="true"></i>
							<h2>{H.escape((lambda x: x[:1].upper() + x[1:])(re.sub(r'^Our training venue\s*[–-]\s*', '', t)))}</h2>
							{''.join(ps)}
						</article>""" for i, (t, ps) in enumerate(story.items()))
    def group(src):
        n = re.search(r"/(\d)\d?-[^/]*$", src or "")
        d = n.group(1) if n else "0"
        return next((g for g, _, _, pre in GALLERY_GROUPS if d in pre), "venue")
    counts = Counter(group(s) for s, _, _ in photos)
    chips = f'<button type="button" class="gal_chip is_on" data-g="all">All photos <span>{len(photos)}</span></button>' + "".join(
        f'<button type="button" class="gal_chip" data-g="{g}"><i class="{ic}" aria-hidden="true"></i> {lab} <span>{counts[g]}</span></button>'
        for g, lab, ic, _ in GALLERY_GROUPS if counts[g])
    tiles = "".join(f"""
						<figure class="gal_item" data-g="{group(s)}"><a href="{s}" title="{H.escape(cap)}">
							<img src="{s}" alt="{H.escape(alt or cap)}" loading="lazy" width="1024" height="768">
						</a><figcaption>{H.escape(cap)}</figcaption></figure>""" for s, alt, cap in photos)
    second = "".join(intro[1:])
    body = section_top(cur, meta["title"], [("About Incus Data", "about.html"), ("Gallery", None)], lead=lead) + f"""
		<section class="incus_page page_body gallery_page">
			<div class="container">
				<div class="gal_head" id="photos">
					<div><h2>Photo gallery</h2><p>{H.escape(pre_gallery)} {BeautifulSoup(second, 'lxml').get_text(' ', strip=True) if second else ''}</p></div>
				</div>
				<div class="gal_chips" role="group" aria-label="Filter photos">{chips}</div>
				<div class="gal_grid">{tiles}
				</div>
				<div class="gal_story_wrap"><h2>The story of our venue</h2><div class="gal_story">{cards}
				</div></div>
			</div>
		</section>
"""
    emit(cur, layout(cur, meta.get("seo_title") or meta["title"], body, meta.get("meta", {}).get("description", "")),
         meta.get("modified"))


def build_people(C):
    key = "about/people"
    meta, raw = ref_page(key)
    cur = route_for_path(key)
    # html.parser keeps the live site's invalid <p><p>bio</p></p> nesting intact (lxml drops the bio)
    full = BeautifulSoup(raw, "html.parser")
    s = full.find(attrs={"data-elementor-type": "wp-page"}) or full
    people = []
    for box in s.select(".elementor-image-box-wrapper"):
        h3 = box.find("h3")
        img = box.find("img")
        desc = box.select_one(".elementor-image-box-description")
        if not h3:
            continue
        parts = [x.strip() for x in h3.get_text("|").split("|") if x.strip()]
        people.append({"name": parts[0], "role": " ".join(parts[1:]),
                       "img": link_for(img.get("src"), cur) if img else "",
                       "bio": clean(desc.decode_contents(), cur, drop_first_h1=False) if desc else ""})
    if not all(p["bio"] for p in people):
        WARN["people page: a lecturer bio is empty"] += 1
    SD.PEOPLE[:] = people
    intro = clean(main_html(raw), cur)
    intro = intro.split("<h3")[0]
    # the live page repeats the first lecturer's photo above the profiles; keep only the text
    intro = re.sub(r"<figure>.*?</figure>|<img[^>]*>", "", intro, flags=re.S).strip()
    cards = "".join(f"""
					<article class="person_card" id="{slugify(p['name'])}">
						<img src="{p['img']}" class="person_img" alt="{H.escape(p['name'])}" loading="lazy" width="132" height="132">
						<div class="person_body">
							<h2>{H.escape(p['name'])}</h2>
							<span class="people_role">{H.escape(p['role'])}</span>
							<div class="person_bio">{p['bio']}</div>
						</div>
					</article>""" for p in people)
    jump = "".join(f'<li><a href="#{slugify(p["name"])}">{H.escape(p["name"])}</a></li>' for p in people)
    body = section_top(cur, "Our People", [("About", "about.html"), ("Our People", None)],
                       lead="Every lecturer is a full-time Incus Data developer and trainer, not a contractor.") + f"""
		<section class="incus_page page_body people_page">
			<div class="container">
				<div class="row g-4 g-xl-5">
					<div class="col-lg-8 order-2 order-lg-1">{cards}
					</div>
					<aside class="col-lg-4 order-1 order-lg-2">
						<div class="page_aside">
							<div class="aside_card people_intro"><h4>Why it matters</h4><div class="incus-content">{intro}</div></div>
							<div class="aside_card d-none d-lg-block"><h4>Meet the team</h4><ul class="aside_links">{jump}</ul></div>
						</div>
					</aside>
				</div>
			</div>
		</section>
""" + cta_band(cur)
    emit(cur, layout(cur, meta.get("seo_title"), body, meta.get("meta", {}).get("description", "")), meta.get("modified"))


def build_testimonials_page(C):
    key = "resources/testimonials"
    meta, raw = ref_page(key)
    cur = route_for_path(key)
    intro = clean(main_html(raw), cur)
    courses = sorted({x for t in C["testimonials"] for x in t["courses"]})
    opts = "".join(f'<option value="{H.escape(x, quote=True)}">{H.escape(x)}</option>' for x in courses)
    body = section_top(cur, meta["title"], [("Resources", None), ("Testimonials", None)], lead=H.escape(re.sub(r"\s+", " ", BeautifulSoup(intro, "lxml").get_text(" ")).strip())) + f"""
		<section class="incus_page page_body testi_page">
			<div class="container">
				<div class="testi_filter text-center">
					<label for="testi-filter">Show reviews for</label>
					<select id="testi-filter" class="form-select"><option value="">All courses ({len(C['testimonials'])} reviews)</option>{opts}</select>
				</div>
				<div class="row" id="testi-grid">{testimonial_cards(C['testimonials'], cur, with_filter=True)}</div>
			</div>
		</section>
""" + cta_band(cur)
    emit(cur, layout(cur, meta.get("seo_title"), body, meta.get("meta", {}).get("description", "")), meta.get("modified"))


def build_category_page(ck, C):
    cat = C["cats"][ck]
    before = (f'<section class="cat_courses"><div class="container"><div class="cat_head"><h2>{H.escape(cat["name"])} courses '
              f'<span class="cat_count">{len(cat["courses"])} courses</span></h2>'
              f'<a class="cat_more" href="{rel("schedule.html", cat["out"])}">See dates <i class="ti-arrow-right" aria-hidden="true"></i></a></div>'
              f'{course_grid(cat["courses"], C, cat["out"])}</div></section>')
    generic_page(ck, C, crumbs=[("Courses", "courses.html"), (cat["name"], None)], before=before)


def build_resources_hub(C):
    """The live /resources page is an empty parent page; make it a hub of its child pages."""
    cur = "resources.html"
    pages = load_json(API / "pages.json")
    res = next(p for p in pages if page_key(p["link"]) == "resources")
    kids = sorted((p for p in pages if p["parent"] == res["id"]), key=lambda p: (p.get("menu_order") or 0, p["title"]["rendered"]))
    info = {}
    for p in kids:
        k = page_key(p["link"])
        meta, _ = ref_page(k)
        d = re.sub(r"\s+", " ", meta.get("meta", {}).get("description", "")).strip()
        # whole sentences only (some WordPress excerpts stop mid-sentence)
        keep = ""
        for x in re.findall(r"[^.!?]+[.!?]", d):
            if len(keep) + len(x) > 140:
                break
            keep += x
        d = keep.strip() or (d[:130].rsplit(" ", 1)[0].rstrip(",;:") + "…")
        info[H.unescape(p["title"]["rendered"])] = (rel(route_for_path(k), cur), d)
    info["FAQ"] = (rel("faq.html", cur), "Which course should you choose? What can you expect from the training? Answers to common questions.")
    icon_for = {"road map": "ti-map-alt", "prerequisite": "ti-check-box", "price": "ti-money", "virtual": "ti-desktop",
                "certification": "ti-medall", "accreditation": "ti-shield", "review": "ti-comments", "faq": "ti-help-alt"}
    groups = [
        ("Plan your training", "Where to start, what you need to know first, and what it costs.",
         ["road map", "prerequisite", "price"]),
        ("How our training works", "Live virtual classes, certification and accreditation explained.",
         ["virtual", "certification", "accreditation"]),
        ("Still deciding?", "Hear from past delegates, or find a quick answer.",
         ["review", "faq"]),
    ]
    used, blocks = set(), []
    for gt, gd, keys in groups:
        items = []
        for kw in keys:
            t = next((t for t in info if kw in t.lower() and t not in used), None)
            if t:
                used.add(t)
                items.append(t)
        if gt.startswith("Still"):
            items += [t for t in info if t not in used]   # anything new lands here
            used.update(items)
        cards = "".join(f"""
							<a class="res_item" href="{info[t][0]}">
								<span class="res_icon {next((v for k2, v in icon_for.items() if k2 in t.lower()), 'ti-file')}" aria-hidden="true"></span>
								<span class="res_txt"><strong>{H.escape(t)}</strong><small>{H.escape(info[t][1])}</small></span>
								<i class="ti-arrow-right res_go" aria-hidden="true"></i>
							</a>""" for t in items)
        blocks.append(f"""
				<div class="res_group">
					<div class="res_group_head"><h2>{gt}</h2><p>{gd}</p></div>
					<div class="res_list">{cards}
					</div>
				</div>""")
    body = section_top(cur, "Resources", [("Resources", None)],
                       lead="Everything you need to plan your training: course prices, prerequisites, how virtual training works, certification, and what other delegates say.") + f"""
		<section class="incus_page page_body res_page">
			<div class="container">{''.join(blocks)}
			</div>
		</section>
""" + cta_band(cur)
    emit(cur, layout(cur, "Resources • Incus Data Programming Courses", body,
                     "Resources for planning your programming training: course prices, prerequisites, virtual training, certification and testimonials."))


def build_schedule(C):
    """Schedule: the table first, then the notes as three short cards."""
    key = "schedule"
    meta, raw = ref_page(key)
    cur = "schedule.html"
    content = clean(main_html(raw), cur)
    soup = BeautifulSoup(content, "lxml")
    table = soup.select_one(".table-responsive")
    if table:   # label every cell so phones can show each course as a card ("Jan 25-28")
        heads = [h.get_text(" ", strip=True) for h in table.select("thead th")]
        for tr in table.select("tbody tr"):
            if tr.find("th", attrs={"colspan": True}):
                tr["class"] = "s_cat"
                continue
            col = 1
            for td in tr.find_all("td"):
                span = int(td.get("colspan", 1))
                label = heads[col] if col < len(heads) else ""
                td["data-label"] = label
                kind = "s_days" if col == 1 else "s_price" if col == 2 else "s_date"
                td["class"] = [kind] + (["s_empty"] if not td.get_text(strip=True) else [])
                col += span
    table_html = str(table) if table else ""
    notes = {}
    for h in soup.find_all("h3"):
        body, sib = [], h.find_next_sibling()
        while sib is not None and sib.name not in ("h2", "h3"):
            body.append(str(sib))
            sib = sib.find_next_sibling()
        notes[h.get_text(" ", strip=True).lower()] = "".join(body)
    pick = lambda word: next((v for k, v in notes.items() if word in k), "")  # noqa: E731
    sub = f'mailto:{SD.CONTACT["email"]}?subject=Please%20send%20me%20monthly%20schedule%20updates'
    sched_pdf = copy_pdf("/pdf/schedule.pdf")
    head_extra = ('<div class="ph_actions">'
                  + (f'<a class="btn_one btn_outline" href="{rel(sched_pdf, cur)}" target="_blank" rel="noopener"><i class="ti-download" aria-hidden="true"></i> Schedule (PDF)</a>' if sched_pdf else "")
                  + f'<a class="btn_one" href="{sub}"><i class="ti-email" aria-hidden="true"></i> Get monthly updates</a></div>')
    cards = [("ti-check-box", "Ready to book?", pick("ready")), ("ti-info-alt", "Good to know", pick("extra")),
             ("ti-reload", "Why dates change", pick("why"))]
    cards_html = "".join(f'<div class="col-lg-4 col-md-6"><div class="info_card"><span class="{i}" aria-hidden="true"></span>'
                         f'<h3>{t}</h3><div class="incus-content">{b}</div></div></div>' for i, t, b in cards if b)
    body = section_top(cur, "Course schedule", [("Schedule", None)],
                       lead="Upcoming dates for our live virtual courses. Prices are per delegate and exclude VAT.",
                       extra=head_extra) + f"""
		<section class="schedule_body">
			<div class="container">
				<div class="incus-content schedule_table">{table_html}</div>
				<div class="row info_cards">{cards_html}</div>
			</div>
		</section>
""" + cta_band(cur)
    emit(cur, layout(cur, meta.get("seo_title") or "Course schedule", body, meta.get("meta", {}).get("description", "")),
         meta.get("modified"))


def schedule_transform(content, cur):
    """The schedule sign-up form is a WordPress plugin; offer an email sign-up instead."""
    signup = (f'<p><a class="btn_one" href="mailto:{SD.CONTACT["email"]}?subject=Please%20send%20me%20monthly%20schedule%20updates">'
              'Get schedule updates by email</a></p>')
    content = re.sub(r"(schedule updates\.</p>)", r"\1" + signup, content, count=1)
    content = content.replace('href="#">Subscribe</a>',
                              f'href="mailto:{SD.CONTACT["email"]}?subject=Please%20send%20me%20monthly%20schedule%20updates">Subscribe</a>')
    return content


def build_contact(C):
    key = "contact"
    meta, raw = ref_page(key)
    cur = "contact.html"
    c = SD.CONTACT
    body = section_top(cur, "Contact Us", [("Contact", None)], lead="Call, WhatsApp or email us. We want to hear from you, and we respond as soon as we get your enquiry.") + f"""
		<!-- CONTACT -->
		<section id="contact" class="contact_area contact_page">
			<div class="container">
				<div class="contact_quick">
					<a class="btn_one" href="tel:{c['office_tel']}"><i class="ti-mobile" aria-hidden="true"></i> Call us</a>
					<a class="btn_one wa" href="{c['whatsapp_link']}" target="_blank" rel="noopener"><i class="fa-brands fa-whatsapp" aria-hidden="true"></i> WhatsApp</a>
				</div>
				<div class="row g-4 g-xl-5">
					<div class="col-lg-7">
						<div class="contact form_card">
							<h2 class="contact_form_title">How can we help you?</h2>
							<p>Tell us about your training needs. Fill in a few details and we'll get right back to you.</p>
							<form class="form" name="enq" method="post" action="contact.php">
								<div class="row">
									<div class="form-group col-md-6"><label for="f-first">First name</label><input id="f-first" type="text" name="first_name" class="form-control" required="required"></div>
									<div class="form-group col-md-6"><label for="f-last">Last name</label><input id="f-last" type="text" name="last_name" class="form-control" required="required"></div>
									<div class="form-group col-md-6"><label for="f-email">Email</label><input id="f-email" type="email" name="email" class="form-control" required="required"></div>
									<div class="form-group col-md-6"><label for="f-cell">Cell</label><input id="f-cell" type="tel" name="cell" class="form-control"></div>
									<div class="form-group col-md-12"><label for="f-course">Course you're interested in (optional)</label><input id="f-course" type="text" name="course" class="form-control"></div>
									<div class="form-group col-md-12"><label for="f-msg">Questions / comments</label><textarea id="f-msg" rows="6" name="message" class="form-control" required="required"></textarea></div>
									<div class="hp_field" aria-hidden="true"><label for="f-web">Leave this empty</label><input id="f-web" type="text" name="website" tabindex="-1" autocomplete="off"></div>
									<div class="col-md-12 text-center"><button type="submit" value="Send message" name="submit" class="btn_one">Send message</button></div>
								</div>
							</form>
							<p class="form_privacy"><small>Our privacy policy ensures your data is safe: Incus Data does not sell or otherwise distribute email addresses.</small></p>
						</div>
					</div><!-- END COL -->
					<div class="col-lg-5">
						<div class="contact_details">
							<ul class="cd_list">
								<li><i class="ti-mobile" aria-hidden="true"></i><div><h3>Call</h3>
									<p>Office: <a href="tel:{c['office_tel']}">{c['office']}</a><br>Jacqui: <a href="tel:{c['cell_tel']}">{c['cell']}</a></p></div></li>
								<li><i class="fa-brands fa-whatsapp" aria-hidden="true"></i><div><h3>WhatsApp</h3>
									<p><a href="{c['whatsapp_link']}" target="_blank" rel="noopener">Message us on WhatsApp</a></p></div></li>
								<li><i class="ti-email" aria-hidden="true"></i><div><h3>Email</h3>
									<p><a href="mailto:{c['email']}">{c['email']}</a></p></div></li>
								<li><i class="ti-time" aria-hidden="true"></i><div><h3>Business hours</h3>
									<p>{'<br>'.join(c['hours'])}</p></div></li>
								<li><i class="ti-location-pin" aria-hidden="true"></i><div><h3>Address</h3>
									<p>{c['address']}<br><small>{c['address_note']}</small><br>{c['postal']}</p></div></li>
							</ul>
							<div class="map">
								<iframe src="https://maps.google.com/maps?q={c['map_query']}&amp;z=14&amp;output=embed" style="border:0;" allowfullscreen="" loading="lazy" title="Map: Incus Data, Raslouw, Centurion"></iframe>
							</div>
						</div>
					</div><!-- END COL -->
				</div><!-- END ROW -->
			</div><!-- END CONTAINER -->
		</section>
		<!-- END CONTACT -->
"""
    emit(cur, layout(cur, meta.get("seo_title"), body, meta.get("meta", {}).get("description", "")), meta.get("modified"))


def build_thank_you():
    meta, raw = ref_page("thank-you")
    cur = "thank-you.html"
    content = clean(main_html(raw), cur)
    # the live page hard-wraps sentences into separate <p>s: rejoin a <p> that stops mid-sentence with the next one
    soup = BeautifulSoup(content, "lxml")
    for p in soup.find_all("p"):
        nxt = p.find_next_sibling()
        while nxt is not None and nxt.name == "p" and not re.search(r"[.!?:)]\s*$", p.get_text()):
            p.append(" ")
            for c in list(nxt.contents):
                p.append(c)
            nxt.decompose()
            nxt = p.find_next_sibling()
    content = "".join(str(c) for c in (soup.body or soup).contents)
    body = section_top(cur, "Thank you", [("Thank you", None)]) + f"""
		<section class="section-padding incus_page">
			<div class="container"><div class="row justify-content-center"><div class="col-lg-8"><div class="incus-content text-center">{content}
			<p class="mt-4"><a class="btn_one" href="index.html">Back to home</a> <a class="btn_one btn_outline" href="courses.html">Browse courses</a></p></div></div></div></div>
		</section>
"""
    emit(cur, layout(cur, "Thank you • Incus Data", body), sitemap=False)


BASE_404_SCRIPT = '<script>(function(){var h=location.hostname,s=location.pathname.split("/")[1];var b=(/\\.github\\.io$/.test(h)&&s)?"/"+s+"/":"/";document.write(\'<base href="\'+b+\'">\');document.addEventListener("DOMContentLoaded",function(){var u=location.href.split("#")[0];document.querySelectorAll(\'a[href^="#"]\').forEach(function(a){a.href=u+a.getAttribute("href");});});})();</script>'


def build_404():
    cur = "404.html"
    body = section_top(cur, "Page Not Found", [("404", None)]) + """
	<section class="zero_area section-padding">
		<div class="container">
			<div class="row">
			  <div class="col-lg-12 col-sm-12 col-xs-12 text-center">
					<div class="error_page">
						<img src="assets/img/404.svg" class="img-fluid" alt="404 error" />
						<h2>Oops! We can't find that page</h2>
						<p>The page may have moved when we updated our website. Try the course list, or get in touch and we'll help you find what you need.</p>
						<div class="home_btn">
							<a href="index.html" class="btn_one">Back to Home</a>
							<a href="courses.html" class="btn_one btn_outline">Browse courses</a>
						</div>
					</div>
			  </div>
			</div>
		</div>
	</section>
"""
    # 404 is served from any URL depth: links stay root-relative and a <base> is set at
    # runtime ("/<repo>/" on GitHub Pages project sites, "/" everywhere else).
    html = layout(cur, "Page not found • Incus Data", body)
    html = html.replace('<meta charset="utf-8">', '<meta charset="utf-8">\n\t\t' + BASE_404_SCRIPT, 1)
    emit(cur, html, sitemap=False)


# ---------------- blog
def build_blog(C):
    posts = load_json(API / "posts.json")
    media = {m["id"]: m for m in load_json(API / "media.json")}
    cats = {c["id"]: c for c in load_json(API / "categories.json")}
    tags = {t["id"]: t for t in load_json(API / "tags.json")}
    for c in cats.values():
        c["out"] = f"blog/category/{c['slug']}.html"
        c["name"] = H.unescape(c["name"])
    P = []
    for p in sorted(posts, key=lambda x: x["date"], reverse=True):
        fm = media.get(p.get("featured_media"))
        img = copy_upload(fm["source_url"]) if fm else None
        d = datetime.fromisoformat(p["date"])
        P.append({"id": p["id"], "slug": p["slug"], "title": H.unescape(p["title"]["rendered"]), "date": p["date"],
                  "modified": p["modified"], "date_h": d.strftime("%d %b %Y"), "image": img,
                  "image_alt": (fm.get("alt_text") or H.unescape(p["title"]["rendered"])) if fm else "",
                  "cats": [cats[c] for c in p["categories"] if c in cats and cats[c]["count"]],
                  "tags": [tags[t] for t in p.get("tags", []) if t in tags],
                  "content": p["content"]["rendered"],
                  "excerpt": BeautifulSoup(p["excerpt"]["rendered"], "lxml").get_text(" ", strip=True),
                  "out": f"blog/{p['slug']}.html"})
    for p in P:
        KNOWN_ROUTES.add(p["out"])
    C["posts"] = P
    tag_count = Counter(t["name"] for p in P for t in p["tags"])
    used_cats = [c for c in cats.values() if c["count"]]

    def sidebar(cur, current_id=None):
        recent = "".join(f"""<div class="single_popular">
								<a href="{rel(p['out'], cur)}">{f'<img src="{rel(p["image"], cur)}" alt="" loading="lazy" />' if p['image'] else ''}</a>
								<h5><a href="{rel(p['out'], cur)}">{H.escape(p['title'])}</a></h5>
							</div>""" for p in [x for x in P if x["id"] != current_id][:5])
        catl = "".join(f'<li><a href="{rel(c["out"], cur)}"><span class="cw_name">{H.escape(c["name"])}</span> <span class="cw_n">{c["count"]}</span></a></li>' for c in used_cats)
        tagl = "".join(f"<span>{H.escape(H.unescape(n))}</span>" for n, _ in tag_count.most_common(14))
        return f"""
						<div class="sidebar-post">
							<div class="newsletter-form">
								<h4>Coding Matters</h4>
								<p>Weekly tips and thoughts on programming, training and technology from the Incus Data team.</p>
								<a class="btn_one" href="{rel('contact.html', cur)}">Ask about a course</a>
							</div>
						</div>
						<div class="sidebar-post">
							<div class="sidebar_title"><h4>Recent posts</h4></div>
							{recent}
						</div>
						<div class="sidebar-post">
							<div class="sidebar_title"><h4>Categories</h4></div>
							<div class="single_category"><ul>{catl}</ul></div>
						</div>
						<div class="sidebar-post">
							<div class="tag"><div class="sidebar_title"><h4>Popular topics</h4></div>{tagl}</div>
						</div>
						<div class="sidebar-post">
							<div class="sidebar_title"><h4>Follow us</h4></div>
							<div class="single_social"><ul>
								<li><div class="social_item b_facebook"><a href="{SD.CONTACT['facebook']}" target="_blank" rel="noopener"><i class="fa fa-facebook"></i><span class="item-list">Facebook</span></a></div></li>
								<li><div class="social_item b_twitter"><a href="{SD.CONTACT['linkedin']}" target="_blank" rel="noopener"><i class="fa fa-linkedin"></i><span class="item-list">LinkedIn</span></a></div></li>
							</ul></div>
						</div>"""

    # listing pages
    def listing(items, cur_first, base_n, title, crumbs, seo_title, desc, lead="", active=None):
        pages = max(1, -(-len(items) // POSTS_PER_PAGE))
        for n in range(1, pages + 1):
            cur = cur_first if n == 1 else base_n.format(n=n)
            chunk = items[(n - 1) * POSTS_PER_PAGE: n * POSTS_PER_PAGE]
            ptitle = title if n == 1 else f"{title} – page {n}"
            chips = (f'<a class="blog_chip{" is_on" if active is None else ""}" href="{rel("blog.html", cur)}">All posts</a>'
                     + "".join(f'<a class="blog_chip{" is_on" if active == c["slug"] else ""}" href="{rel(c["out"], cur)}">'
                               f'{H.escape(c["name"])} <span>{c["count"]}</span></a>' for c in used_cats))
            body = section_top(cur, ptitle, crumbs, lead=lead if n == 1 else "",
                               extra=f'<nav class="blog_chips" aria-label="Blog categories">{chips}</nav>') + f"""
		<section id="blog" class="blog_area section-padding">
			<div class="container">
				<div class="row">{''.join(blog_card(p, cur) for p in chunk)}</div>
				{pagination(cur, n, pages, cur_first, base_n)}
			</div>
		</section>
"""
            emit(cur, layout(cur, seo_title if n == 1 else f"{seo_title} – page {n}", body, desc))

    bmeta, _ = ref_page("blog")
    listing(P, "blog.html", "blog/page/{n}.html", "Coding Matters Blog", [("Blog", None)],
            bmeta.get("seo_title") or "Blog • Incus Data", bmeta.get("meta", {}).get("description", ""),
            lead=SD.BLOG_INTRO)
    for c in used_cats:
        items = [p for p in P if c in p["cats"]]
        listing(items, c["out"], f"blog/category/{c['slug']}/page/{{n}}.html", c["name"],
                [("Blog", "blog.html"), (c["name"], None)], f"{c['name']} • Incus Data Blog",
                H.unescape(c.get("description") or f"Incus Data blog posts about {c['name']}."),
                lead=f"{c['count']} posts from the Coding Matters blog.", active=c["slug"])

    # single posts
    for i, p in enumerate(P):
        cur = p["out"]
        refdir = REF / "03-blog" / "posts" / p["date"][:4] / f"{p['date'][:10]}-{p['slug']}"
        meta = load_json(refdir / "meta.json") if (refdir / "meta.json").exists() else {}
        content = clean(p["content"], cur, drop_first_h1=True)
        newer = P[i - 1] if i > 0 else None
        older = P[i + 1] if i + 1 < len(P) else None
        cat_links = ", ".join(f'<a href="{rel(c["out"], cur)}">{H.escape(c["name"])}</a>' for c in p["cats"])
        tag_html = "".join(f"<span>{H.escape(H.unescape(t['name']))}</span>" for t in p["tags"])
        share_url = f"{LIVE}/blog/{p['slug']}"
        from urllib.parse import quote
        su, st = quote(share_url, safe=""), quote(p["title"], safe="")
        img = f'<div class="arti_img_two"><img src="{rel(p["image"], cur)}" class="img-fluid" alt="{H.escape(p["image_alt"], quote=True)}" /></div>' if p["image"] else ""
        body = section_top(cur, p["title"], [("Blog", "blog.html"), (p["title"], None)]) + f"""
	<!-- START BLOG -->
	<section class="blog-page section-padding">
		<div class="container">
			<div class="row">
				<div class="col-lg-8 col-sm-12 col-xs-12">
					<div class="arti_single">
						{img}
						<div class="post_meta"><span><i class="ti-calendar"></i> {p['date_h']}</span>{f'<span><i class="ti-folder"></i> {cat_links}</span>' if cat_links else ''}</div>
						<div class="arti_content incus-content">
{content}
						</div>
						{f'<div class="post_tags tag">{tag_html}</div>' if tag_html else ''}
						<div class="share_sp">
							<h4>Share</h4>
							<ul>
								<li><a href="https://www.facebook.com/sharer/sharer.php?u={su}" target="_blank" rel="noopener"><span class="ti-facebook"></span> Facebook</a></li>
								<li><a href="https://www.linkedin.com/sharing/share-offsite/?url={su}" target="_blank" rel="noopener"><span class="ti-linkedin"></span> LinkedIn</a></li>
								<li><a href="https://twitter.com/intent/tweet?url={su}&amp;text={st}" target="_blank" rel="noopener"><span class="ti-twitter"></span> X / Twitter</a></li>
								<li><a href="https://wa.me/?text={st}%20{su}" target="_blank" rel="noopener"><span class="ti-comment"></span> WhatsApp</a></li>
							</ul>
						</div>
					</div><!-- END ARTI SINGLE  -->
					<div class="post_nav row">
						<div class="col-6">{f'<a href="{rel(older["out"], cur)}"><small>&laquo; Previous post</small><br>{H.escape(older["title"])}</a>' if older else ''}</div>
						<div class="col-6 text-end">{f'<a href="{rel(newer["out"], cur)}"><small>Next post &raquo;</small><br>{H.escape(newer["title"])}</a>' if newer else ''}</div>
					</div>
				</div><!-- END COL-->
				<div class="col-lg-4 col-sm-12 col-xs-12">{sidebar(cur, p['id'])}
				</div><!--- END COL -->
			</div><!-- END ROW-->
		</div><!-- END CONTAINER-->
	</section>
	<!-- END BLOG -->
"""
        og = f"{LIVE}/{p['image']}" if p["image"] else None
        emit(cur, layout(cur, meta.get("seo_title") or f"{p['title']} • Incus Data", body,
                         meta.get("meta", {}).get("description") or p["excerpt"][:160], og_image=og,
                         canonical_path=f"blog/{p['slug']}"), p["modified"])


# ---------------- home
def build_home(C):
    cur = "index.html"
    meta, raw = ref_page("")
    pick = [k for k in SD.HOME_COURSES if k in C["courses"]]
    front = [t for t in C["testimonials"] if t["front"]][:8] or C["testimonials"][:8]
    team = "".join(f"""
					<div class="col-lg-3 col-sm-6 col-xs-12 wow fadeInUp" data-wow-duration="1s" data-wow-delay="0.1s" data-wow-offset="0">
						<div class="our-team">
							<div class="team-content"><a href="about/people.html"><img src="{posixpath.normpath(posixpath.join('about', p['img']))}" alt="{H.escape(p['name'])}" loading="lazy"></a></div>
							<div class="team-prof"><h3>{H.escape(p['name'])}</h3><span>{H.escape(p['role'])}</span></div>
						</div>
					</div>""" for p in SD.PEOPLE[:4])
    # Two rows of reviews for the auto-scrolling marquee: front-page picks first, then
    # other well-sized reviews from different people and companies.
    seen, picks = set(), []
    for t in front + C["testimonials"]:
        if t["name"] in seen or not (70 <= len(t["text"]) <= 280):
            continue
        seen.add(t["name"])
        picks.append(t)
        if len(picks) == 24:
            break

    star = '<i class="fa fa-star"></i>'

    def marquee_card(t):
        return (f'<figure class="mq_card"><div class="mq_stars" aria-label="{t["rating"]} out of 5 stars">'
                f'{star * t["rating"]}</div>'
                f'<blockquote>{H.escape(t["text"])}</blockquote>'
                f'<figcaption><b>{H.escape(t["name"])}</b><span>{H.escape(t["bio"])}</span></figcaption></figure>')

    def marquee_row(items, reverse=False):
        cards = "".join(marquee_card(t) for t in items)
        # the list is repeated once (hidden from screen readers) so the loop is seamless
        return (f'<div class="testi_marquee{" mq_reverse" if reverse else ""}">'
                f'<div class="mq_track"><div class="mq_group">{cards}</div>'
                f'<div class="mq_group" aria-hidden="true">{cards}</div></div></div>')
    half = len(picks) // 2
    marquee_rows = marquee_row(picks[:half]) + marquee_row(picks[half:], reverse=True)
    cats = "".join(f'<li><a href="{v["out"]}"><span class="cat_icon thumb-{v["slug"]}">{H.escape(v["badge"])}</span> {H.escape(v["name"])}</a></li>'
                   for v in C["cats"].values())
    blog = "".join(blog_card(p, cur) for p in C["posts"][:3])
    hero_img = rel(copy_upload(LIVE + "/wp-content/uploads/weight-lifter-2.png"), cur) + f"?v={ASSET_VERSION}"
    jump_img = rel(copy_upload(LIVE + "/wp-content/uploads/jumper.png"), cur) + f"?v={ASSET_VERSION}"
    succ_img = rel(copy_upload(LIVE + "/wp-content/uploads/success.png"), cur) + f"?v={ASSET_VERSION}"
    clients = "".join(f"<li>{H.escape(x)}</li>" for x in SD.CLIENTS)
    n_courses = len(C["courses"])
    h = SD.HOME
    feats = "".join(f"""
				<div class="col-lg-3 col-sm-6 col-xs-12 wow fadeInUp" data-wow-duration="1s" data-wow-delay="0.{i+2}s" data-wow-offset="0">
					<div class="single_tp">
						<span class="sc_{['one','two','three','four'][i]}">0{i+1}</span>
						<h3>{f[0]}</h3>
						<p>{f[1]}</p>
					</div>
				</div>""" for i, f in enumerate(h["features"]))
    body = f"""
		<!-- START HOME -->
		<section class="home_bg hb_height incus_hero">
			<div class="container">
				<div class="row">
				  <div class="col-lg-6 col-sm-12 col-xs-12">
					<div class="hero-text ht_top">
						<h1>{h['hero_title']}</h1>
						<p>{h['hero_text']}</p>
					</div>
					<div class="hero_btns">
						<a class="btn_one hero_btn" href="courses.html">Browse courses <i class="ti-arrow-right" aria-hidden="true"></i></a>
						<a class="btn_one btn_outline hero_btn" href="contact.html">Tell us what you need <i class="ti-comment-alt" aria-hidden="true"></i></a>
					</div>
					<ul class="hero_trust">
						<li><i class="ti-check" aria-hidden="true"></i> Live, instructor-led</li>
						<li><i class="ti-check" aria-hidden="true"></i> Virtual classroom</li>
						<li><i class="ti-check" aria-hidden="true"></i> Training since 1988</li>
					</ul>
				  </div><!--- END COL -->
				  <div class="col-lg-6 col-sm-12 col-xs-12">
					<div class="hero-text-img">
						<img src="{hero_img}" class="img-fluid" width="{HOME_ART.get('weight-lifter-2.webp', (1000, 1000))[0]}" height="{HOME_ART.get('weight-lifter-2.webp', (1000, 1000))[1]}" fetchpriority="high" alt="Stylized image of a weightlifter lifting a barbell above his head" />
						<div class="home_ps">
							<span class="ti-medall"></span>
							<h2>30+</h2>
							<p>Years training programmers</p>
						</div>
					</div>
				  </div><!--- END COL -->
				</div><!--- END ROW -->
			</div><!--- END CONTAINER -->
		</section>
		<!-- END  HOME -->

		<!-- START COUNTER -->
		<section class="count_area counter_feature">
			<div class="container">
				<div class="row">
					<div class="col-lg-3 col-sm-6 col-xs-12"><div class="single-counter"><span class="ti-calendar sc_one"></span><h2 class="stat_num">1988</h2><p>Training since</p></div></div>
					<div class="col-lg-3 col-sm-6 col-xs-12"><div class="single-counter"><span class="ti-book sc_two"></span><h2 class="stat_num">{n_courses}</h2><p>Programming courses</p></div></div>
					<div class="col-lg-3 col-sm-6 col-xs-12"><div class="single-counter"><span class="ti-id-badge sc_three"></span><h2 class="stat_num">70</h2><p>Years combined lecturing experience</p></div></div>
					<div class="col-lg-3 col-sm-6 col-xs-12"><div class="single-counter"><span class="ti-comments sc_four"></span><h2 class="stat_num">{len(C['testimonials'])}</h2><p>Published delegate reviews</p></div></div>
				</div><!--- END ROW -->
			</div><!--- END CONTAINER -->
		</section>
		<!-- END COUNTER -->

		<!-- START FEATURES -->
		<section class="top_cat__area section-padding incus_soft_bg">
			<div class="container">
				<div class="section-title text-center">
					<h2>{h['features_title']}</h2>
					<p>{h['features_text']}</p>
				</div>
				<div class="row">{feats}
				</div><!-- END ROW -->
			</div><!--- END CONTAINER -->
		</section>
		<!-- END FEATURES -->

		<!-- START ABOUT US -->
		<section class="ab_area section-padding">
			<div class="container">
				<div class="row">
					<div class="col-lg-6 col-sm-12 col-xs-12 wow fadeInUp" data-wow-duration="1s" data-wow-delay="0.2s" data-wow-offset="0">
						<div class="ab_img"><img src="{jump_img}" class="img-fluid" width="{HOME_ART.get('jumper.webp', (1000, 1000))[0]}" height="{HOME_ART.get('jumper.webp', (1000, 1000))[1]}" alt="Stylized image of a person jumping for joy" loading="lazy"></div>
					</div><!--- END COL -->
					<div class="col-lg-6 col-sm-12 col-xs-12 wow fadeInUp" data-wow-duration="1s" data-wow-delay="0.1s" data-wow-offset="0">
						<div class="ab_content">
							<h2>{h['about_title']}</h2>
							{''.join(f'<p>{x}</p>' for x in h['about_paras'])}
							<ul>{''.join(f'<li><span class="ti-check"></span> {x}</li>' for x in h['about_points'])}</ul>
							<a class="btn_one" href="about.html">About Incus Data <i class="ti-arrow-top-right"></i></a>
						</div>
					</div><!--- END COL -->
				</div><!--- END ROW -->
			</div><!--- END CONTAINER -->
		</section>
		<!-- END ABOUT US -->

		<!-- START CATEGORY -->
		<section class="top_cat__area section-padding incus_soft_bg">
			<div class="container">
				<div class="section-title text-center">
					<h2>Find your course by technology</h2>
					<p>We focus exclusively on programming. Choose a technology to see the courses, from your first steps to advanced professional development.</p>
				</div>
				<div class="row">
					<div class="col-lg-12 col-sm-12 col-xs-12 wow fadeInUp" data-wow-duration="1s" data-wow-delay="0.1s" data-wow-offset="0">
						<div class="cat_list"><ul>{cats}<li><a href="courses/custom-courses.html"><span class="cat_icon thumb-custom">{{ }}</span> Custom courses</a></li></ul></div>
					</div><!--- END COL -->
				</div><!--- END ROW -->
			</div><!--- END CONTAINER -->
		</section>
		<!-- END CATEGORY -->

		<!-- START COURSE -->
		<section class="home_course section-padding">
			<div class="container">
				<div class="row">
					<div class="col-lg-8 col-sm-6 col-xs-12"><div class="section-title"><h2>Popular <b>live virtual</b> courses</h2></div></div>
					<div class="col-lg-4 col-sm-6 col-xs-12"><div class="cour_btn"><a href="courses.html" class="btn_one">View all courses <i class="ti-arrow-top-right"></i></a></div></div>
				</div><!--- END ROW -->
				{course_grid(pick, C, cur, swipe=True)}
			</div><!--- END CONTAINER -->
		</section>
		<!-- END COURSE -->

		<!-- START CLIENTS -->
		<div class="partner-logo section-padding">
			<div class="container">
				<div class="row part_bg align-items-center">
					<div class="col-lg-4 col-sm-12 col-xs-12">
						<div class="partner_title"><h3>Our clients <span>come back</span>. Some have trained with us for over 20 years.</h3></div>
					</div><!-- END COL  -->
					<div class="col-lg-8 col-sm-12 col-xs-12">
						<ul class="client_names">{clients}</ul>
					</div><!-- END COL  -->
				</div><!--END  ROW  -->
			</div><!-- END CONTAINER  -->
		</div>
		<!-- END CLIENTS -->

		<!-- START TEAM -->
		<section class="team_area section-padding">
			<div class="container">
				<div class="section-title text-center">
					<h2>Meet our lecturers</h2>
					<p>We are a training company, not a sales company. All our lecturers are full-time staff with decades of real development experience.</p>
				</div>
				<div class="row">{team}
				</div><!--- END ROW -->
			</div><!--- END CONTAINER -->
		</section>
		<!-- END TEAM -->

		<!-- START PROMO -->
		<section class="ab_area section-padding">
			<div class="container">
				<div class="row">
					<div class="col-lg-6 col-sm-12 col-xs-12 wow fadeInUp" data-wow-duration="1s" data-wow-delay="0.1s" data-wow-offset="0">
						<div class="ab_content">
							<h2>{h['why_title']}</h2>
							{''.join(f'<p>{x}</p>' for x in h['why_paras'])}
							<ul>{''.join(f'<li><span class="ti-check"></span> {x}</li>' for x in h['why_points'])}</ul>
							<a class="btn_one" href="resources/virtual-training.html">How virtual training works <i class="ti-arrow-top-right"></i></a>
						</div>
					</div><!--- END COL -->
					<div class="col-lg-6 col-sm-12 col-xs-12 wow fadeInUp" data-wow-duration="1s" data-wow-delay="0.2s" data-wow-offset="0">
						<div class="ab_img">
							<img src="{succ_img}" class="img-fluid" width="{HOME_ART.get('success.webp', (1000, 1000))[0]}" height="{HOME_ART.get('success.webp', (1000, 1000))[1]}" alt="Stylized image of a programmer at a computer with one hand raised in a victory punch" loading="lazy">
							<div class="home_ps2"><span class="ti-desktop"></span><h2>100%</h2><p>Live, instructor-led</p></div>
						</div>
					</div><!--- END COL -->
				</div><!--- END ROW -->
			</div><!--- END CONTAINER -->
		</section>
		<!-- END PROMO -->

		<!-- START TESTIMONIALS (auto-scrolling) -->
		<section class="testi_area section-padding">
			<div class="container">
				<div class="section-title text-center">
					<h2>What delegates say about our courses</h2>
					<p><b>{len(C['testimonials'])}</b> published reviews from delegates at companies like FNB, Standard Bank, Vodacom, BMW and DetNet.</p>
				</div>
			</div>
			{marquee_rows}
		</section>
		<!-- END TESTIMONIALS -->

		<!-- START BLOG -->
		<section id="blog" class="blog_area section-padding">
			<div class="container">
				<div class="section-title text-center">
					<h2>Latest from the Coding Matters blog</h2>
					<p>{SD.BLOG_INTRO}</p>
				</div>
				<div class="row m_swipe">{blog}
				</div><!-- / END ROW -->
			</div><!-- END CONTAINER  -->
		</section>
		<!-- END BLOG -->
""" + cta_band(cur)
    emit(cur, layout(cur, meta.get("seo_title") or "Incus Data", body, meta.get("meta", {}).get("description", "")),
         meta.get("modified"))


# --------------------------------------------------------------------------- site files
def write_site_files():
    urls = []
    for path, lastmod in SITEMAP:
        clean_path = "" if path == "index.html" else path[:-5]
        urls.append(f"  <url><loc>{LIVE}/{clean_path}</loc><lastmod>{lastmod}</lastmod></url>")
    OUT["sitemap.xml"] = ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                          + "\n".join(urls) + "\n</urlset>\n")
    OUT["robots.txt"] = f"User-agent: *\nDisallow: /_build/\nDisallow: /contact.php\n\nSitemap: {LIVE}/sitemap.xml\n"


KNOWN_ROUTES = set()
SRC_IMG = Path(__file__).parent / "source-images"   # high-quality originals (logo, monogram, homepage art)


def _trim(im):
    """Crop away the fully transparent border."""
    im = im.convert("RGBA")
    box = im.getchannel("A").point(lambda a: 255 if a > 8 else 0).getbbox()
    return im.crop(box) if box else im


def _fit(im, w=None, h=None):
    if w and im.width > w:
        im = im.resize((w, round(im.height * w / im.width)), Image.LANCZOS)
    if h and im.height != h:
        im = im.resize((round(im.width * h / im.height), h), Image.LANCZOS)
    return im


def _square(im, size, pad=0.06):
    """Centre an image on a transparent square canvas (icons)."""
    inner = round(size * (1 - 2 * pad))
    im = im.copy()
    im.thumbnail((inner, inner), Image.LANCZOS)
    c = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    c.paste(im, ((size - im.width) // 2, (size - im.height) // 2), im)
    return c


def build_brand_images(brand):
    """Logo, icons and the homepage illustrations from _build/source-images (sharper than the live site's files)."""
    logo = _trim(Image.open(SRC_IMG / "logo.png"))
    _fit(logo, h=180).save(brand / "logo.png", optimize=True)          # header/footer show it ~52-60px tall
    LOGO_SIZE[:] = [round(logo.width * 60 / logo.height), 60]
    mono = _trim(Image.open(SRC_IMG / "monogram.png"))
    _square(mono, 300, 0.04).save(brand / "logo-mark.png", optimize=True)
    _square(mono, 192, 0.08).save(brand / "favicon.png", optimize=True)
    _square(mono, 180, 0.12).save(brand / "apple-touch-icon.png", optimize=True)
    _square(mono, 48, 0.04).save(brand / "favicon-48.png", optimize=True)
    up = SITE / "assets/img/uploads"
    up.mkdir(parents=True, exist_ok=True)
    for src, out in (("weightlifter.png", "weight-lifter-2.webp"), ("leaper.png", "jumper.webp"),
                     ("woman-at-computer.png", "success.webp")):
        im = _fit(_trim(Image.open(SRC_IMG / src)), w=1000)
        im.save(up / out, "WEBP", quality=88, method=6)
        HOME_ART[out] = im.size
        COPIED.add(f"assets/img/uploads/{out}")   # keep copy_upload() from overwriting it with the live-site file


LOGO_SIZE = [236, 50]
HOME_ART = {}


ASSET_VERSION = datetime.now().strftime('%Y%m%d%H%M')   # cache-busting for CSS/JS


def main():
    # 0. brand assets
    brand = SITE / "assets/img/brand"
    brand.mkdir(parents=True, exist_ok=True)
    build_brand_images(brand)

    pages = load_json(API / "pages.json")
    keys = [page_key(p["link"]) for p in pages]
    for k in keys:
        if k not in SKIP_PAGES:
            KNOWN_ROUTES.add(route_for_path(k))
    KNOWN_ROUTES.update({"blog.html"})
    for c in load_json(API / "categories.json"):
        KNOWN_ROUTES.add(f"blog/category/{c['slug']}.html")
    for p in load_json(API / "posts.json"):
        KNOWN_ROUTES.add(f"blog/{p['slug']}.html")
        POST_SLUGS.add(p["slug"])

    C = build_catalogue()
    print(f"catalogue: {len(C['cats'])} categories, {len(C['courses'])} courses, {len(C['testimonials'])} testimonials")
    build_people(C)            # fills SD.PEOPLE for the homepage
    build_blog(C)
    build_home(C)
    build_courses_index(C)
    for k in C["courses"]:
        build_course_page(k, C)
    for ck in C["cats"]:
        build_category_page(ck, C)
    build_contact(C)
    build_testimonials_page(C)
    build_thank_you()
    build_404()
    done = set(OUT)
    build_resources_hub(C)
    build_schedule(C)
    build_gallery(C)
    done = set(OUT)
    special = {"", "courses", "blog", "contact", "about/people", "resources/testimonials", "thank-you", "resources", "schedule", "about/photo-gallery-venue"}
    for k in keys:
        out = route_for_path(k)
        if k in SKIP_PAGES or k in special or out in done:
            continue
        generic_page(k, C, wide=k in ("schedule", "resources/course-road-map"))
    write_site_files()

    # write everything
    for path, html in OUT.items():
        f = SITE / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(html, encoding="utf-8", newline="\n")
    print(f"wrote {len(OUT)} files, copied {len(COPIED)} assets")
    if WARN:
        print("warnings:")
        for w, n in WARN.most_common(40):
            print(f"  {n:4}x {w}")


if __name__ == "__main__":
    main()
