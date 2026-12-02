"""Gera o feed VRSync (padrão ZAP/VivaReal) da Mabel Imóveis a partir de raw.json."""
import json, re, sys
from datetime import datetime, timezone
from xml.sax.saxutils import escape

IMG_PREFIX = "https://imagens.tecimob.com.br/media/3bf05a07-238b-489a-8ace-5a2e6154e246/properties/"
STATES = {"SC": "Santa Catarina", "RS": "Rio Grande do Sul"}

def money(s):
    if not s or "R$" not in s:
        return None
    v = s.replace("R$", "").replace(".", "").replace(",", ".").strip()
    try:
        v = float(v)
    except ValueError:
        return None
    return v if v >= 1 else None

def num(s):
    if not s:
        return None
    m = re.search(r"[\d.,]+", str(s))
    if not m:
        return None
    t = m.group(0)
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    try:
        v = float(t)
    except ValueError:
        return None
    return v if v > 0 else None

def fmt(v):
    return str(int(v)) if v == int(v) else f"{v:.2f}"

def brl(v):
    s = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return "R$ " + s

def prop_type(r):
    t, st = r["type"], (r["subtype"] or "")
    if t == "Casa":
        if st == "em Condomínio":
            return "Residential / Condo"
        if st == "Sobrado":
            return "Residential / Sobrado"
        return "Residential / Home"
    if t == "Sobrado":
        return "Residential / Sobrado"
    if t == "Apartamento":
        if st == "Studio":
            return "Residential / Kitnet"
        return "Residential / Apartment"
    if t == "Terreno":
        if r["profile"] == "Comercial":
            return "Commercial / Land Lot"
        return "Residential / Land Lot"
    if t == "Sala comercial":
        return "Commercial / Office"
    if t == "Prédio":
        return "Commercial / Building"
    if t == "Pousada":
        return "Commercial / Hotel"
    if t in ("Ponto Comercial", "Loja"):
        return "Commercial / Business"
    if t == "Área":
        return "Residential / Farm Ranch"
    return "Residential / Home"

def usage(r):
    p = r["profile"]
    if p == "Comercial":
        return "Commercial"
    if p == "Residencial/Comercial":
        return "Residential / Commercial"
    return "Residential"

def tag(name, value, **attrs):
    if value is None or value == "":
        return ""
    a = "".join(f' {k}="{escape(str(v))}"' for k, v in attrs.items())
    return f"<{name}{a}>{escape(str(value))}</{name}>"

def listing(r, notes):
    tr = r["transaction"]
    is_rent = tr in ("ALUGUEL", "TEMPORADA")
    price = money(r["price"])
    rooms = r["rooms"]
    areas = r["areas"]

    # Título: deixa claro o tipo de transação (o AIMOBI usa o título para inferir o período da locação)
    base_title = r["title"] or r["meta_title"]
    if tr == "TEMPORADA":
        title = f"Temporada · {base_title}"
    elif tr == "ALUGUEL":
        title = f"Locação Anual · {base_title}"
    else:
        title = base_title

    # Descrição com observações extras
    extra = []
    if price is None:
        extra.append(f"Valor: {r['price'] or 'sob consulta'} (consultar a imobiliária).")
    if tr == "TEMPORADA" and price is not None:
        extra.append(f"Valor de temporada anunciado no site: {brl(price)}. O site não informa se é diária, semana ou pacote; confirmar valor e datas com a imobiliária.")
    if r.get("price_note"):
        extra.append(f"Observação de valores: {r['price_note']}")
    if r.get("max_people"):
        extra.append(f"Acomoda até {r['max_people']} pessoas.")
    if r.get("near_sea"):
        extra.append(f"Distância do mar: cerca de {r['near_sea']} m.")
    if r.get("furniture"):
        extra.append(f"Mobília: {r['furniture']}.")
    if r.get("condo_name"):
        extra.append(f"Condomínio/empreendimento: {r['condo_name']}.")
    if tr == "VENDA":
        flags = []
        if r.get("financeable"):
            flags.append("aceita financiamento")
        if r.get("exchangeable"):
            flags.append("aceita permuta")
        if flags:
            extra.append("Condições: " + ", ".join(flags) + ".")
    desc = (r["desc"] or "").strip()
    if extra:
        desc = (desc + "\n\n" if desc else "") + "\n".join(extra)

    d = []
    d.append(tag("UsageType", usage(r)))
    d.append(tag("PropertyType", prop_type(r)))
    d.append(f"<Description><![CDATA[{desc.replace(']]>', ']] >')}]]></Description>")
    if price is not None:
        if tr == "VENDA":
            d.append(tag("ListPrice", fmt(price), currency="BRL"))
        elif tr == "ALUGUEL":
            d.append(tag("RentalPrice", fmt(price), currency="BRL", period="Monthly"))
        else:
            d.append(tag("RentalPrice", fmt(price), currency="BRL"))
    condo = money(r.get("condo_price"))
    if condo:
        d.append(tag("PropertyAdministrationFee", fmt(condo), currency="BRL"))
    iptu = money(r.get("iptu"))
    if iptu:
        yearly = iptu * 12 if r.get("iptu_type") == "Mensal" else iptu
        d.append(tag("YearlyTax", fmt(yearly), currency="BRL"))

    living = num(areas.get("private_area")) or num(areas.get("built_area")) or num(areas.get("primary_area"))
    lot = num(areas.get("total_area")) or num(areas.get("ground_total_area"))
    if r["type"] in ("Terreno", "Área"):
        lot = lot or num(areas.get("primary_area"))
        living = None
    if living:
        d.append(tag("LivingArea", fmt(living), unit="square metres"))
    if lot:
        d.append(tag("LotArea", fmt(lot), unit="square metres"))
    for key, name in (("bedroom", "Bedrooms"), ("bathroom", "Bathrooms"), ("suite", "Suites")):
        v = rooms.get(key)
        if isinstance(v, (int, float)) and v > 0:
            d.append(tag(name, int(v)))
    g = rooms.get("garage") or rooms.get("parking")
    if isinstance(g, (int, float)) and g > 0:
        d.append(tag("Garage", int(g), type="Parking Space"))
    feats = list(dict.fromkeys((r.get("features") or []) + (r.get("condo_features") or [])))
    if r.get("furniture") in ("Mobiliado", "Mobiliado e decorado"):
        feats.append("Mobiliado")
    elif r.get("furniture") == "Semi-mobiliado":
        feats.append("Semi-mobiliado")
    if feats:
        d.append("<Features>" + "".join(tag("Feature", f) for f in feats) + "</Features>")

    media = []
    for i, img in enumerate(r["images"]):
        url = IMG_PREFIX + img[1:] if img.startswith("~") else img
        attrs = {"medium": "image"}
        if i == 0:
            attrs["primary"] = "true"
        media.append(tag("Item", url, **attrs))
    if r.get("video"):
        media.append(tag("Item", r["video"], medium="video"))
    if not r["images"]:
        notes.append(f"{r['ref']}: sem fotos no site")

    loc = [tag("Country", "Brasil", abbreviation="BR"),
           tag("State", STATES.get(r["state"], r["state"]), abbreviation=r["state"]),
           tag("City", r["city"]),
           tag("Neighborhood", r["neighborhood"]),
           tag("Address", r.get("street")),
           tag("PostalCode", r.get("zip"))]
    sn = r.get("number")
    if sn and sn.upper() not in ("SN", "S/N"):
        loc.insert(5, tag("StreetNumber", sn))
    if r.get("exact_map") and r.get("lat") and r.get("lng"):
        loc.append(tag("Latitude", r["lat"]))
        loc.append(tag("Longitude", r["lng"]))
    display = "All" if r.get("exact_map") else "Neighborhood"

    trans = "For Sale" if tr == "VENDA" else "For Rent"
    return (
        "<Listing>"
        + tag("ListingID", r["ref"])
        + tag("Title", title)
        + tag("TransactionType", trans)
        + tag("PublicationType", "STANDARD")
        + tag("DetailViewUrl", r["url"])
        + ("<Media>" + "".join(media) + "</Media>" if media else "")
        + "<Details>" + "".join(d) + "</Details>"
        + f'<Location displayAddress="{display}">' + "".join(loc) + "</Location>"
        + "<ContactInfo>"
        + tag("Name", "Mabel Negócios Imobiliários")
        + tag("Website", "https://mabelimoveis.com.br")
        + tag("Telephone", "(48) 98864-7521")
        + tag("Location", "Rua Pinguirito, 40, Sala 01, Centro, Garopaba/SC")
        + "</ContactInfo>"
        + "</Listing>"
    )

def main(src, dst):
    data = json.load(open(src))
    data.sort(key=lambda r: (r["transaction"], r["ref"]))
    notes = []
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<ListingDataFeed xmlns="http://www.vivareal.com/schemas/1.0/VRSync" '
           'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
           'xsi:schemaLocation="http://www.vivareal.com/schemas/1.0/VRSync http://xml.vivareal.com/vrsync.xsd">',
           "<Header>" + tag("Provider", "Mabel Negócios Imobiliários") + tag("Email", "")
           + tag("ContactName", "Mabel Negócios Imobiliários") + tag("PublishDate", now)
           + tag("Telephone", "(48) 98864-7521") + "</Header>",
           "<Listings>"]
    for r in data:
        out.append(listing(r, notes))
    out.append("</Listings></ListingDataFeed>")
    open(dst, "w", encoding="utf-8").write("\n".join(out) + "\n")
    print(f"{len(data)} imóveis -> {dst}")
    for n in notes:
        print("  ", n)

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
