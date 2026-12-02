"""Lê todos os imóveis do site da Mabel (via sitemap) e salva os dados em JSON.

Uso: python scripts/scrape.py raw.json
"""
import html, json, re, sys, time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

SITE = "https://mabelimoveis.com.br"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


def get(url, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "pt-BR"})
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.read().decode("utf-8")
        except Exception as e:
            if i == tries - 1:
                raise
            time.sleep(3 * (i + 1))


def J(v):
    if isinstance(v, str):
        try:
            return json.loads(v)
        except ValueError:
            return v
    return v


def strip(h):
    if not h:
        return ""
    h = re.sub(r"</p>", "\n", str(h))
    h = re.sub(r"<br\s*/?>", "\n", h)
    h = re.sub(r"<[^>]+>", "", h)
    h = html.unescape(h)
    return re.sub(r"\n{3,}", "\n\n", h).strip()


def parse(url, page):
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S)
    if not m:
        raise ValueError("sem __NEXT_DATA__")
    p = json.loads(m.group(1))["props"]["initialState"]["property"]["data"]
    if not p or not p.get("reference"):
        raise ValueError("sem dados do imóvel")
    rooms = J(p.get("rooms")) or {}
    nb = J(p.get("neighborhood")) or {}
    city = nb.get("city") or {}
    sub = p.get("subtype") or {}
    maps = p.get("maps") or {}
    addr = p.get("address") or {}
    imgs = []
    for i in J(p.get("images_extra")) or []:
        fu = i.get("file_url") or {}
        u = fu.get("large") or fu.get("medium")
        if u:
            imgs.append(u)
    return {
        "url": url, "id": p.get("id"), "ref": p.get("reference"),
        "title": p.get("title_formatted"), "meta_title": p.get("meta_title"),
        "transaction": p.get("transaction"), "profile": p.get("profile"),
        "status": p.get("status"), "published": p.get("is_published"),
        "type": (sub.get("type") or {}).get("title"), "subtype": sub.get("title"),
        "price": p.get("price"), "total_price": p.get("total_price"),
        "condo_price": p.get("condominium_price"), "iptu": p.get("territorial_tax_price"),
        "iptu_type": p.get("territorial_tax_type"), "taxes": p.get("taxes_price"),
        "price_note": p.get("taxes_description"),
        "rooms": {k: (v or {}).get("value") for k, v in rooms.items()},
        "areas": {k: f"{(v or {}).get('value')} {(v or {}).get('measure') or ''}" for k, v in (p.get("areas") or {}).items()},
        "street": addr.get("street"), "number": addr.get("street_number"), "zip": addr.get("zip_code"),
        "neighborhood": nb.get("name"), "city": city.get("name"),
        "state": (city.get("state") or {}).get("acronym"),
        "lat": maps.get("latitude"), "lng": maps.get("longitude"), "exact_map": maps.get("is_exact_map_shown"),
        "furniture": p.get("furniture"), "max_people": p.get("max_people"), "near_sea": p.get("near_sea"),
        "features": [c.get("title") for c in (J(p.get("characteristics")) or [])],
        "condo_features": [c.get("title") for c in (J(p.get("condo_characteristics")) or [])],
        "condo_name": (J(p.get("condominium")) or {}).get("name") if isinstance(J(p.get("condominium")), dict) else None,
        "financeable": p.get("is_financeable"), "exchangeable": p.get("is_exchangeable"),
        "warranties": J(p.get("warranties")), "video": p.get("video"),
        "updated": p.get("updated_at_timestamp"), "desc": strip(J(p.get("description"))),
        "images": imgs,
    }


def main(dst):
    sm = get(SITE + "/sitemap.xml")
    urls = [html.unescape(u) for u in re.findall(r"<loc>([^<]+)</loc>", sm) if "/imovel/" in u]
    print(f"{len(urls)} páginas de imóvel no sitemap")
    out, errs = [], []

    def one(u):
        try:
            r = parse(u, get(u))
            if r.get("published") is not False and r.get("status") in (None, "Disponível"):
                out.append(r)
        except Exception as e:
            errs.append((u, str(e)))

    with ThreadPoolExecutor(6) as ex:
        list(ex.map(one, urls))
    print(f"{len(out)} imóveis lidos, {len(errs)} erros")
    for u, e in errs[:20]:
        print("  erro:", u, e)
    if len(urls) and len(out) < 0.8 * len(urls):
        sys.exit("Muitos erros na leitura; feed anterior mantido.")
    json.dump(out, open(dst, "w", encoding="utf-8"), ensure_ascii=False)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--test":
        print(json.dumps(parse("test", open(sys.argv[2]).read()), ensure_ascii=False)[:600])
    else:
        main(sys.argv[1])
