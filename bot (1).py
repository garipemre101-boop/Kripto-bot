"""Sanal parayla (paper) kripto botu. Gerçek emir GÖNDERMEZ. Sadece Python standart kütüphanesi."""
import csv, json, os, random, time, urllib.request
from datetime import datetime, timedelta, timezone

COINLER = ["BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD", "AVAX-USD", "LINK-USD"]
BASLANGIC = 10_000.0          # sanal dolar
KOMISYON = 0.0015             # Midas Kripto, her yön %0,15
KAYMA = 0.0005                # normal fiyat kayması
TEST_KAYMA = KAYMA * 3        # testte 3 kat (kötümser)
RISK_ISLEM, RISK_AILE, RISK_TOPLAM, MAX_ACIK = 0.005, 0.005, 0.015, 4
GUN_KILIT, HAFTA_KILIT, DUR_DUSUS = 0.01, 0.025, 0.05
MAX_BAR = 45 * 6              # 45 gün (4 saatlik mum)
HAFTALIK_DENEME = 40
TR = timezone(timedelta(hours=3))
H, H4 = 3600, 14400

# ---------- VERİ ----------
def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def mumlar_1s(coin, gun):
    """Kapanmış 1 saatlik mumlar: [t, low, high, open, close, volume]"""
    son = int(time.time()) // H * H
    bas, hepsi = son - gun * 86400, {}
    t = bas
    while t < son:
        bit = min(t + 299 * H, son)
        url = (f"https://api.exchange.coinbase.com/products/{coin}/candles"
               f"?granularity=3600&start={iso(t)}&end={iso(bit)}")
        for deneme in range(4):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "paper-bot"})
                with urllib.request.urlopen(req, timeout=30) as r:
                    for m in json.load(r):
                        if m[0] < son:
                            hepsi[m[0]] = m
                break
            except Exception:
                if deneme == 3:
                    raise
                time.sleep(2 ** deneme)
        t = bit + H
        time.sleep(0.15)
    return [hepsi[k] for k in sorted(hepsi)]

def dort_saat(m1, simdi):
    kova = {}
    for t, lo, hi, op, cl, v in m1:
        k = t - t % H4
        if k + H4 > simdi:
            continue
        if k not in kova:
            kova[k] = [k, lo, hi, op, cl, v]
        else:
            b = kova[k]
            b[1], b[2], b[4], b[5] = min(b[1], lo), max(b[2], hi), cl, b[5] + v
    return [kova[k] for k in sorted(kova)]

# ---------- STRATEJİLER ----------
def ema(x, n):
    a, e, out = 2 / (n + 1), x[0], []
    for v in x:
        e += a * (v - e)
        out.append(e)
    return out

def rsi(x, n=14):
    out, g, l = [50.0], 0.0, 0.0
    for i in range(1, len(x)):
        d = x[i] - x[i - 1]
        g += (max(d, 0) - g) / n
        l += (max(-d, 0) - l) / n
        out.append(100.0 if l == 0 else 100 - 100 / (1 + g / l))
    return out

def sinyaller(s, b):
    """Her 4 saatlik mum için True/False. Yalnızca o mum ve öncesini kullanır."""
    n = len(b)
    hi, cl, vol = [x[2] for x in b], [x[4] for x in b], [x[5] for x in b]
    out = [False] * n
    if n < 210:
        return out
    e200 = ema(cl, 200)
    def hacim_ok(i):
        return vol[i] > s.get("hacim", 1) * sum(vol[i - 20:i]) / 20
    if s["aile"] == "trend":
        f, y = ema(cl, s["hizli"]), ema(cl, s["yavas"])
        for i in range(200, n):
            out[i] = f[i] > y[i] and f[i - 1] <= y[i - 1] and cl[i] > e200[i] and hacim_ok(i)
    elif s["aile"] == "kirilim":
        for i in range(200, n):
            out[i] = cl[i] > max(hi[i - s["n"]:i]) and cl[i] > e200[i] and hacim_ok(i)
    elif s["aile"] == "geri_cekilme":
        r = rsi(cl)
        for i in range(200, n):
            out[i] = cl[i] > e200[i] and r[i - 1] < s["rsi"] <= r[i]
    elif s["aile"] == "dusen_trend_kirma":
        k = 3
        tepe = [i for i in range(k, n - k) if hi[i] == max(hi[i - k:i + k + 1])]
        j, gorulen = 0, []
        for i in range(200, n):
            while j < len(tepe) and tepe[j] + k <= i:   # tepe ancak k mum sonra bilinir
                gorulen.append(tepe[j]); j += 1
            yakin = [p for p in gorulen[-6:] if p >= i - s["n"]]
            if len(yakin) < 2:
                continue
            a, c = yakin[-2], yakin[-1]
            if hi[c] >= hi[a]:
                continue
            egim = (hi[c] - hi[a]) / (c - a)
            cizgi = lambda x: hi[c] + egim * (x - c)
            out[i] = cl[i - 1] <= cizgi(i - 1) and cl[i] > cizgi(i) and hacim_ok(i)
    return out

def tum_varyantlar():
    stoplar, hacimler = [0.03, 0.04, 0.05, 0.07], [1.0, 1.3, 1.6, 2.0]
    v = []
    for st in stoplar:
        for h in hacimler:
            v += [{"aile": "trend", "hizli": f, "yavas": y, "hacim": h, "stop": st}
                  for f in (8, 13, 20, 30) for y in (50, 80, 100, 150)]
            v += [{"aile": "kirilim", "n": n, "hacim": h, "stop": st} for n in (20, 30, 40, 60, 90)]
            v += [{"aile": "dusen_trend_kirma", "n": n, "hacim": h, "stop": st} for n in (40, 60, 90, 120)]
        v += [{"aile": "geri_cekilme", "rsi": r, "stop": st} for r in (30, 35, 40, 45)]
    return v

def kimlik(s):
    return "|".join(f"{k}={s[k]}" for k in sorted(s))

# ---------- GEÇMİŞ TESTİ ----------
def islemler(s, b, sinyal, gecikme=0):
    sonuc, i, n, st = [], 200, len(b), s["stop"]
    while i < n - 1 - gecikme:
        if not sinyal[i]:
            i += 1; continue
        g = i + 1 + gecikme
        giris = b[g][3] * (1 + TEST_KAYMA)
        stop, cikis, j = giris * (1 - st), None, g
        while j < n:
            _, lo, _, op, cl, _ = b[j]
            if lo <= stop:
                cikis = min(op, stop); break
            if j - g >= MAX_BAR:
                cikis = cl; break
            stop = max(stop, cl * (1 - st))
            j += 1
        if cikis is None:
            break
        net = cikis * (1 - TEST_KAYMA) / giris - 1 - 2 * KOMISYON
        sonuc.append((b[g][0], b[j][0], net / (st + 2 * KOMISYON + 2 * KAYMA)))   # R: risk katı
        i = j + 1
    return sonuc

def olc(tr):
    kar = sum(r for *_, r in tr if r > 0)
    zarar = -sum(r for *_, r in tr if r < 0)
    top = tepe = 1.0; dd = 0.0
    for _, _, r in sorted(tr, key=lambda x: x[1]):
        top *= 1 + RISK_ISLEM * r
        tepe = max(tepe, top)
        dd = max(dd, 1 - top / tepe)
    return {"adet": len(tr), "toplam": kar - zarar, "pf": kar / zarar if zarar else 0.0, "dusus": dd}

def sina(s, veri, bol):
    """Kapılar. (geçti mi, sebep, özet)"""
    tr, gec = [], []
    for b in veri.values():
        sg = sinyaller(s, b)
        tr += islemler(s, b, sg)
        gec += islemler(s, b, sg, gecikme=1)
    ilk = min(b[200][0] for b in veri.values() if len(b) > 210)
    ar = [t for t in tr if t[1] < bol]
    a = olc(ar)
    dilim = (bol - ilk) / 3
    arti = sum(1 for k in range(3)
               if olc([t for t in ar if ilk + k * dilim <= t[0] < ilk + (k + 1) * dilim])["toplam"] > 0)
    if a["adet"] < 90: return False, "işlem sayısı az", a
    if arti < 2 or a["toplam"] <= 0: return False, "dönemlerde tutarsız", a
    if a["pf"] < 1.2 or a["dusus"] > 0.08: return False, "kazanç/kayıp zayıf", a
    # gizli %25: yalnızca araştırmayı geçenler için açılır
    gz = [t for t in tr if t[0] >= bol]
    g = olc(gz)
    if g["adet"] < 30 or len(tr) < 120: return False, "gizli dönemde işlem az", g
    if g["pf"] < 1.2 or g["dusus"] > 0.08: return False, "gizli sınavda kaldı", g
    if olc([t for t in gec if t[0] >= bol])["toplam"] <= 0: return False, "geç girişte zarar", g
    if olc(sorted(gz, key=lambda t: t[2])[:-3])["toplam"] <= 0: return False, "kâr 3 şanslı işleme bağlı", g
    return True, "geçti", g

def arastir(d, veri):
    if not d.get("bol"):
        ilk = min(b[0][0] for b in veri.values())
        d["bol"] = int(ilk + 0.75 * (time.time() - ilk))
    yeni = [s for s in tum_varyantlar() if kimlik(s) not in d["denenen"]]
    random.shuffle(yeni)
    for s in yeni[:HAFTALIK_DENEME]:
        ok, sebep, oz = sina(s, veri, d["bol"])
        d["denenen"][kimlik(s)] = sebep
        if ok:
            d["onayli"].append({**s, "onay_t": int(time.time()), "kimlik": kimlik(s), "pf": round(oz["pf"], 2),
                                "dusus": round(oz["dusus"], 3), "durduruldu": False, "sonuclar": []})
    d["son_arastirma"] = time.time()

# ---------- SANAL İŞLEM + RİSK DUVARI ----------
def yaz(ad, satir):
    os.makedirs("kayit", exist_ok=True)
    yol = f"kayit/{ad}.csv"
    yeni = not os.path.exists(yol)
    with open(yol, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=satir.keys())
        if yeni: w.writeheader()
        w.writerow(satir)

def zaman(t):
    return datetime.fromtimestamp(t, TR).strftime("%d.%m.%Y %H:%M")

def kapat(d, p, fiyat, t, neden):
    satis = fiyat * (1 - KAYMA)
    gelir = p["adet"] * satis * (1 - KOMISYON)
    kz = gelir - p["maliyet"]
    d["nakit"] += gelir
    d["acik"].remove(p)
    yaz("islemler", {"coin": p["coin"], "strateji": p["kimlik"], "giris_zamani": zaman(p["t"]),
                     "cikis_zamani": zaman(t), "giris": p["giris"], "cikis": round(satis, 6),
                     "kar_zarar_usd": round(kz, 2), "neden": neden})
    for s in d["onayli"]:
        if s["kimlik"] == p["kimlik"]:
            s["sonuclar"] = (s["sonuclar"] + [kz / p["risk"]])[-20:]
            if len(s["sonuclar"]) == 20 and sum(s["sonuclar"]) < 0:
                s["durduruldu"] = True

def cikislar(d, saatlik):
    for p in list(d["acik"]):
        for t, lo, hi, op, cl, v in saatlik.get(p["coin"], []):
            if t <= p["son"]:
                continue
            p["son"] = t
            if lo <= p["stop"]:
                kapat(d, p, min(op, p["stop"]), t + H, "stop"); break
            if t + H - p["t"] >= 45 * 86400:
                kapat(d, p, cl, t + H, "45 gün doldu"); break
            if (t + H) % H4 == 0:
                p["stop"] = max(p["stop"], cl * (1 - p["stop_oran"]))

def varlik(d):
    return d["nakit"] + sum(p["adet"] * d["fiyat"].get(p["coin"], p["giris"]) for p in d["acik"])

def kilitler(d, simdi):
    v = varlik(d)
    g = datetime.fromtimestamp(simdi, timezone.utc)
    for ad, anahtar in (("gun", g.strftime("%F")), ("hafta", g.strftime("%G-%V"))):
        if d.get(ad, [None])[0] != anahtar:
            d[ad] = [anahtar, v]
    d["zirve"] = max(d["zirve"], v)
    if v <= d["zirve"] * (1 - DUR_DUSUS) and not os.path.exists("STOP"):
        with open("STOP", "w") as f:
            f.write("Zirveden %5 düşüş. İnceleyip bu dosyayı silene kadar yeni alım yok.\n")
        d["zirve_sifirla"] = True
    elif d.pop("zirve_sifirla", False) and not os.path.exists("STOP"):
        d["zirve"] = v          # kullanıcı STOP dosyasını sildi
    if os.path.exists("STOP"): return "acil stop"
    if v <= d["gun"][1] * (1 - GUN_KILIT): return "günlük %1 zarar kilidi"
    if v <= d["hafta"][1] * (1 - HAFTA_KILIT): return "haftalık %2,5 zarar kilidi"
    return None

def girisler(d, saatlik, t):
    """t: yeni 4 saatlik mumun açılışı. Karar yalnızca t'den önceki mumlarla verilir,
    alış t saatinin açılış fiyatından yapılır (geçmiş testiyle aynı kural)."""
    for coin, m1 in saatlik.items():
        simdiki = next((m for m in m1 if m[0] == t), None)
        b = dort_saat([m for m in m1 if m[0] < t], t)
        if not simdiki or len(b) < 210 or b[-1][0] != t - H4:
            continue
        for s in d["onayli"]:
            if s["durduruldu"] or t < s.get("onay_t", 0) or not sinyaller(s, b)[-1]:
                continue
            v = varlik(d)
            aile = sum(p["risk"] for p in d["acik"] if p["aile"] == s["aile"])
            toplam = sum(p["risk"] for p in d["acik"])
            risk = v * RISK_ISLEM
            neden = kilitler(d, t)
            if not neden:
                if any(p["coin"] == coin for p in d["acik"]): neden = "bu coinde açık işlem var"
                elif len(d["acik"]) >= MAX_ACIK: neden = "en fazla 4 açık işlem"
                elif aile + risk > v * RISK_AILE * 1.01: neden = "aynı ailenin risk limiti dolu"
                elif toplam + risk > v * RISK_TOPLAM * 1.01: neden = "toplam risk limiti dolu"
            fiyat = simdiki[3] * (1 + KAYMA)
            tutar = min(risk / (s["stop"] + 2 * KOMISYON + 2 * KAYMA), d["nakit"] / (1 + KOMISYON))
            if not neden and tutar < 10: neden = "nakit yetersiz"
            if neden:
                yaz("atlanan", {"zaman": zaman(t), "coin": coin, "strateji": s["kimlik"], "fiyat": fiyat, "neden": neden})
                continue
            d["nakit"] -= tutar * (1 + KOMISYON)
            d["acik"].append({"coin": coin, "kimlik": s["kimlik"], "aile": s["aile"], "t": t,
                              "son": t - H, "giris": fiyat, "adet": tutar / fiyat,
                              "maliyet": tutar * (1 + KOMISYON), "risk": risk,
                              "stop_oran": s["stop"], "stop": fiyat * (1 - s["stop"])})

def ilerle(d, saatlik):
    """Son çalışmadan bu yana kapanan her saati sırayla işler (GitHub geç çalışsa da)."""
    saatler = sorted({m[0] for m1 in saatlik.values() for m in m1})
    if not saatler:
        return
    son = d.get("islenen") or saatler[-1] - H
    for t in [x for x in saatler if x > son]:
        if t % H4 == 0:
            girisler(d, saatlik, t)
        bu = {c: [m for m in m1 if m[0] == t] for c, m1 in saatlik.items()}
        cikislar(d, bu)
        d["fiyat"].update({c: m[0][4] for c, m in bu.items() if m})
        kilitler(d, t + H)
        d["islenen"] = t

# ---------- RAPOR ----------
def rapor(d, simdi):
    v = varlik(d)
    r = ["# Bot Raporu (SANAL PARA)", f"Son güncelleme: {zaman(simdi)}", "",
         f"**Sanal hesap:** {v:,.2f} USD (başlangıç {BASLANGIC:,.0f} USD, fark {v - BASLANGIC:+,.2f} USD)",
         f"**Yeni alım:** {kilitler(d, simdi) or 'açık'}", "", "## Açık işlemler"]
    r += [f"- {p['coin']}: alış {p['giris']:.4f}, stop {p['stop']:.4f}" for p in d["acik"]] or ["- Yok"]
    r += ["", "## Sınavı geçen stratejiler"]
    r += [f"- {s['kimlik']} (kazanç/kayıp {s['pf']}, en büyük düşüş %{s['dusus']*100:.1f})"
          + (" — DURDURULDU" if s["durduruldu"] else "") for s in d["onayli"]] or \
         ["- Henüz yok. Bot bu durumda işlem AÇMAZ."]
    r += ["", "## Araştırma", f"Denenen strateji: {len(d['denenen'])} / {len(tum_varyantlar())}"]
    say = {}
    for x in d["denenen"].values():
        say[x] = say.get(x, 0) + 1
    r += [f"- {k}: {n}" for k, n in sorted(say.items(), key=lambda x: -x[1])]
    r += ["", "> Çok deneme yapıldıkça bazı stratejiler sınavı sırf şansla geçebilir. Asıl sınav sanal işlemlerdir.",
          "> Bu bir yatırım tavsiyesi değildir. Ayrıntılar `kayit/` klasöründe."]
    with open("RAPOR.md", "w", encoding="utf-8") as f:
        f.write("\n".join(r) + "\n")

def calistir():
    simdi = int(time.time())
    d = {"nakit": BASLANGIC, "zirve": BASLANGIC, "acik": [], "onayli": [], "denenen": {},
         "gorulen": [], "fiyat": {}, "son_arastirma": 0}
    if os.path.exists("durum.json"):
        with open("durum.json", encoding="utf-8") as f:
            d.update(json.load(f))
    if simdi - d["son_arastirma"] > 7 * 86400 - H:
        arastir(d, {c: dort_saat(mumlar_1s(c, 1095), simdi) for c in COINLER})
        simdi = int(time.time())
    bosluk = (simdi - d.get("islenen", simdi)) // 86400
    saatlik = {c: mumlar_1s(c, max(50, bosluk + 45)) for c in COINLER}
    ilerle(d, saatlik)
    rapor(d, simdi)
    with open("durum.json", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)

if __name__ == "__main__":
    calistir()
