#!/usr/bin/env python3
"""@pagit2023 yorum -> DM botu (ManyChat yerine; ücretsiz, kotasız).

Instagram'ın resmi "private reply" uç noktasını kullanır: yorum yapan kişiye, yorumdan sonraki
7 gün içinde bir kez DM atılabilir. Bot yorumları okur, anahtar kelimeyi (ör. KOMUT) bulur,
DM'i gönderir ve yoruma kısa bir herkese açık cevap yazar. Cevap verilmiş yorum bir daha işlenmez
(durum dosyası yok; "işlendi" bilgisi Instagram'daki kendi cevabımızdır).

Ayar: otomasyon/kampanyalar.json
Kullanım (klasörün kökünden):
  python motor/dm_bot.py kontrol                    -> hesap, kampanyalar, bekleyen yorum sayısı (hiçbir şey göndermez)
  python motor/dm_bot.py calistir --deneme          -> ne yapılacağını sayar, göndermez
  python motor/dm_bot.py calistir --yalniz <kullanici>   -> yalnız o kişinin yorumunu işler (test)
  python motor/dm_bot.py calistir [--dongu N --aralik SN --sinir K]
  python motor/dm_bot.py rapor                      -> kampanya başına KOMUT / DM / yedek cevap sayıları
Kayıtlara kullanıcı adı yazılmaz (GitHub Actions kayıtları herkese açık).
"""
import datetime as dt, hashlib, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ig_api  # noqa: E402

AYAR = os.path.join(ig_api.KOK, 'otomasyon', 'kampanyalar.json')
PENCERE = dt.timedelta(days=7) - dt.timedelta(hours=2)   # private reply sınırı (güvenlik payıyla)
TR = str.maketrans({'ı': 'i', 'ö': 'o', 'ü': 'u', 'ş': 's', 'ç': 'c', 'ğ': 'g', 'â': 'a', 'î': 'i', 'û': 'u'})


def normal(s):
    """Türkçe büyük/küçük harf ve aksanlardan bağımsız karşılaştırma için."""
    return (s or '').replace('İ', 'i').replace('I', 'ı').lower().translate(TR)


def post(path, **p):
    p['access_token'] = ig_api.token()
    veri = urllib.parse.urlencode({k: json.dumps(v, ensure_ascii=False) if isinstance(v, dict) else v
                                   for k, v in p.items()}).encode()
    url = f'{ig_api.api_kok()}/{path.lstrip("/")}'
    for deneme in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=veri, method='POST'), timeout=30) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            ham = e.read() or b'{}'
            try:
                hata = json.loads(ham).get('error', {})
            except ValueError:
                hata = {}
            if e.code >= 500 and deneme < 2: time.sleep(2); continue
            raise RuntimeError(f"{hata.get('code')}/{hata.get('error_subcode', '-')} {hata.get('message', e)}")
        except urllib.error.URLError as e:
            if deneme < 2: time.sleep(2); continue
            raise RuntimeError(f"ağ hatası: {e.reason}")
    raise RuntimeError('istek başarısız')


def zaman(s):
    return dt.datetime.fromisoformat(s.replace('+0000', '+00:00'))


def ayarlar():
    with open(AYAR, encoding='utf-8') as f:
        return json.load(f)


def medya_bul(me, kampanyalar):
    """Kampanyada medya_id yoksa son gönderilerde açıklama metniyle arar."""
    eksik = [k for k in kampanyalar if not k.get('medya_id')]
    if not eksik: return
    js = ig_api.get(f"{me['ig_id']}/media", fields='id,caption,timestamp,permalink', limit=30)
    for k in eksik:
        aranan = normal(k.get('baslik_icerir', ''))
        for m in js.get('data', []):
            if aranan and aranan in normal(m.get('caption')):
                k['medya_id'] = m['id']; k['_yayin'] = m['timestamp']; break


def yorumlar(medya_id, max_sayfa=50):
    out, url = [], f'{medya_id}/comments'
    p = dict(fields='id,text,timestamp,username,from{id,username},replies{id,text,username,from{id}}', limit=50)
    for _ in range(max_sayfa):
        if not url: break
        js = ig_api.get(url, **p); p = {}
        out += js.get('data', [])
        url = js.get('paging', {}).get('next')
    return out


def bizim_cevap(y, me):
    for r in (y.get('replies') or {}).get('data', []):
        if (r.get('from') or {}).get('id') == me['ig_id'] or r.get('username') == me.get('username'):
            return r
    return None


def _anahtar_re(anahtarlar):
    parcalar = [re.escape(normal(a)) for a in anahtarlar if normal(a)]
    return re.compile(r'(?:^|[^a-z0-9])(?:' + '|'.join(parcalar) + ')') if parcalar else None


def eslesir(metin, anahtarlar):
    rx = anahtarlar if isinstance(anahtarlar, re.Pattern) else _anahtar_re(anahtarlar)
    return bool(rx and rx.search(normal(metin)))


def sec(liste, yorum_id):
    return liste[int(hashlib.md5(yorum_id.encode()).hexdigest(), 16) % len(liste)]


def tara(me, k):
    """Kampanyanın yorumlarını sınıflar. Dönen: (bekleyenler, sayaç)."""
    say = dict(eslesen=0, dm_cevapli=0, yedek_cevapli=0, diger_cevapli=0, bekleyen=0, tekrar=0)
    dm_set, yedek_set = set(k['dm_sonrasi_cevaplar']), set(k['yedek_cevaplar'])
    anahtar_rx = _anahtar_re(k['anahtar_kelimeler'])
    tum = sorted(yorumlar(k['medya_id']), key=lambda y: y['timestamp'])
    islenen_kisi, bekleyen = set(), []
    for y in tum:
        kisi = (y.get('from') or {}).get('id') or y.get('username')
        if kisi == me['ig_id'] or y.get('username') == me.get('username'): continue
        if not eslesir(y.get('text'), anahtar_rx): continue
        say['eslesen'] += 1
        c = bizim_cevap(y, me)
        if c:
            islenen_kisi.add(kisi)
            say['dm_cevapli' if c.get('text') in dm_set else 'yedek_cevapli' if c.get('text') in yedek_set else 'diger_cevapli'] += 1
        else:
            bekleyen.append((kisi, y))
    sonuc = []
    for kisi, y in bekleyen:
        if kisi in islenen_kisi: say['tekrar'] += 1; continue   # aynı kişi ikinci kez yazdı
        islenen_kisi.add(kisi); sonuc.append(y)
    say['bekleyen'] = len(sonuc)
    return sonuc, say


def aktif_kampanyalar(me):
    a = ayarlar(); simdi = dt.datetime.now(dt.timezone.utc)
    ks = [k for k in a['kampanyalar'] if k.get('aktif', True)
          and simdi < dt.datetime.fromisoformat(k['bitis'] + 'T23:59:59+03:00')]
    medya_bul(me, ks)
    return a, [k for k in ks if k.get('medya_id')], [k['ad'] for k in ks if not k.get('medya_id')]


def isle(me, a, k, y, deneme):
    """Tek yorum: önce DM, sonra herkese açık cevap. Dönen: 'dm' | 'yedek' | 'hata'."""
    simdi = dt.datetime.now(dt.timezone.utc)
    dm_ok, hata = False, ''
    if a.get('mod', 'dm') == 'dm' and simdi - zaman(y['timestamp']) < PENCERE:
        if deneme: return 'dm'
        if '[BAĞLANTI]' in k['dm_metni']:
            sys.exit(f"{k['ad']}: DM metninde [BAĞLANTI] hâlâ boş. otomasyon/kampanyalar.json'a rehber linkini yazın.")
        try:
            post(f"{me['ig_id']}/messages", recipient={'comment_id': y['id']}, message={'text': k['dm_metni']})
            dm_ok = True
        except RuntimeError as e:
            hata = str(e)
    elif deneme:
        return 'yedek'
    metin = sec(k['dm_sonrasi_cevaplar'] if dm_ok else k['yedek_cevaplar'], y['id'])
    try:
        post(f"{y['id']}/replies", message=metin)
    except RuntimeError as e:
        print(f'    ! herkese açık cevap yazılamadı: {e}'); return 'hata'
    if hata: print(f'    ! DM gitmedi, yedek cevap yazıldı: {hata}')
    return 'dm' if dm_ok else 'yedek'


def calistir(deneme=False, yalniz=None, sinir=40, dongu=1, aralik=60):
    me = ig_api.hesap()
    for tur in range(dongu):
        a, ks, bulunamayan = aktif_kampanyalar(me)
        if bulunamayan and tur == 0: print('Henüz yayında bulunamayan kampanya:', ', '.join(bulunamayan))
        kalan = sinir
        for k in ks:
            bekleyen, say = tara(me, k)
            if yalniz: bekleyen = [y for y in bekleyen if normal(y.get('username')) == normal(yalniz)]
            sonuc = dict(dm=0, yedek=0, hata=0)
            for y in bekleyen[:kalan]:
                sonuc[isle(me, a, k, y, deneme)] += 1
                if not deneme: time.sleep(a.get('bekleme_sn', 2))
            kalan -= min(len(bekleyen), kalan)
            ek = ' (deneme: gönderilmedi)' if deneme else ''
            print(f"[{dt.datetime.now():%H:%M}] {k['ad']}: KOMUT {say['eslesen']}, bekleyen {len(bekleyen)} -> "
                  f"DM {sonuc['dm']}, yedek {sonuc['yedek']}, hata {sonuc['hata']}{ek}")
            if sonuc['hata'] and not sonuc['dm'] and not sonuc['yedek'] and not deneme:
                sys.exit('Hiçbir yorum işlenemedi; izinleri/token\'ı kontrol edin.')
        if tur < dongu - 1: time.sleep(aralik)


def kontrol():
    t = ig_api.token()
    print('Token türü:', 'Instagram girişi (IG...)' if t.startswith('IG') else 'Facebook girişi (EAA...)')
    me = ig_api.hesap()
    print(f"Hesap: @{me.get('username')} (id {me['ig_id']})")
    a, ks, bulunamayan = aktif_kampanyalar(me)
    print('Mod:', a.get('mod'))
    if bulunamayan: print('Yayında bulunamadı:', ', '.join(bulunamayan))
    for k in ks:
        try:
            _, say = tara(me, k)
            print(f"  {k['ad']}: {say}")
        except RuntimeError as e:
            print(f"  {k['ad']}: yorumlar okunamadı -> {e}")
    print('DM izni ancak gerçek bir gönderimle sınanabilir: calistir --yalniz <test_hesabi>')


def rapor():
    me = ig_api.hesap(); a = ayarlar(); medya_bul(me, a['kampanyalar'])
    for k in a['kampanyalar']:
        if not k.get('medya_id'): print(f"{k['ad']}: yayında bulunamadı"); continue
        _, s = tara(me, k)
        print(f"{k['ad']}: KOMUT yorumu {s['eslesen']} · DM giden {s['dm_cevapli']} · yedek cevap {s['yedek_cevapli']} · "
              f"elle cevaplanan {s['diger_cevapli']} · bekleyen {s['bekleyen']} · aynı kişinin tekrarı {s['tekrar']}")


def arg(ad, vars_=None):
    if ad in sys.argv:
        i = sys.argv.index(ad) + 1
        if i < len(sys.argv):
            return sys.argv[i]
    return vars_


if __name__ == '__main__':
    k = sys.argv[1] if len(sys.argv) > 1 else ''
    if k == 'kontrol': kontrol()
    elif k == 'calistir':
        calistir(deneme='--deneme' in sys.argv, yalniz=arg('--yalniz'), sinir=int(arg('--sinir', 40)),
                 dongu=int(arg('--dongu', 1)), aralik=int(arg('--aralik', 60)))
    elif k == 'rapor': rapor()
    else: print(__doc__)
