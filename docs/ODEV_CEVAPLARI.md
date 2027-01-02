# Ödev Soruları ve Cevapları

Bu dosya eskiden README içindeki "Soruların Cevapları" bölümüydü; içerik aynen taşındı.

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
