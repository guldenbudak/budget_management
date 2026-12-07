# Öğrenme Notları

Bu dosyayı **ben** (Gülden) dolduruyorum. Kural: her takıldığım hatayı buraya,
**kendi cümlelerimle** yazıyorum. Kopyala-yapıştır açıklama yok — kendi kelimelerime
çeviremiyorsam zaten anlamamışım demektir.

Şablon:

```
## <tarih> — <hatanın kısa adı>

**Ne oldu:** (hata mesajının son satırı)
**Neden oldu:** (kendi cümlelerimle)
**Nasıl çözdüm:** (ne değiştirdim)
**Ders:** (bir daha nasıl fark ederim)
```

---

## Aşama 0 soruları (kendim cevaplayacağım)

1. Kullanıcı `/transactions/add/` adresine gidince önce ____ dosyası, sonra ____
   fonksiyonu, sonra ____ template'i çalışır.

   **Cevabım:** Önce `urls.py` dosyasına bakar (adresi hangi fonksiyona
   götüreceğini orada bulur), sonra `views.py`'deki fonksiyon çalışır, en
   sonda template basılır. Form da bu arada devreye giriyor: view önce
   `TransactionForm`'u kuruyor, sonra onu template'e gönderiyor. Yani form
   zincirin bir halkası değil, view'ın elindeki malzeme.

2. `makemigrations` ile `migrate` arasındaki fark nedir? Hangisi veritabanına dokunur?

   **Cevabım:** `makemigrations` modelde ne değiştiğine bakar ve bunu bir
   migration dosyasına yazar (`finance/migrations/0004_....py` gibi); o dosya
   Git'e girer. `migrate` ise o tarifi veritabanında uygular. Biri tarifi
   yazar, diğeri uygulamaya geçer — veritabanına dokunan `migrate`.

3. `DEBUG = os.getenv('DEBUG')` yazsam ne olurdu? Neden `== 'True'` gerekiyor?

   **Cevabım:** `.env`'den gelen her şey metindir. `== 'True'` karşılaştırması
   o metni gerçek bir doğru/yanlış değerine çevirir. Karşılaştırma olmasaydı
   `DEBUG=False` yazsam bile açık kalırdı, çünkü Python'da boş olmayan her
   metin doğru sayılır.

---

<!-- Notlar buradan aşağı eklenecek -->

SET-NULL : kullanma sebebim ali hesabını silebilir ama
harcamaları kaybolmamalı neden harcamalar kaybolursa
sonradan sıkıntı oluşur harcama nerden yapıldı bulamayız.

null=True → veritabanı boş kabul eder
blank=True → form boş bırakmaya izin verir

Ne zaman
list_filter Alanın değerleri sayılı ise: tür, bütçe, durum, rol
search_fields Alan serbest metin ise: açıklama, isim, e-posta
HTML her şeyi metin olarak gönderir. Tarayıcı sayı diye bir şey bilmez, tarih diye bir şey bilmez — hepsi yazı.

Django bu yazıları gerçek Python değerlerine çeviriyor. Sonuç cleaned_data'ya yazılıyor.

super().clean() Django'ya diyor ki: "bu formu doğrularken o kuralları da kontrol et."

403 - 404 farkı nerde ne kullanıyoruz.
403 : kullanıcı giriş yapmış görebiliyor bütçeyi değerleri
bir değişiklik yapmak istedi ama yetkisi yok çünkü ekleyen o
değil bütçe sahibi o değil bu gibi durumlarda 403 hatası alır
veri var ama düzenleme yetkin yok.

404 : bu hata türünde ise kullanıcı giriş yapmış ama o bütçenin
üyesi değil, url'den deniyor olabilir. Bilgi vermemiz güvenlik
açısından zararlı olduğu için böyle bir veri yok diyoruz
değiştirmek istediği kısım için.

(Giriş yapmamış kişi zaten 404 görmez — @login_required onu
giriş sayfasına yönlendirir, view'a hiç ulaşamaz.)

Zaten üye olduğun bütçenin kodunu tekrar girersen ne olur?
-- hata mesajı alırsın bizim yazdığımız planlı mesajı alırsın sayfa çökmez.

Yanlış kod girilirse ne olur?
-- yanlış kod girilirse de aynı şey olur hata mesajı alır sayfa çökmez

Ayrılan kişinin işlemleri ne olacak, gerekçen ne?
-- ayrılan kişinin işlemleri aynı şekilde kalmaya devam edicek
nedeni de eğer silersek harcadığı ksımı bütçede sıkıntı
oluşur açık çıkar kişiyi silersek kimin harcama yaptığı
bilgisi eksik olur .

---

# 6-7 Aralık 2026 — Tasarım ve teslim haftası

> Bu bölümün **Ne oldu** ve **Nasıl çözdüm** satırlarını Claude doldurdu
> (hata mesajları ve değiştirdiğim satırlar, yani nesnel kısım).
> **Neden oldu** ve **Ders** satırlarını kendim yazacağım — asıl iş orada.

## 2026-12-06 — Çok satırlı `{# #}` yorumu

**Ne oldu:** Hata mesajı yok. `{# ... #}` içine 4 satır yorum yazdım; Django
sadece ilk satırı yorum saydı, kalanı HTML olarak sayfaya bastı. İçindeki
örnek `<script id="chart-labels">["Kira","Market"]</script>` gerçek bir
element oldu ve JavaScript sahte veriyi okudu. 6 yerde vardı.

**Neden oldu:** Django'nun `{# #}` yorumu **tek satırlık** olmak zorunda.
Şablonu okuyan ayrıştırıcı satır sonuna geldiğinde yorumun bittiğini
varsayar; alt satırlar artık yorum değil, sıradan şablon metnidir ve
olduğu gibi HTML'e basılır. Kapanış `#}` işaretini görmemesi onu
rahatsız etmez, çünkü zaten aramayı bırakmıştır.
Düşün: tek satırlık bir not kâğıdına 4 satır yazmışsın; kâğıda sadece ilk
satır sığmış, kalan 3 satır masanın üstüne taşmış ve herkes okuyor.

**Nasıl çözdüm:** Hepsini `{% comment %}...{% endcomment %}` ile değiştirdim.

**Ders:** Bir daha güvence olsun {% comment %}...{% endcomment %} bu şekilde
yapmamız daha iyi olur tek satır yapacaksak tek {# #} yorum satırı kullanılabilir.

## 2026-12-06 — Hata vermeyen hata

**Ne oldu:** `dashboard` view'ında `annotate(...)` ile `income`/`expense`
hesapladım ama render'a `{'budgets': request.user.budgets.all()}` gönderdim.
Sayfa 200 döndü, hiçbir hata çıkmadı — ama ekrandaki tutarlar boştu.

**Neden oldu:** İki ayrı sebep üst üste bindi.
(1) `annotate()` mevcut QuerySet'i **değiştirmez**, yeni bir tane üretir.
Yani `budgets = ...annotate(...)` satırı bir kopya yaratmıştı; ben ise
template'e `request.user.budgets.all()` diyerek **sıfırdan, annotate'siz**
yeni bir sorgu gönderdim. Hesap yapıldı ama hesabın sonucunu kimse almadı.
(2) Django şablonları olmayan değişkeni **sessizce boş** basar, hata
vermez. Bu yüzden sayfa hatasız ama yanlış göründü.
Fotokopi gibi: aslın üstüne not düşmedim, notu kopyaya yazdım; sonra
gidip aslı teslim ettim.

**Nasıl çözdüm:** `.all()` yerine annotate edilmiş `budgets` değişkenini
gönderdim.

**Ders:** Sayfa açıldı diye doğru çalıştığını varsaymayacağım. Ekranda
beklediğim sayı yoksa ilk bakacağım yer şu: view'da hesapladığım
değişkeni gerçekten template'e gönderdim mi? Django şablonu olmayan
değişkeni sessizce boş basar; yani boş görünen bir alan çoğu zaman
"hata yok" değil, "yanlış değişkeni gönderdim" demek.
Kontrol yolum: `render(...)` satırındaki sözlüğe bakıp, oradaki her
değerin yukarıda hesapladığım değişken olduğunu gözle doğrulamak.

## 2026-12-06 — `request.GET.get()` ikinci argümanı

**Ne oldu:** `request.GET.get('kind', MoneyKind.EXPENSE, MoneyKind.INCOME)`
yazdım. İkinci argümanın "izin verilen değerler listesi" olduğunu sandım.
Gerçek mesaj: `TypeError: MultiValueDict.get() takes from 2 to 3 positional
arguments but 4 were given`

**Neden oldu:** `.get()` sadece iki şey bilir: **hangi anahtarı** arayacağını
ve **bulamazsa ne döndüreceğini**. "Şu değerlere izin ver" diye bir yeteneği
hiç yok; üçüncü argümanı koyacak yeri bile yok, o yüzden TypeError verdi.
Değerin geçerli olup olmadığını kontrol etmek benim işim, `.get()`'in değil.
Posta kutusuna bakmak gibi: "kutuda mektup var mı, yoksa ne diyeyim" dersin;
kutu "bu mektup geçerli mi" sorusunu cevaplayamaz.

**Nasıl çözdüm:** `request.GET.get('kind', '')` yaptım; izin kontrolünü
ayrı bir `if selected_kind in (...)` satırıyla yaptım.

**Ders:** kontrol kısmını biz yaptık incoem ve expense olabilir olarak kullanıcı
başka olmayan bir değer giremesin diye.

## 2026-12-06 — `filter()` çıplak değer kabul etmez

**Ne oldu:** `tx_qs.filter(selected_kind)` →
`ValueError: too many values to unpack (expected 2)`

**Neden oldu:** Django `filter()`'a parantez içinde **isimsiz** bir şey
verince onu `(alan, değer)` çifti sanar ve ikiye ayırmaya çalışır —
kaynak kodda tam olarak `arg, value = filter_expr` satırı çalışır.
Benim verdiğim `'expense'` ise 7 harflik bir metin; Python onu ikiye
değil yediye bölebilir, o yüzden "2 parça bekliyordum" diye bağırdı.
`kind=` yazınca Django hangi sütunu kastettiğimi bilir ve tahmin etmeye
çalışmaz.
Kargo etiketi gibi: "Ankara" yazıp bırakmak yetmez; "şehir = Ankara"
demen lazım, yoksa kurye bunun şehir mi isim mi olduğunu bilemez.

**Nasıl çözdüm:** `tx_qs.filter(kind=selected_kind)` yazdım.

**Ders:** filter içerisine yazdığımız şeyler alan değer şeklinde
olmalı django öyle bekler öyle girmezsek 2 parça bekliyorum diye hata verir.

## 2026-12-07 — Markdown resim söz dizimi

**Ne oldu:** README'ye `docs/01-kayit.png` yazdım, resim çıkmadı; düz yazı
göründü. Sonra `![Kayıt ol ekranı]docs/01-kayit.png` denedim, o da olmadı.

**Neden oldu:** Markdown'da resim **tek parça bir kalıptır**:
`!` + `[alt yazı]` + `(yol)`. Parçaların tek tek anlamı yok; üçü yan yana
gelmezse Markdown "bu bir resim" diye anlamaz ve yazdığımı düz metin
olarak basar. Boş satır meselesi de ayrı bir kural: Markdown arka arkaya
gelen satırları tek paragraf sayar, bu yüzden resimler alt alta değil
yan yana diziliyordu.
Formdaki kutular gibi: ad kutusu ve adres kutusu ayrı ayrı doldurulmalı;
ikisini birleştirip tek satır yazarsan form geçersiz olur.

**Nasıl çözdüm:** `![Kayıt ol ekranı](docs/01-kayit.png)` — yolu yuvarlak
parantez içine aldım, ayrıca resimler arasına boş satır koydum.

**Ders:** M Parçaların tek tek anlamı yok; böyle
yazmak zorundayız yoksa düz metin olarak basar bir 
anlam ifade etmez. ! alt yazı yol şeklinde.

---

## Bu oturumda zorlandığım yerler (kendim dolduracağım)

Claude'a "anlamadım" dediğim noktalar — her birini kendi cümlemle
açıklayabiliyor muyum, kontrol edeceğim:

**1. `for` döngüsü (`dashboard` view'ı).**
Takıldığım yer: `annotate()` sonucunu nasıl dolaşacağım. Anladığım şey:
döngü her turda tek bir `budget` nesnesi veriyor, ben de o turda onun
`remaining` değerini hesaplayıp nesnenin üstüne yazıyorum.

**2. `tx_qs` ile `shown` neden iki ayrı değişken?**
`tx_qs` = o ayın **bütün** işlemleri. Aylık toplamlar ve sekme sayıları
bundan hesaplanıyor. `shown` = sekmeye göre **süzülmüş** liste, ekranda
görünen. Ayrı olmalarının sebebi: "Gelir" sekmesindeyken bile yanında
"Gider 7" yazabilmesi gerekiyor. Tek değişken kullansaydım sekmeye
basınca sayılar ve toplamlar da bozulurdu.

**3. `selected_kind` filtreye girince Django nasıl anlıyor?**
`filter(kind=selected_kind)` yazdığımda Django'ya "`kind` sütununa bak"
demiş oluyorum. `selected_kind` içindeki metin (`'income'` ya da
`'expense'`) veritabanında o sütunda yazan değerle birebir aynı; eşleşen
satırlar geliyor. Yani Django tahmin etmiyor, ben sütunun adını söylüyorum.

**4. `kind` için neden `''` (boş metin) varsayılan?**
Adres çubuğunda `kind` hiç yoksa "süzme yapma, hepsini göster" demek
istiyorum. Boş metin hiçbir türle eşleşmediği için alttaki `if` bloğu
çalışmıyor ve `shown` olduğu gibi `tx_qs` kalıyor.

**5. `docs/` klasörüne kopyalama.**
`cp <kaynak> <hedef>` ile kopyaladım. Dosya adlarında boşluk olduğu için
tırnak şart; tırnaksız yazarsam kabuk tek dosyayı üç ayrı dosya sanıyor.
