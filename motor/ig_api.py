#!/usr/bin/env python3
"""Instagram Graph API (Instagram Login) ile @pagit2023 istatistiklerini çeker.

Kurulum: token'ı motor/.ig_token dosyasına tek satır olarak yapıştır (ASLA paylaşma, zip'leme).
Kullanım (klasörün kökünden):
  python motor/ig_api.py cek [gun=28]   -> istatistikler/api/YYYY-AA-GG_medya.csv + _hesap.json
  python motor/ig_api.py yenile         -> 60 günlük token'ı yeniler (en az 24 saatlik token gerekir)
  python motor/ig_api.py test           -> bağlantıyı ve hesabı kontrol eder
Yalnız standart kütüphane kullanır.
"""
import csv, datetime as dt, json, os, sys, time, urllib.error, urllib.parse, urllib.request

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOKEN_DOSYA = os.path.join(KOK, 'motor', '.ig_token')
VER = os.environ.get('IG_API_VERSION', 'v27.0')
IG_ID_DOSYA = os.path.join(KOK, 'motor', '.ig_user_id')

def api_kok():
    # Instagram girişli token'lar 'IG' ile başlar; Birleşik giriş/sistem kullanıcısı token'ları 'EAA' ile başlar.
    return f'https://graph.instagram.com/{VER}' if token().startswith('IG') else f'https://graph.facebook.com/{VER}'
REELS_M = ['views', 'reach', 'likes', 'comments', 'shares', 'saved', 'total_interactions',
           'ig_reels_avg_watch_time', 'ig_reels_video_view_total_time', 'reels_skip_rate', 'reposts']
FEED_M = ['views', 'reach', 'likes', 'comments', 'shares', 'saved', 'total_interactions', 'follows', 'profile_visits']
HESAP_M = ['reach', 'views', 'total_interactions', 'accounts_engaged', 'follows_and_unfollows', 'profile_links_taps']

_TOKEN_CACHE = None


def token():
    global _TOKEN_CACHE
    if _TOKEN_CACHE:
        return _TOKEN_CACHE
    t = os.environ.get('IG_TOKEN')
    if not t and os.path.exists(TOKEN_DOSYA):
        with open(TOKEN_DOSYA, encoding='utf-8') as f:
            t = f.read().strip()
    if not t: sys.exit(f'Token yok. {TOKEN_DOSYA} dosyasına token yapıştır.')
    _TOKEN_CACHE = t
    return t


def get(path, **p):
    if path.startswith('http') and '?' in path:   # sayfalama bağlantısı zaten parametreli gelir
        url = path + ('&' + urllib.parse.urlencode(p) if p else '')
    else:
        p['access_token'] = token()
        url = (path if path.startswith('http') else f'{api_kok()}/{path.lstrip("/")}') + '?' + urllib.parse.urlencode(p)
    for deneme in range(3):
        try:
            with urllib.request.urlopen(url, timeout=30) as r: return json.loads(r.read())
        except urllib.error.HTTPError as e:
            ham = e.read() or b'{}'
            try:
                hata = json.loads(ham).get('error', {})
            except ValueError:
                hata = {}
            if e.code >= 500 and deneme < 2: time.sleep(2); continue
            raise RuntimeError(f"{hata.get('code')} {hata.get('message', e)}")
        except urllib.error.URLError as e:
            if deneme < 2: time.sleep(2); continue
            raise RuntimeError(f"ağ hatası: {e.reason}")
    raise RuntimeError('istek başarısız')

def insights(obj_id, metrikler, **ek):
    """Önce hepsini birlikte dener; hata olursa tek tek (desteklenmeyen metrik atlanır)."""
    def oku(js):
        out = {}
        for d in js.get('data', []):
            v = d.get('total_value', {}).get('value') if 'total_value' in d else (d.get('values') or [{}])[-1].get('value')
            out[d['name']] = v
        return out
    try: return oku(get(f'{obj_id}/insights', metric=','.join(metrikler), **ek)), []
    except RuntimeError: pass
    sonuc, atlanan = {}, []
    for m in metrikler:
        try: sonuc.update(oku(get(f'{obj_id}/insights', metric=m, **ek)))
        except RuntimeError as e: atlanan.append(f'{m}: {e}')
    return sonuc, atlanan

def hesap():
    """@pagit2023'ün Instagram kimliğini ve temel bilgilerini döndürür (iki token türü için)."""
    alanlar = 'username,followers_count,follows_count,media_count'
    if token().startswith('IG'):
        me = get('me', fields='user_id,' + alanlar); me['ig_id'] = me.get('user_id') or me.get('id'); return me
    ig_id = os.environ.get('IG_USER_ID') or ''
    if not ig_id and os.path.exists(IG_ID_DOSYA):
        with open(IG_ID_DOSYA, encoding='utf-8') as f:
            ig_id = f.read().strip()
    if not ig_id:
        try:   # sayfa üzerinden bağlı hesap
            for s_ in get('me/accounts', fields='instagram_business_account{id,username}').get('data', []):
                if s_.get('instagram_business_account'): ig_id = s_['instagram_business_account']['id']; break
        except RuntimeError: pass
    if not ig_id:
        try:   # sistem kullanıcısı / işletme portföyü üzerinden
            for a in get('me', fields='instagram_accounts{id,username}').get('instagram_accounts', {}).get('data', []):
                ig_id = a['id']; break
        except RuntimeError: pass
    if not ig_id:
        sys.exit('Instagram hesap kimliği bulunamadı. Uygulama panelindeki hesap satırında görünen Instagram ID\'yi motor/.ig_user_id dosyasına yaz.')
    with open(IG_ID_DOSYA, 'w', encoding='utf-8') as f:
        f.write(ig_id)
    me = get(ig_id, fields=alanlar); me['ig_id'] = ig_id; return me

def cek(gun=28):
    bugun = dt.date.today().isoformat()
    hedef = os.path.join(KOK, 'istatistikler', 'api'); os.makedirs(hedef, exist_ok=True)
    me = hesap()
    print(f"@{me.get('username')} · takipçi {me.get('followers_count')} · gönderi {me.get('media_count')}")
    # medya listesi
    medya, url = [], f"{me['ig_id']}/media"
    p = dict(fields='id,caption,media_type,media_product_type,permalink,timestamp,like_count,comments_count', limit=50)
    sinir = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=max(gun, 90))
    while url:
        js = get(url, **p); p = {}
        for m in js.get('data', []):
            if dt.datetime.fromisoformat(m['timestamp'].replace('+0000', '+00:00')) < sinir: url = None; break
            medya.append(m)
        else:
            url = js.get('paging', {}).get('next')
    satirlar, atlananlar = [], {}
    for m in medya:
        reels = m.get('media_product_type') == 'REELS'
        ins, atl = insights(m['id'], REELS_M if reels else FEED_M)
        if atl: atlananlar[m['id']] = atl
        wt = ins.get('ig_reels_avg_watch_time')
        viewers = ins.get('reach') or 0
        satir = {
            'tarih': m['timestamp'][:16].replace('T', ' '), 'tur': m.get('media_product_type'), 'id': m['id'],
            'baslik': (m.get('caption') or '').split('\n')[0][:80], 'link': m.get('permalink'),
            'goruntulenme': ins.get('views'), 'erisim': ins.get('reach'), 'begeni': ins.get('likes', m.get('like_count')),
            'yorum': ins.get('comments', m.get('comments_count')), 'paylasim': ins.get('shares'), 'kaydetme': ins.get('saved'),
            'etkilesim': ins.get('total_interactions'), 'yeniden_paylasim': ins.get('reposts'),
            'ort_izlenme_sn': round(wt / 1000, 1) if isinstance(wt, (int, float)) else None,
            'toplam_izlenme_dk': round(ins['ig_reels_video_view_total_time'] / 60000, 1) if isinstance(ins.get('ig_reels_video_view_total_time'), (int, float)) else None,
            'ilk3sn_kaydirma_%': ins.get('reels_skip_rate'),
            'takip': ins.get('follows'), 'profil_ziyaret': ins.get('profile_visits'),
            'kaydetme_orani': round(ins['saved'] / viewers, 4) if viewers and ins.get('saved') is not None else None,
            'paylasim_orani': round(ins['shares'] / viewers, 4) if viewers and ins.get('shares') is not None else None,
            'cekim_zamani': dt.datetime.now().strftime('%Y-%m-%d %H:%M'),
        }
        satirlar.append(satir)
        print(f"  {satir['tarih']} {satir['tur']:<6} görüntülenme={satir['goruntulenme']} kaydetme={satir['kaydetme']} ort={satir['ort_izlenme_sn']}sn kaydırma={satir['ilk3sn_kaydirma_%']}")
    csv_yol = os.path.join(hedef, f'{bugun}_medya.csv')
    if satirlar:
        with open(csv_yol, 'w', newline='', encoding='utf-8-sig') as f:
            w = csv.DictWriter(f, fieldnames=list(satirlar[0].keys())); w.writeheader(); w.writerows(satirlar)
    # hesap düzeyi
    bitis = int(time.time()); bas = bitis - gun * 86400
    hesap_m, atl = insights(me['ig_id'], HESAP_M, period='day', metric_type='total_value', since=bas, until=bitis)
    demo = {}
    for kirilim in ('age', 'gender', 'city'):
        try:
            js = get(f"{me['ig_id']}/insights", metric='follower_demographics', period='lifetime',
                     metric_type='total_value', timeframe='this_month', breakdown=kirilim)
            demo[kirilim] = js.get('data', [{}])[0].get('total_value', {}).get('breakdowns', [{}])[0].get('results')
        except RuntimeError as e:
            demo[kirilim] = f'alınamadı: {e}'
    with open(os.path.join(hedef, f'{bugun}_hesap.json'), 'w', encoding='utf-8') as f:
        json.dump({'hesap': me, 'donem_gun': gun, 'hesap_metrikleri': hesap_m, 'takipci_demografi': demo,
                   'atlanan_metrikler': {'hesap': atl, 'medya': atlananlar}, 'cekim_zamani': dt.datetime.now().isoformat(timespec='minutes')},
                  f, ensure_ascii=False, indent=2)
    print(f'Kaydedildi: {csv_yol} ({len(satirlar)} içerik) ve {bugun}_hesap.json')
    if atlananlar or atl: print('Not: bazı metrikler bu içerik/hesap için verilmedi; ayrıntı _hesap.json içinde.')

def yenile():
    global _TOKEN_CACHE
    if not token().startswith('IG'): print('Bu token (Birleşik giriş / sistem kullanıcısı) süresiz; yenileme gerekmiyor.'); return
    js = get('https://graph.instagram.com/refresh_access_token', grant_type='ig_refresh_token')
    yeni = js['access_token']
    tmp = f'{TOKEN_DOSYA}.tmp.{os.getpid()}'
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write(yeni)
    os.replace(tmp, TOKEN_DOSYA)
    _TOKEN_CACHE = yeni
    print(f"Token yenilendi, {int(js.get('expires_in', 0)) // 86400} gün geçerli.")

if __name__ == '__main__':
    k = sys.argv[1] if len(sys.argv) > 1 else 'test'
    if k == 'cek': cek(int(sys.argv[2]) if len(sys.argv) > 2 else 28)
    elif k == 'yenile': yenile()
    elif k == 'test': print(json.dumps(hesap(), ensure_ascii=False, indent=2))
    else: print(__doc__)
