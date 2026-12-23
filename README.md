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
| `recurring`   | FK → RecurringTransaction, **SET_NULL**, boş olabilir | İşlem bir otomatik kuraldan mı doğdu |
| `recurring_period` | DateField, boş olabilir | Hangi ay için üretildi (hep ayın 1'i) |

`Meta.ordering = ['-date', '-created_at']` — en yeni üstte.
`can_edit(user)` metodu: işlemi ekleyen kişi veya bütçe sahibi mi?

`UniqueConstraint(['recurring', 'recurring_period'])` — aynı kural aynı ay için
ikinci bir işlem oluşturamaz. Elle eklenen işlemlerde iki alan da boş kalır;
veritabanı `NULL`'ları birbirine eşit saymadığı için onları kısıtlamaz.

### MonthlySchedule (soyut)

Her ay belli bir günde tekrar eden kuralların ortak iskeleti. Kendi tablosu
**yok** (`abstract = True`); sadece alanlarını ve metotlarını miras verir.
Hem `RecurringTransaction` hem `SavingsGoal` bunu kullanıyor.

| Alan           | Tip                         | Not                            |
|----------------|-----------------------------|--------------------------------|
| `day_of_month` | PositiveSmallInteger (1-31) | Ayın kaçında işlensin          |
| `is_active`    | BooleanField                | Silmeden duraklatmak için       |
| `start_date`   | DateField                   | Bu tarihten önce işlenmez       |
| `resumed_on`   | DateField, boş olabilir     | Yeniden başlatıldığı gün        |

Metotları: `effective_start()` ve `date_for_period(period)`.
Ay yürütme mantığı ise `finance/schedule.py` içindeki `islenecek_aylar()`
fonksiyonunda; otomatik işlemler de birikim de aynı fonksiyonu kullanıyor.

### RecurringTransaction

Tekrarlayan işlem **kuralı**: "her ayın 5'inde maaş", "her ayın 1'inde kira".
Kendisi bir işlem değil, işlem üretme tarifi.

| Alan            | Tip                         | Not                                        |
|-----------------|-----------------------------|--------------------------------------------|
| `budget`        | FK → Budget, **CASCADE**    | Bütçe silinirse kurallar da gider           |
| `category`      | FK → Category, **RESTRICT** | Kuralda kullanılan kategori silinemez       |
| `created_by`    | FK → User, **SET_NULL**     | Üretilen işlemler bu kişinin adına yazılır  |
| `kind`          | CharField(10)               | `income` / `expense`                        |
| `amount`        | DecimalField(12, 2)         | Her ay eklenecek tutar                      |
| `day_of_month`  | PositiveSmallInteger (1-31) | Ayın kaçında işlensin                       |
| `is_active`     | BooleanField                | Silmeden duraklatmak için                   |
| `start_date`    | DateField                   | Bu tarihten önce işlem üretilmez            |
| `resumed_on`    | DateField, boş olabilir     | Kural yeniden başlatıldığı gün              |
| `description`   | CharField(200), blank       | İsteğe bağlı                                |

`can_edit(user)` kuralı `Transaction` ile birebir aynı: ekleyen kişi veya bütçe sahibi.

`date_for_period(period)` — ayın 31'i seçilmişse ve ay 30 (ya da Şubat'ta 28/29)
çekiyorsa işlem **ayın son gününde** oluşur.

`effective_start()` — işlemlerin başlaması gereken gerçek tarih:
`start_date` ile `resumed_on`'dan hangisi daha geçse o.

### RecurringRun

"Bu kural bu ay için işlendi" damgası. İşlemden **ayrı** bir tablo.

| Alan          | Tip                                    | Not                              |
|---------------|----------------------------------------|----------------------------------|
| `recurring`   | FK → RecurringTransaction, **CASCADE** | Kural silinince damgalar da gider |
| `period`      | DateField                              | Hangi ay (hep ayın 1'i)           |
| `transaction` | FK → Transaction, **SET_NULL**, boş olabilir | Oluşan işlem; silinirse boşalır |

`UniqueConstraint(['recurring', 'period'])` — aynı ay iki kez işlenemez.

**Neden işlemin kendisine bakmıyoruz?** Çünkü kullanıcı otomatik oluşan işlemi
silebilir. İşleme bakan bir komut, ertesi gün "bu ay işlem yok" deyip onu
tekrar oluştururdu. Damga ayrı durduğu için silinen işlem geri gelmiyor.

### Ortak seçenek sınıfı

`MoneyKind` (`income` / `expense`) modül seviyesinde tanımlı; `Category` ve
`Transaction` aynı listeyi paylaşıyor. `Budget.Kind` (`personal` / `household`)
ise sadece bütçeyi ilgilendirdiği için modelin içinde.

### SavingsGoal

Birikim hedefi: "İtalya tatili, ayda 4.000 TL". `MonthlySchedule`'dan miras alır.

| Alan             | Tip                      | Not                                   |
|------------------|--------------------------|---------------------------------------|
| `budget`         | FK → Budget, **CASCADE** | Bütçe silinirse hedefler de gider      |
| `created_by`     | FK → User, **SET_NULL**  | Aktarımlar bu kişinin adına yazılır    |
| `title`          | CharField(100)           | "İtalya tatili"                        |
| `monthly_amount` | DecimalField, boş olabilir | Sabit aylık tutar; tarihli hedefte boş bırakılabilir |
| `target_amount`  | DecimalField, boş olabilir | "Toplamda şu kadar biriktireyim"     |
| `target_date`    | DateField, boş olabilir  | "Şu tarihe kadar"                      |
| `completed_at`   | DateField, boş olabilir  | Hedefe ulaşılan gün; dolu ise aktarım durur |

Başlıca metotlar:

| Metot | Ne yapar |
|---|---|
| `total_saved()` | Bugüne kadar biriken toplam |
| `remaining_amount()` | Hedefe ne kadar kaldı |
| `progress_percent()` | Yüzde kaç tamamlandı (hedef tutar yoksa `None`, aşılırsa 100'de durur) |
| `transfer_dates()` | Başlangıçtan hedef tarihe kadar planlanan bütün aktarım günleri |
| `transfers_left(gün)` | O günden sonra kaç aktarım kaldı |
| `required_monthly(gün)` | Hedefe yetişmek için ayda ne ayırmalı (yukarı yuvarlanır) |
| `amount_for(tarih)` | O gün aktarılacak gerçek tutar; hedefi aşmaz |
| `expected_by(gün)` / `behind_by(gün)` | Plana göre nerede olmalıydı / ne kadar geride |
| `estimated_finish(gün)` | Sabit tutarlı hedefte tahmini bitiş günü |
| `is_completed()` / `is_expired(gün)` | Tamamlandı mı / süre doldu mu |
| `can_edit(user)` | `Transaction` ile aynı kural |

### SavingsDeposit

Birikime konan para. `is_automatic` alanı, her ay kendiliğinden mi eklendiğini
yoksa kullanıcının elle mi koyduğunu söyler.

**Para çekme de burada durur**, tutarı eksi olarak: `-1200`. `transaction`
alanı o çekimin bütçeye yazdığı gider işlemini gösterir. Böylece toplamı
hesaplamak hâlâ tek bir `Sum('amount')`.

### SavingsRun

"Bu hedef bu ay için aktarıldı" damgası — `RecurringRun`'ın birebir aynısı.
`UniqueConstraint(['goal', 'period'])`.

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

## Otomatik (Tekrarlayan) İşlemler

Maaş, kira, abonelik gibi her ay aynı gün tekrar eden kalemler için kural
tanımlanır. Bütçe detay sayfasındaki **Otomatik işlemler** bölümünden eklenir,
düzenlenir, durdurulur (silmeden) veya silinir.

Kurallar kendi kendilerine işlemez; birinin onları "işlemesi" gerekir.
İşleme mantığı `finance/recurring.py` içindeki `process_recurring()`
fonksiyonunda duruyor ve **iki ayrı yerden** çağrılabiliyor.

Her iki yolda da fonksiyon, başlangıç tarihinden bugüne kadar **zamanı gelmiş
ama henüz işlenmemiş** ayları işler. Her ay için `RecurringRun` tablosuna bir
damga atar; o damga varsa ay atlanır. Bu yüzden kaç kez çağrılırsa çağrılsın
aynı işlem ikinci kez oluşmaz.

### Üç davranış kuralı

**1. Silinen işlem geri gelmez.** Otomatik oluşan bir işlemi silersen komut
onu tekrar oluşturmaz. "İşlendi" bilgisi işlemin kendisinde değil, ayrı bir
damga tablosunda (`RecurringRun`) durur; işlem silinse bile damga kalır.

**2. Duraklatılan aylar geriye dönük işlenmez.** Bir kuralı durdurup aylar
sonra tekrar başlatırsan, aradaki aylar oluşmaz. Yeniden başlattığın gün
`resumed_on` alanına yazılır ve o tarihten önceki günler atlanır.

> Örnek: Maaş kuralı (ayın 5'i) Şubat'ta durduruldu, 3 Mayıs'ta tekrar
> başlatıldı. Şubat, Mart ve Nisan maaşları **oluşmaz**; Mayıs'tan devam eder.

**3. Başlatılan ayın günü geçtiyse o ay atlanır.** Ayın 5'inde işleyen bir
kuralı ayın 10'unda başlatırsan, o ay oluşmaz; bir sonraki aydan devam eder.
Geçmişe dönük sürpriz bir işlem çıkmaz.

> **Not:** Bu değişiklikten önce oluşmuş otomatik işlemler için damgalar bir
> *data migration* (`0006_backfill_recurring_runs`) ile geriye dönük
> oluşturuldu. Yani eski veriler de korunur, tekrar oluşmaz.

### Nasıl işleniyor? (şu anki yöntem: sayfa ziyareti)

Ücretsiz PythonAnywhere hesabında zamanlanmış görev (scheduled task)
kullanılamıyor. Bu yüzden işleme, **kullanıcı sayfayı açtığında** yapılıyor:

| Sayfa | Ne işlenir |
|---|---|
| Panel (`DashboardView`) | Kullanıcının üyesi olduğu **tüm** bütçelerin kuralları |
| Bütçe detayı (`budget_detail`) | Sadece **o** bütçenin kuralları |

İkisinde de işleme, gelir/gider toplamları **hesaplanmadan önce** çalışır;
böylece o gün oluşan işlem rakamlara hemen yansır.

Kullanıcı yalnızca **kendi** bütçelerinin kurallarını tetikleyebilir:
`process_recurring(budgets=...)` parametresi işlemeyi o bütçelerle sınırlar,
ve bütçe detayında üyelik kontrolü (`get_user_budget`) zaten bundan önce
yapılmış olur.

Sayfa yüz kez açılsa da `RecurringRun` damgası sayesinde aynı ay iki kez
işlenmez.

**Artısı:** Sunucuda ekstra bir ayar gerekmez, ücretsiz hesapta çalışır.
**Eksisi:** Kimse siteye girmezse işlem oluşmaz. Ama ilk giren kişi geçmişe
dönük eksik ayların hepsini birden oluşturduğu için veri kaybolmaz, sadece
gecikir.

### İleride: zamanlanmış görev

Komut yerinde duruyor; ücretli hesaba geçilirse ya da başka bir sunucu
kullanılırsa sayfa ziyaretine gerek kalmadan çalıştırılabilir:

```bash
python manage.py process_recurring
```

PythonAnywhere'de kurulumu:

1. Üstteki **Tasks** sekmesine gir.
2. **Create a new scheduled task** kutusuna şunu yaz (kullanıcı adını ve
   sanal ortam adını kendininkiyle değiştir):

   ```
   /home/Guldenbdk/.virtualenvs/budge/bin/python /home/Guldenbdk/budget_management/manage.py process_recurring
   ```

3. **Daily** seçeneğini işaretle ve bir saat seç (örneğin `02:00` UTC).
4. **Create** butonuna bas.

> **Not:** Sunucudaki saat UTC'dir, Türkiye saati değil. `02:00 UTC`,
> Türkiye'de sabah `05:00` demektir. Bu fark önemli değil, çünkü komut
> geçmişe dönük de çalışır: bir gün atlansa bile ertesi gün eksik işlemi
> oluşturur.

İki yöntem birlikte de çalışabilir — aynı damga tablosuna baktıkları için
çakışmazlar.

---

## Birikim Hedefleri

"İtalya tatili, ayda 4.000 TL" gibi bir hedef tanımlarsın; her ay o tutar
bütçeden birikime aktarılır. Bütçe detayındaki **Birikim** düğmesinden
ulaşılır (`/budgets/<id>/savings/`).

### Hedefi iki yoldan kurabilirsin

**1. "Şu tarihe kadar şu kadar"** → hedef tutar + hedef tarih yaz, aylık tutarı
boş bırak. Sistem her ay şunu hesaplar:

```
(hedef tutar − şimdiye kadar biriken) ÷ (hedef tarihe kadar kalan aktarım sayısı)
```

Kuruşlar **yukarı** yuvarlanır (tam TL), yoksa son ay eksik kalırdı. Bu hesap
her aktarımda yeniden yapıldığı için **arada elle para koyarsan sonraki aylık
tutar kendiliğinden düşer**.

> Örnek: 3 ayda 10.000 ₺ → ayda 3.334 ₺. Ocak'ta 3.334 aktarıldı, sonra elden
> 2.000 ₺ konuldu → Şubat'ta aktarılacak tutar 3.333 değil **2.333 ₺** olur.

**2. "Her ay şu kadar"** → aylık tutar yaz. Her ay sabit o kadar ayrılır.
Hedef tutar da yazdıysan "bu hızla şu ayda ulaşırsın" tahmini gösterilir.

Form doğrulaması: ikisinden **biri** zorunlu; hedef tarih yazdıysan hedef tutar
da zorunlu; hedef tarih geçmişte olamaz.

### Hedefe ulaşınca

- Son aktarım **sadece kalan tutar** kadar olur (hedef aşılmaz).
  Örnek: 10.000 ₺ hedefe ayda 4.000 ₺ → 4.000 / 4.000 / **2.000**.
- Hedef **tamamlandı** olarak işaretlenir (`completed_at`), otomatik aktarım durur.
- Tamamlanan hedefler listede ayrı bir başlık altında görünür.

### Süre dolarsa

Hedef tarih geçtiyse ve hedefe ulaşılamadıysa aktarım durur ve
**"Süre doldu, X TL eksik"** uyarısı çıkar. Hedef tarihi düzenleme sayfasından
uzatabilirsin.

### Birikimden para çekme

Tatile gidince parayı geri alırsın. "Para çek" dediğinde **tek bir işlemde**
iki kayıt birden oluşur (`atomic` — ya ikisi de olur ya hiçbiri):

1. Birikimde eksi bir hareket (biriken tutar düşer)
2. Bütçede bir **gider** işlemi (kategorisini sen seçersin, açıklaması
   otomatik: "İtalya tatili birikiminden")

Biriken tutardan fazlası çekilemez. Aylık özetteki **Kalan** rakamı değişmez:
gider artar ama birikim aynı kadar azalır — para zaten ayrılmıştı.

### Birikim sayfasında ne görünür

- Biriken / hedef tutar ve **ilerleme çubuğu** (%)
- Tarihli hedeflerde: **"ayda X TL"**, kalan aktarım sayısı ve
  **plan durumu** — "Plandasın" ya da "X TL gerideysin"
- Sabit tutarlı hedeflerde: **tahmini bitiş ayı**
- Her hedefin altında hareket dökümü: otomatik / elle eklendi / çekildi
- Hedef ekleme, düzenleme, **durdurma/başlatma** (silmeden), silme, elle para ekleme

### "Ayın kaçında" varsayılanı

Yeni birikim hedefi ve yeni otomatik işlem formu açılınca "ayın kaçında"
kutusu **bugünün günüyle** dolu gelir (başlangıç tarihi de bugün).
İstersen değiştirirsin. Düzenleme sayfalarında kaydın kendi değeri kalır.

### Aylık özete etkisi

Bütçe detayında ve panelde özet artık dört parça:

```
Gelir  −  Gider  −  Birikime aktarılan  =  Kalan
```

Yani birikime ayırdığın para "harcanmamış" sayılmaz; elinde gerçekten ne
kaldığını gösterir.

### Otomatik aktarım

Mantık otomatik işlemlerle **birebir aynı** ve kod da ortak
(`finance/schedule.py`):

- Aktarımı `process_savings()` yapar; sayfa açıldığında çalışır
  (panel, bütçe detayı ve birikim sayfası).
- **Aynı ay iki kez aktarılmaz.** "Aktarıldı" bilgisi `SavingsRun`
  damgasında durur; aktarımı silsen bile o ay tekrar aktarılmaz.
- **Duraklatılan aylar geriye dönük aktarılmaz** (`resumed_on`). Tekrar
  başlatmanın iki yolu da bu tarihi yazar: durdur/başlat düğmesi **ve**
  düzenleme formundaki "Aktif" kutucuğu.
- **Ayın 31'i** seçildiyse kısa aylarda ayın son gününde aktarılır.
- Aktarımın tarihi, sayfanın açıldığı gün değil **hedefteki gün**.

### Yetki

Listeyi bütçenin bütün üyeleri görür; hepsi elle para ekleyebilir ve
çekebilir (zaten hepsi bütçeye gider girebiliyor).
Hedefi düzenleme/durdurma/silme hakkı `Transaction.can_edit` ile aynı:
**ekleyen kişi ya da bütçe sahibi**. Kontrolü `utils.get_editable_goal`
yapıyor — üyesi olmadığın bütçenin hedefi için **404**, üyesin ama yetkin
yoksa **403**.

---

## Tutar Biçimi (Türkçe)

Tutarlar her yerde Türkçe yazımla görünür ve okunur: **binlik için nokta,
kuruş için virgül** → `1.200,50`.

İş üç yerde oluyor.

### 1. Yazarken (tarayıcıda)

Tutar kutuları `type="number"` **değil**, `type="text"` + `inputmode="decimal"`.
Sebebi: tarayıcı `type="number"` kutusuna "1.200,50" yazılmasına izin vermez.
`inputmode="decimal"` sayesinde telefonda yine rakam klavyesi açılır.

`finance/templates/finance/_tutar_js.html` içindeki küçük script, `tutar-girdi`
sınıfı olan kutuları dinler ve yazarken anında biçimlendirir:

| Yazdığın | Kutuda görünen |
|---|---|
| `1200` | `1.200` |
| `1200,5` | `1.200,5` |
| `1200,567` | `1.200,56` (kuruş en fazla 2 hane) |
| `12a,b00` | `12,00` (harfler atılır) |

İmlecin zıplamaması için şu numara kullanılıyor: biçimlendirmeden **önce**
imlecin solundaki "anlamlı" karakterler (rakam ve virgül) sayılıyor,
biçimlendirmeden **sonra** imleç yine o kadar anlamlı karakterin sağına
konuyor. Araya giren noktalar sayılmadığı için silme ve düzeltme bozulmuyor.

### 2. Kaydederken (sunucuda)

`finance/fields.py` → **`TutarField`**. Okuma işini Django'nun kendi
yerelleştirmesi yapıyor: alanda `localize=True` varsa Django gelen metni önce
`sanitize_separators()` ile temizliyor ve aktif dilin (`LANGUAGE_CODE = 'tr'`)
ayırıcılarına göre `Decimal`'e çeviriyor.

| Kullanıcının yazdığı | Kaydedilen |
|---|---|
| `1200` | `Decimal('1200')` |
| `1.200` | `Decimal('1200')` |
| `1200,5` | `Decimal('1200.5')` |
| `1.200,50` | `Decimal('1200.50')` |
| `abc`, `1,2,3` | hata: "Tutarı sayı olarak yaz. Örnek: 1.200,50 …" |

Aynı `localize=True`, **düzenleme sayfasında** mevcut tutarın da `1.200,50`
diye basılmasını sağlıyor — ayrıca bir şey yapmaya gerek yok.

### 3. Gösterirken (şablonlarda)

Bütün tutarlar `{{ tutar|floatformat:"-2" }} ₺` ile basılıyor.
Eksili `-2` şu demek: **kuruş varsa 2 hane göster, yoksa hiç gösterme.**

```
1200.00  ->  1.200 ₺
1200.50  ->  1.200,50 ₺
```

`USE_THOUSAND_SEPARATOR = True` olduğu için binlik noktaları Django koyuyor.

> Önceden `floatformat:0` kullanılıyordu; o **yuvarlıyordu** (1.200,50 → 1.201).
> `-2` hem yuvarlamıyor hem de gereksiz `,00` yazmıyor.

### DRY: tek yardımcı

`TutarField` tek yerde tanımlı, beş formun hepsi onu kullanıyor:
`TransactionForm`, `RecurringTransactionForm`, `SavingsGoalForm`
(aylık tutar + hedef tutar), `SavingsDepositForm`, `SavingsWithdrawForm`.
Bir test (`test_butun_tutar_alanlari_ayni_yardimciyi_kullaniyor`) bunu
kontrol ediyor, ileride biri unutursa test düşer.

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

`finance/tests.py` içinde 66 test var.

### Temel testler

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

### Form tarihi

7. **`test_create_form_date_defaults_to_today`** — Yeni işlem formu açılınca
   tarih kutusu bugünle dolu gelmeli. Hem formun `initial` değeri hem de
   ekrana basılan HTML kontrol edilir; biçim yanlış olursa tarayıcıda kutu
   boş görünür.

8. **`test_edit_form_keeps_transactions_own_date`** — Düzenleme sayfasında
   bugünün tarihi değil, işlemin kendi tarihi gelmeli.

### Otomatik (tekrarlayan) işlemler

9. **`test_islem_olusur`** — Zamanı gelmiş kural için işlem oluşuyor mu,
   tarihi ve tutarı doğru mu, işlemi kuralı ekleyen kişinin adına mı yazıyor.

10. **`test_iki_kez_calistirinca_tekrar_olusmaz`** — Komut üç kez
    çalıştırılsa bile aynı ay için tek işlem kalıyor.

11. **`test_pasif_kural_islem_olusturmaz`** — Durdurulmuş (`is_active=False`)
    kural atlanıyor.

12. **`test_ay_sonu_kaymasi`** — Ayın 31'i seçilmiş bir kural için Ocak'ta 31,
    Şubat'ta 28, Nisan'da 30 tarihli işlem oluşuyor.

13. **`test_gelecekteki_gun_icin_islem_olusmaz`** — Ayın 5'i gelmeden işlem
    oluşmuyor.

14. **`test_liste_kisisel_butcede_de_gorunur`** — "Otomatik işlemler" bölümü
    sadece ev bütçelerine değil, kişisel bütçeye de çıkıyor.

15. **`test_uye_olmayan_kurali_goremez_ve_duzenleyemez`** — Başka bütçenin
    kuralına erişmeye çalışan kullanıcı düzenleme, silme ve durdurma
    adreslerinin üçünde de 404 alıyor.

16. **`test_uye_baskasinin_kuralini_duzenleyemez`** — Bütçeye üye ama kuralı
    o eklememiş: 403 alıyor. Yine de listede görebiliyor — görmek ayrı,
    değiştirmek ayrı.

### Duraklatma ve silme davranışı

17. **`test_duraklatilan_aylar_geriye_donuk_olusmaz`** — Ocak işlendi, Şubat'ta
    durduruldu, 3 Mayıs'ta başlatıldı. Şubat/Mart/Nisan oluşmuyor, sadece
    Mayıs ekleniyor.

18. **`test_baslatilan_ayin_gunu_gectiyse_o_ay_atlanir`** — Ayın 5'inde işleyen
    kural ayın 10'unda başlatılınca o ay oluşmuyor, sonraki aydan devam ediyor.

19. **`test_silinen_islem_geri_gelmez`** — Otomatik oluşan işlem silindikten
    sonra komut iki kez daha çalıştırılıyor; işlem geri gelmiyor ama damga
    (`RecurringRun`) yerinde duruyor.

20. **`test_yeniden_baslatinca_resumed_on_bugun_olur`** — Durdur/başlat düğmesi
    `resumed_on` alanını bugüne çekiyor.

21. **`test_durdurunca_resumed_on_degismez`** — Durdurma işlemi `resumed_on`'a
    dokunmuyor; o alan sadece yeniden başlatmada yazılıyor.

22. **`test_formdan_tekrar_aktif_yapinca_resumed_on_yazilir`** — Durdur/başlat
    düğmesi değil, düzenleme sayfasındaki "Aktif" kutucuğu üzerinden tekrar
    aktif yapınca da `resumed_on` yazılıyor ve aradaki aylar oluşmuyor.

23. **`test_formda_is_active_degismezse_resumed_on_yazilmaz`** — Sadece tutarı
    değiştirmek `resumed_on`'a dokunmuyor.

### Sayfa ziyaretinde işleme

24. **`test_butce_sayfasi_acilinca_islem_olusur`** — Zamanı gelmiş kural varken
    bütçe sayfası açılınca işlem oluşuyor ve o ayın gelir toplamına dahil
    oluyor (işleme, hesaplamadan önce çalışıyor).

25. **`test_panel_acilinca_islem_olusur`** — Panel sayfası da tetikliyor.

26. **`test_sayfa_iki_kez_acilinca_tekrar_olusmaz`** — Sayfa üç kez açılıyor,
    tek işlem ve tek damga kalıyor.

27. **`test_baskasinin_kurali_tetiklenmez`** — Ayşe kendi panelini açınca
    Ali'nin kuralı işlenmiyor; Ali girince işleniyor.

### Birikim hedefleri

28. **`test_aylik_aktarim_olusur`** — Aktarım oluşuyor; tutarı doğru, tarihi
    sayfanın açıldığı gün değil **hedefteki gün**, `is_automatic=True`.

29. **`test_iki_kez_calistirinca_tekrar_aktarilmaz`**

30. **`test_silinen_aktarim_geri_gelmez`** — Aktarım silindikten sonra komut
    tekrar çalışıyor; geri gelmiyor ama `SavingsRun` damgası duruyor.

31. **`test_ay_sonu_kaymasi`** — Ayın 31'i: Ocak 31, Şubat 28, Mart 31.

32. **`test_duraklatilan_aylar_geriye_donuk_aktarilmaz`** — Şubat'ta durdurulup
    Mayıs'ta başlatılan hedef aradaki ayları atlıyor.

33. **`test_dugmeyle_baslatinca_resumed_on_bugun_olur`**

34. **`test_formdan_tekrar_aktif_yapinca_aradaki_aylar_aktarilmaz`** — Düzenleme
    formundaki kutucuk da `resumed_on` yazıyor.

35. **`test_ilerleme_yuzdesi`** — 12.000/48.000 = %25; hedef aşılırsa %100'de
    duruyor.

36. **`test_hedef_tutar_yoksa_yuzde_yok`** — `progress_percent()` `None` dönüyor.

37. **`test_butce_detayinda_kalan_birikimi_duser`** — 30.000 − 8.000 − 5.000
    = 17.000.

38. **`test_panelde_kalan_birikimi_duser`** — Panelde de aynı hesap.

39. **`test_uye_olmayan_404_alir`** — Başka bütçenin hedefinde düzenleme, silme,
    durdurma ve liste sayfasının hepsinde 404.

40. **`test_uye_ama_yetkisiz_403_alir`** — Üye ama hedefi o eklememiş: düzenleme
    ve durdurmada 403. Yine de listede görüyor ve **elle para ekleyebiliyor**.

41. **`test_baskasinin_hedefi_tetiklenmez`** — Ayşe kendi panelini açınca Ali'nin
    hedefi aktarılmıyor.

42. **`test_sayfa_birkac_kez_acilinca_tekrar_aktarilmaz`** — Üç farklı sayfa
    açılıyor; tek aktarım, tek damga.

### Tarihli hedefler

43. **`test_aylik_tutar_hesaplanir_ve_yukari_yuvarlanir`** — 10.000 ₺ / 3 ay =
    3333,33 → **3334 ₺** aktarılıyor.

44. **`test_elle_ekleme_sonraki_aylik_tutari_dusurur`** — Elden 2.000 ₺
    konunca Şubat aktarımı 3.333 değil **2.333 ₺** oluyor.

45. **`test_son_aktarim_sadece_kalan_kadar_ve_hedef_tamamlanir`** — Ayda 4.000 ₺
    ile 10.000 ₺ hedefi: `[4000, 4000, 2000]`, `completed_at` doluyor ve
    sonraki aylarda aktarım olmuyor.

46. **`test_hedef_tarih_gecince_aktarim_durur`** — Yetersiz sabit tutarla süre
    doluyor; sadece hedef tarihe kadarki aktarımlar var, `is_expired()` True.

47. **`test_plan_durumu`** — Aktarım yapılan ayda plandasın; bir sonraki ayın
    aktarımı yapılmayınca geride kalıyorsun.

48. **`test_sabit_tutarli_hedefte_tahmini_bitis`** — Ayda 4.000 ₺ ile 10.000 ₺
    hedefine Mart'ta ulaşılıyor.

### Para çekme

49. **`test_cekilen_para_birikimden_duser_ve_gider_olur`** — 5.000 ₺'den 1.200 ₺
    çekilince biriken 3.800 ₺ oluyor; bütçede 1.200 ₺ gider oluşuyor,
    açıklaması otomatik, çekim kaydı o gidere bağlı.

50. **`test_birikenden_fazlasi_cekilemez`** — `ValueError` atılıyor ve
    **hiçbir kayıt oluşmuyor** (atomic).

51. **`test_formdan_fazla_cekme_hata_verir`** — Formdan denenince 200 dönüyor,
    alan hatası çıkıyor, işlem oluşmuyor.

52. **`test_cekme_butce_toplamlarina_yansir`** — Gider artıyor, birikim
    azalıyor; "Kalan" ikisinin birbirini götürmesiyle değişmiyor.

### Form varsayılanları

53. **`test_yeni_birikim_hedefinde_bugunun_gunu`**
54. **`test_yeni_otomatik_islemde_bugunun_gunu`**
55. **`test_duzenlemede_kaydin_kendi_gunu_kalir`** — Düzenlemede 17 ve 23
    kalıyor, bugüne kaymıyor.

### Hedef formu doğrulaması

56. **`test_ikisinden_biri_zorunlu`**
57. **`test_hedef_tarih_varsa_hedef_tutar_zorunlu`**
58. **`test_hedef_tarih_gecmiste_olamaz`**
59. **`test_sadece_aylik_tutar_yeterli`** — Sabit tutarlı hedef tek başına
    geçerli.

### Türkçe tutar biçimi

60. **`test_turkce_yazim_dogru_okunuyor`** — `1.200,50` → `Decimal('1200.50')`.

61. **`test_farkli_yazimlar_ayni_sonucu_verir`** — `1200`, `1.200`, `1200,5`,
    `1.200,50` hepsi doğru okunuyor.

62. **`test_yanlis_girisler_reddediliyor`** — `abc`, `1,2,3`, `12,00 lira`
    reddediliyor ve hata mesajı örneği (`1.200,50`) içeriyor.

63. **`test_sayfada_turkce_bicimde_gorunuyor`** — Sayfada `1.200,50 ₺` var,
    `1200.50` yok.

64. **`test_kurus_sifirsa_gosterilmiyor`** — `1.200 ₺` görünüyor,
    `1.200,00 ₺` görünmüyor.

65. **`test_duzenleme_kutusunda_bicimli_geliyor`** — Kutuda
    `value="1.200,50"`, `type="text"`, `inputmode="decimal"` ve
    `tutar-girdi` sınıfı var.

66. **`test_butun_tutar_alanlari_ayni_yardimciyi_kullaniyor`** — Beş formun
    altı tutar alanı da `TutarField`.
