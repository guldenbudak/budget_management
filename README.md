# Bütçe Takip — Ev ve Bireysel Gelir-Gider Takibi

Django ile yazılmış, hem kişisel hem de ev (ortak) bütçesi tutmaya yarayan bir gelir-gider
takip uygulaması. Her kullanıcı kendi kişisel bütçesini görür; isteyen bir "Ev" bütçesi açıp
davet koduyla başkalarını (ev arkadaşı, eş, aile) aynı bütçeye dahil edebilir.

---

## Kurulum

```bash
# 1. Depoyu klonla
git clone <repo-adresi>
cd budget_management

# 2. Sanal ortam oluştur ve etkinleştir
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

# 3. Bağımlılıkları kur
pip install -r requirements.txt

# 4. Ortam değişkenlerini ayarla
cp .env.example .env
# .env dosyasını açıp SECRET_KEY değerini doldur. Yeni key üretmek için:
#   python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"

# 5. Veritabanını oluştur
python manage.py migrate

# 6. Yönetici hesabı aç (admin paneline girmek için)
python manage.py createsuperuser

# 7. Sunucuyu başlat
python manage.py runserver
```

Uygulama: http://127.0.0.1:8000/ · Admin paneli: http://127.0.0.1:8000/admin/

### Ortam değişkenleri

| Değişken     | Açıklama                                                                          | Örnek          |
|--------------|-----------------------------------------------------------------------------------|----------------|
| `SECRET_KEY` | Django'nun kriptografik imzalama anahtarı. Gizli tutulmalı, repoya girmez.        | `snk@$#9i9...` |
| `DEBUG`      | Geliştirme modu. `.env`'den metin geldiği için `== 'True'` ile bool'a çevriliyor. | `True`         |

---

## Veri Modeli

```
User (Django'nun hazır modeli)
 │
 ├── 1:N  Membership  N:1  Budget        (kim hangi bütçenin üyesi, rolü ne)
 │                           │
 │                           ├── 1:N  Category     (Market, Kira, Maaş...)
 │                           └── 1:N  Transaction  (gelir/gider kayıtları)
 │
 └── 1:N  Transaction.created_by          (işlemi kim girdi)
```

Merkezde **Budget** var. Bireysel ve ev bütçesi için ayrı model yok; fark tek bir
`kind` alanında. Böylece iki ayrı sistem yazmak yerine tek model yetiyor.

### Budget

| Alan          | Tip                            | Not                                                 |
|---------------|--------------------------------|-----------------------------------------------------|
| `name`        | CharField(100)                 | Bütçenin adı                                        |
| `kind`        | CharField(10)                  | `personal` / `household`                            |
| `owner`       | FK → User, CASCADE             | Bütçeyi açan kişi                                   |
| `members`     | M2M → User, through=Membership | Üyeler                                              |
| `invite_code` | CharField(8), unique           | `save()` içinde `secrets.token_hex(4)` ile üretilir |
| `created_at`  | DateTimeField                  | `auto_now_add`                                      |

`is_owner(user)` metodu: bu kullanıcı bütçenin sahibi mi?

### Membership

| Alan        | Tip                  | Not                |
|-------------|----------------------|--------------------|
| `user`      | FK → User, CASCADE   |                    |
| `budget`    | FK → Budget, CASCADE |                    |
| `role`      | CharField(10)        | `owner` / `member` |
| `joined_at` | DateTimeField        | `auto_now_add`     |

`UniqueConstraint(user, budget)`: aynı kişi aynı bütçeye iki kez üye olamaz.

### Category

| Alan     | Tip                  | Not                             |
|----------|----------------------|---------------------------------|
| `budget` | FK → Budget, CASCADE | Her bütçenin kendi kategorileri |
| `name`   | CharField(50)        | Market, Kira, Maaş...           |
| `kind`   | CharField(10)        | `income` / `expense`            |

Bütçe açılınca signal 9 varsayılan kategori ekler (6 gider + 3 gelir).

### Transaction

| Alan          | Tip                         | Not                                       |
|---------------|-----------------------------|-------------------------------------------|
| `budget`      | FK → Budget, **CASCADE**    | Bütçe silinirse işlemler de gider         |
| `category`    | FK → Category, **RESTRICT** | Dolu kategori tek başına silinemez        |
| `created_by`  | FK → User, **SET_NULL**     | Kullanıcı hesabını silebilir, kayıt kalır |
| `kind`        | CharField(10)               | `income` / `expense`                      |
| `amount`      | DecimalField(12, 2)         | Para için float değil Decimal             |
| `date`        | DateField                   | İşlemin olduğu gün                        |
| `description` | CharField(200), blank       | İsteğe bağlı                              |
| `created_at`  | DateTimeField               | Kaydın girildiği an                       |

`Meta.ordering = ['-date', '-created_at']` — en yeni üstte.
`can_edit(user)` metodu: işlemi ekleyen kişi veya bütçe sahibi mi?

### Ortak seçenek sınıfı

`MoneyKind` (`income` / `expense`) modül seviyesinde tanımlı; `Category` ve
`Transaction` aynı listeyi paylaşıyor. `Budget.Kind` (`personal` / `household`)
ise sadece bütçeyi ilgilendirdiği için modelin içinde.

---

## Soruların Cevapları

### Neden her şeyi tek app'e değil de `accounts` ve `finance` diye ikiye ayırdık?

İki farklı alan oldukları için. `accounts` "kimsin" sorusuyla ilgileniyor — giriş,
çıkış, kayıt. `finance` ise parayla ilgili her şeyle: bütçeler, işlemler, üyelikler,
raporlar. Aynı şey olmadıkları için aynı yerde durmaları gerekmiyor.

Pratik faydası iki tane:

- Bir şeyi ararken nereye bakacağımı biliyorum. Giriş hatası varsa `accounts`.
- `accounts` tek başına taşınabilir; `finance`'a bağımlı değil.

Dürüst olmak gerekirse bu boyutta bir projede tek app de çalışırdı — sadece dokuz
sayfa var. Fayda proje büyüdükçe ortaya çıkıyor.

### `category` alanında `on_delete` olarak ne seçtin? Bir kategoriyi silince eski harcamalar ne olmalı?

**`RESTRICT` seçtim.** Dört seçeneği de değerlendirdim:

| Seçenek    | Ne olurdu                                                                    | Neden seçmedim                                                                                                         |
|------------|------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------|
| `CASCADE`  | Kategori silinince harcamalar da silinir                                     | Para kaydı kaybolur, kabul edilemez                                                                                    |
| `SET_NULL` | Harcama kalır ama kategorisiz olur                                           | "250 TL, —" — para nereye gitti belli olmaz, raporda boş grup çıkar                                                    |
| `PROTECT`  | Dolu kategori silinemez                                                      | **Denedim:** bütçeyi ve kullanıcıyı silmeyi de engelledi. Aşama 4'te "sahip bütçeyi silebilir" isteniyordu, çalışmazdı |
| `RESTRICT` | Dolu kategori tek başına silinemez, ama bütçeyle birlikte giderse izin verir | **Seçtiğim**                                                                                                           |

Mantığı şu: kategoriyi **tek başına** silmek sorun, çünkü işlemler ortada kalır ve
paranın nereye gittiği anlaşılmaz. Ama **bütçeyi** silmek sorun değil, çünkü işlemler
de aynı anda gidiyor, geride anlamsız kayıt kalmıyor.

Not: `created_by` alanında `SET_NULL` seçtim — mantık farklı. Kişi kendi hesabını
silebilmeli, ama girdiği harcama kaydı bütçede kalmalı.

### Başkasının bütçesine erişimde neden 403 değil de 404 döndürüyoruz?

**403**, kullanıcı giriş yapmış ve bütçeyi görebiliyor ama bir değişiklik yapmaya
yetkisi yok demek — işlemi o eklememiş, bütçenin sahibi de değil. "Veri var ama
düzenleme yetkin yok."

**404** ise kullanıcı giriş yapmış ama o bütçenin **üyesi değil**. URL'den deneme
yapıyor olabilir. 403 deseydik ona bilgi vermiş olurduk: "bu bütçe gerçekten var."
Numaraları sırayla deneyip kaç bütçe olduğunu çıkarabilirdi. Güvenlik açısından
zararlı olduğu için "böyle bir şey yok" diyoruz.

Kısaca: **bilmemesi gerekene 404, bilmesi gereken ama yetkisi olmayana 403.**
Zaten listede gördüğü bir şeyi saklamanın anlamı yok; hiç bilmediği bir şeyi
doğrulamanın da.

(Giriş yapmamış kişi zaten 404 görmez — `@login_required` onu giriş sayfasına
yönlendirir, view'a hiç ulaşamaz.)

### Üyelik durumları: zaten üye olan kodu tekrar girerse / yanlış kod / ayrılan kişinin işlemleri

**Zaten üye olduğu bütçenin kodunu tekrar girerse:** "Bu bütçeye zaten üyesin" diye
bir bilgi mesajı alır, sayfa çökmez. `get_or_create` ikinci üyelik kaydını hiç
oluşturmuyor. Kontrol koymasaydık `UniqueConstraint` devreye girer, `IntegrityError`
fırlatılır ve kullanıcı hata sayfası görürdü.

**Yanlış kod girilirse:** Form hatası alır — "Böyle bir davet kodu yok". Bu mesaj
kutunun altında kırmızı görünür, sayfa yine çökmez. Kişisel bütçenin koduyla
katılmaya çalışırsa da ayrı bir mesaj alır.

**Ayrılan kişinin işlemleri:** Aynı şekilde kalmaya devam eder, ismiyle birlikte.
Silseydik bütçede açık oluşurdu — harcama yapılmış ama kaydı yok. Kalan üyeler
hesaplaşırken o veriye ihtiyaç duyar. İsmi de silmedim, çünkü "kim harcadı" bilgisi
kaydın parçası; Aşama 5'teki üye bazında rapor da ona dayanıyor.

Ayrı bir durum: kullanıcı **hesabını tamamen silerse** isim gerçekten gitmeli. Onu
`created_by = SET_NULL` ile çözdüm. Bütçeden ayrılmak hesap silmek değil.

---

## Ekran Görüntüleri

![Kayıt ol ekranı](docs/01-kayit.png)

![Giriş yap ekranı](docs/02-giris.png)

![Panel ekranı](docs/03-panel.png)

![Bütçe detay ekranı](docs/04-butce-detay.png)

![Üyeler](docs/05-uyeler.png)

![İşlem ekleme ekranı](docs/06-islem-ekle.png)

![Kodla katıl ekranı](docs/07-kodla-katil.png)

## Testler

```bash
python manage.py test
```

`finance/tests.py` içinde 6 test var:

1. **`test_anonymous_user_redirected_to_login`** — Giriş yapmamış biri panele
   gitmeye çalışırsa login sayfasına yönlendirilmeli; dashboard'u kimse
   giriş yapmadan göremez.

2. **`test_new_user_gets_personal_budget`** — Kullanıcı kayıt olduğu anda
   kişisel bütçesi açılmalı ve içine 9 kategori eklenmeli.

3. **`test_non_member_cannot_see_budget`** — Üyesi olmadığın bir bütçeye
   girmeye çalışınca 404 alırsın. Bilerek 403 değil 404 veriyoruz: id'leri
   tek tek deneyerek hangi bütçenin kime ait olduğunu anlamasın diye.

4. **`test_member_cannot_delete_others_transaction`** — Üye, başkasının
   işlemini silemez ve 403 alır. Burada 404 saçma olurdu, çünkü üye o
   bütçenin var olduğunu zaten biliyor; sorun "yok" değil, "yetkin yok".

5. **`test_valid_invite_code_creates_membership`** — Kayıtlı bir kullanıcı
   geçerli davet kodunu girince o ev bütçesine üye oluyor mu kontrol eder.
   Kullanıcı zaten vardır; burada oluşan şey onun bütçeye bağlanmasıdır.

6. **`test_totals_only_count_selected_month`** — Aylar birbirine karışmaz;
   geçen ayın işlemi bu ayın toplamına girmemeli, her ay ayrı hesaplanır.
