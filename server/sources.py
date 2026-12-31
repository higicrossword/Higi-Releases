"""Read-only adapters. Only public publishers are contacted."""

import html
import io
import json
import re
import subprocess
import time
from datetime import date, timedelta
from urllib import error, parse, request

from PIL import Image

GROUP = "https://groups.google.com/g/tartey_mashma"
HIGAYON = "https://www.higayon.co.il/"
EDITION = "https://digital-edition.israelhayom.co.il/israel-hayom/"
API = "ingress.pressreader.com"
GALLERY = "https://www.haaretz.co.il/gallery/xword"
HOSTS = {
    "groups.google.com",
    "www.higayon.co.il",
    "higayon.co.il",
    "digital-edition.israelhayom.co.il",
    API,
    "t.prcdn.co",
    "www.haaretz.co.il",
    "img.haarets.co.il",
}
UA = (
    "Mozilla/5.0 (Linux; Android 16) AppleWebKit/537.36 Chrome/140 Mobile Safari/537.36"
)
IMAGE = "image/jpeg,image/png,image/webp,image/avif"
RETIRED = re.compile(
    r"(?<![^\W\d_])(?:קשר עין|אינטל|intel|איציק בלול|יוסי קאופמן|אלון לו?זובסקי|צפנת פענ[חל]|ברוך שפ[טת]רנו|הי?גיון פשוט)(?![^\W\d_])",
    re.IGNORECASE,
)
RULES = [
    ("הפוך על הפוך", "HAFUCH_DEKEL"),
    ("תרתי משמע", "TARTEY_DEKEL"),
    ("מקור ראשון", "MAKOR_RISHON"),
    ("ישראל היום", "ISRAEL_HAYOM_BIRMAN"),
    ("גלריה", "GALLERY"),
    ("לאי?שה", "LAISHA_DEKEL"),
    ("(?:מעריב|הי?גיון|תשבץ|תשבצי) אורח", "GUEST_AVISHAI"),
    ("מעריב", "MAARIV_ODED_ROZEN"),
    ("יורם הרועה", "HAARETZ_YORAM"),
]
WEEK = {0: "YEDIOTH_MONDAY_DEKEL", 2: "YEDIOTH_WEDNESDAY_DEKEL"}
REQUIRED = {v for _, v in RULES} | set(WEEK.values()) | {"SECHEL"}


class Invalid(ValueError):
    pass


def check(condition, code):
    if not condition:
        raise Invalid(code)


def allowed(url):
    u = parse.urlsplit(url)
    return (
        u.scheme == "https"
        and not u.username
        and not u.password
        and u.port in (443, None)
        and (
            u.hostname in HOSTS
            or re.fullmatch(r"[a-z0-9-]+\.googlegroups\.com", u.hostname or "")
        )
    )


class Redirects(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check(allowed(newurl) and not req.has_header("Authorization"), "redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def get(url, accept="text/html,application/xhtml+xml", token=None):
    check(allowed(url), "host")
    headers = {"User-Agent": UA, "Accept": accept}
    if token:
        check(parse.urlsplit(url).hostname == API, "token_destination")
        headers["Authorization"] = "Bearer " + token
    for attempt in range(2):
        try:
            with request.build_opener(Redirects).open(
                request.Request(url, headers=headers), timeout=22
            ) as r:
                check(r.status == 200, "http_status")
                data = r.read(16_000_001)
                check(0 < len(data) <= 16_000_000, "size")
                return data
        except error.HTTPError as exc:
            if attempt or exc.code not in (502, 503, 504):
                raise
        except (TimeoutError, error.URLError):
            if attempt:
                raise
        time.sleep(1)


def media(data):
    if data.startswith(b"%PDF-"):
        proc = subprocess.run(
            ["pdftoppm", "-singlefile", "-scale-to", "1200", "-png", "-"],
            input=data,
            capture_output=True,
            timeout=20,
            check=False,
        )
        check(proc.returncode == 0 and proc.stdout.startswith(b"\x89PNG"), "bad_pdf")
        return "pdf"
    with Image.open(io.BytesIO(data)) as im:
        check(
            im.format in {"JPEG", "PNG", "WEBP", "AVIF"}
            and min(im.size) >= 240
            and im.width * im.height <= 32_000_000,
            "bad_image",
        )
        im.load()
        return im.format.lower()


def normalized(text):
    return re.sub(r"[\W_]+", " ", text).strip()


# Legacy OTHER rows only retain the thread ID, not the title. Do not
# exclude the app's derived Monday key, which belongs to a different page.
RETIRED_ISSUES = frozenset({"OTHER:GLwbfpPofJ4"})


def active_rows(rows):
    return (row for row in rows if row[0] not in RETIRED_ISSUES)


def classify(title, thread):
    if "OTHER:" + thread in RETIRED_ISSUES:
        return None
    n = normalized(title)
    if (
        RETIRED.search(n)
        or re.search("פתרון|פתרונות", n.split("כולל")[0])
        and not n.startswith("תשבץ")
    ):
        return
    if "תשחץ" in n and not re.search("תשבץ הי?גיון", n):
        return
    match = re.search(r"שכל (\d+)", n)
    if match:
        return "SECHEL", match[1]
    d = re.search(r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](\d{4}|\d{2})(?!\d)", title)
    day = None
    if d:
        a, b, c = map(int, d.groups())
        try:
            day = date(c + 2000 if c < 100 else c, b, a)
        except ValueError:
            return
    series = next((v for pattern, v in RULES if re.search(pattern, n)), None)
    if not series and day and "דקל" in n and ("ידיעות" in n or "דקל בנו" in n):
        series = WEEK.get(day.weekday())
    if series and day:
        return series, day.strftime("%Y%m%d")
    if re.search("תשבץ הי?גיון", n):
        return "OTHER", thread


def listing(page):
    rows = {}
    for key, body in re.findall(
        r"""<a\b[^>]*href=["'][^"']*tartey_mashma/c/([\w-]+)[^"']*["'][^>]*>(.*?)</a>""",
        page,
        re.DOTALL,
    ):
        # Ignore the sender and reply preview. Only the subject identifies the issue.
        title = re.search(
            r'<span[^>]*class="o1DPKc"[^>]*>(.*?)</span>', body, re.DOTALL
        )
        subject = title[1] if title else body.split("</span>")[0]
        text = html.unescape(re.sub("<[^>]*>", "", subject)).strip()
        if text and (title or key not in rows):
            rows[key] = text
    check(rows, "empty_group")
    return rows


def attachments(page):
    seen = set()
    for url in re.findall(
        r"""https://(?:groups\.google\.com/group/tartey_mashma|[a-z0-9-]+\.googlegroups\.com)/attach/[^"' <\\]+""",
        html.unescape(page),
    ):
        u = parse.urlsplit(url)
        path = parse.unquote(u.path)
        part = parse.parse_qs(u.query).get("part", [""])[0]
        if not re.search(r"\.(?:jpg|jpeg|png|webp|pdf)$", path, re.IGNORECASE):
            continue
        if RETIRED.search(normalized(path)) or "פתרון" in path or "פתרונות" in path:
            continue
        if (path, part) not in seen and re.fullmatch(r"\d+(?:\.\d+)*", part):
            seen.add((path, part))
            yield u._replace(query="part=" + part, fragment="").geturl()


def group_file(thread, expected):
    page = get(GROUP + "/c/" + thread).decode()
    links = sorted(attachments(page), key=lambda x: ".pdf?" in x.lower())
    for link in links[:4]:
        label = parse.unquote(parse.urlsplit(link).path.rsplit("/", 1)[-1])
        candidate = classify(label, thread)
        if candidate and candidate[0] != "OTHER" and candidate != expected:
            continue
        try:
            b = get(link, "image/*,application/pdf")
            return {media(b): b}
        except (OSError, ValueError, subprocess.TimeoutExpired):
            continue
    raise Invalid("no_valid_attachment" if links else "no_attachment")


def sechel():
    homepage = get(HIGAYON).decode("utf8", "ignore")
    for link in re.findall(r"""href\s*=\s*["']?([^"' >]+)""", homepage, re.IGNORECASE):
        u = parse.urlsplit(parse.urljoin(HIGAYON, link))
        m = re.fullmatch(r"/tash/sechel(\d+)\.html", u.path, re.IGNORECASE)
        if m and u.hostname in ("higayon.co.il", "www.higayon.co.il"):
            return m[1], u._replace(scheme="https").geturl()
    raise Invalid("no_sechel")


def structured(url):
    b = get(url)
    check(
        b.lower().count(b"<td") >= 36 and b.lower().count(b"<tr") >= 6, "missing_grid"
    )
    return {"html": b}


def israel(day):
    page = get(EDITION + day).decode()
    m = re.search(r'"bearerToken"\s*:\s*"([A-Za-z0-9._~+/=-]{20,4096})"', page)
    check(m, "edition_session")

    def api(path, **params):
        return json.loads(
            get(
                "https://" + API + "/services/" + path + "?" + parse.urlencode(params),
                "application/json,application/*+json",
                m[1],
            )
        )

    info = api("IssueInfo/GetIssueInfoByCid", cid="9jag", issueDate=day)
    issue = info["Issue"]["Issue"]
    check(issue.startswith("9jag" + day), "issue")
    toc = api(
        "toc/",
        issue=issue,
        version=info["Layout"]["LayoutVersion"],
        expungeVersion=info["Issue"].get("ExpungeVersion", 0),
    )
    check(len(toc["Pages"]) == int(info["Pages"]), "toc")
    hits = [
        v
        for p in toc["Pages"]
        for v in p.get("Articles") or []
        if re.search("תשבץ הי?גיון", normalized(str(v.get("Title"))))
        and "בירמן" in str(v.get("Title")) + str(v.get("Byline"))
    ]
    check(len(hits) == 1, "article_match")
    ident = str(hits[0]["Id"])
    check(ident.isdigit(), "article_id")
    z = api(
        "v1/articles/" + ident + "/",
        articleFields=4095,
        isHyphenated="false",
        fullBody="true",
    )
    check(
        str(z["id"]) == ident
        and z["date"][:10].replace("-", "") == day
        and z["issue"]["date"] == day
        and z["issue"]["newspaper"]["cid"] == "9jag",
        "wrong_issue",
    )
    check(3 <= len(z["paragraphs"]) <= 80 and len(z["images"]) == 1, "layout")
    region = z["images"][0]["id"]
    check(any(p.get("imageId") == region for p in z["paragraphs"]), "unlinked_grid")
    image = get(
        "https://t.prcdn.co/img?"
        + parse.urlencode({"regionKey": region, "scale": 400}),
        IMAGE,
    )
    article = {k: z[k] for k in ("id", "date", "title", "paragraphs")}
    return {
        media(image): image,
        "json": json.dumps(article, ensure_ascii=False).encode(),
    }


def gallery():
    page = html.unescape(get(GALLERY).decode()).replace(r"\/", "/")
    dates = re.findall(r"/gallery/xword/(20\d\d-\d\d-\d\d)/ty-article/", page)
    check(dates, "gallery_index")
    day = date.fromisoformat(max(dates))
    images = set(
        re.findall(
            r"""https://img\.haarets\.co\.il/bs/[^\s"'<>?]+/\d{4}\.(?:jpg|png|webp)""",
            page,
        )
    )
    links = [
        x
        for x in images
        if any(
            "/" + (day + timedelta(days=i)).strftime("%d%m") + "." in x
            for i in range(5)
        )
    ]
    check(len(links) == 1, "ambiguous_gallery")
    stamp = parse.urlsplit(links[0]).path.split("/")[-1][:4]
    return next(
        day + timedelta(days=i)
        for i in range(5)
        if (day + timedelta(days=i)).strftime("%d%m") == stamp
    ), links[0]
