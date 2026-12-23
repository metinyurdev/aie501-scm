# Analiz Planı ve Metodolojik Notlar

Bu belge; çalışma kapsamını, örneklem ve ölçüm tanımlarını, istatistiksel analiz akışını ve veri toplama sürecinde yapılan metodolojik güncellemeleri kayıt altına almak amacıyla hazırlanmıştır.

## Araştırma Sorusu ve Hipotezler

Dallanma stratejisi ve dal ömrü, birleştirme çatışması ve değişiklik teslim süresi ile nasıl ilişkilidir?

- **H1:** Dal ömrü uzadıkça çatışma olasılığı artar.
- **H2:** Bu artışın eğimi 2 gün civarında değişir.
- **H3:** Dal ömrü ve PR boyutu hesaba katıldığında stratejiler arasındaki çatışma farkı küçülür.

Çalışma gözlemsel olduğu için bulgular nedensellik değil, istatistiksel ilişki diliyle yorumlanır.

## Örneklem

- **Zaman penceresi:** 2023-01-01 – 2025-12-31 (UTC) arasında ana dala birleştirilen PR'lar (merge, squash ve rebase).
- **Depolar:** `repos.csv` içinde listelenen 11 açık kaynak depo (4 GitFlow, 4 GitHub Flow, 3 TBD benzeri).
- **Kabul ölçütleri:** En az 200 birleştirilmiş PR, PR'ların en az %1'inde senkron birleştirme ve ana dal ile etiketleri içeren klon boyutunun en fazla 2 GB olması.
- **Strateji etiketi:** Yalnızca dal yapısına ve sürüm çıkarma biçimine göre atanır. PR ömrü etiketin belirlenmesinde kullanılmaz.
- **Örnekleme ve gizlilik:** Depo başına en fazla 3.000 PR basit rastgele örneklemle seçilir (tohum: 29). Bot hesapları ve sürüm dalı PR'ları (`main`, `release/*`) dışarıda bırakılır. Yazar adları tuzlu SHA-256 ile özetlenir; ham kullanıcı adları diske yazılmaz.

## Ölçüm Tanımları

Analiz birimi çekme isteğidir (PR). Squash ve rebase ile birleştirilen PR'ların dal geçmişi `refs/pull/N/head` uçlarından alınır.

| Değişken | Tanım |
|---|---|
| `catisma` | PR dalındaki senkron birleştirmelerden en az biri `git merge-tree --write-tree --name-only` ile yeniden oynatıldığında çatışma üretiyorsa 1, aksi halde 0. `merge=union` gibi kurallar birleştirme anındaki `.gitattributes` dosyasından okunur. |
| `dal_omru` | İlk commit'ten birleştirmeye kadar geçen gün sayısı. |
| `teslim_suresi` | Değişiklik teslim süresi: ilk commit'ten değişikliği içeren ilk kararlı sürüm etiketine kadar geçen gün sayısı. |
| `cfr` | Kararlı sürümler içinde, 7 gün içinde hotfix'i çıkan veya içerdiği bir değişiklik 7 gün içinde geri alınan sürümlerin oranı. Hotfix: aynı `x.y` serisinde en fazla 10 yeni commit içeren sonraki sürüm. |
| Kontroller | Değişen satır ve dosya sayısı, birleşme anında açık olan PR sayısı ve aylık aktif yazar sayısı. |

### Neden Senkron Birleştirmeler?

GitHub çatışmalı bir PR'ın doğrudan birleştirilmesine izin vermediğinden ana daldaki birleştirme commit'lerinde çatışma neredeyse hiç görülmez. Çatışmalar geliştiricinin ana dalı kendi dalına aldığı senkron birleştirmelerde ortaya çıkar. Yalnızca iki ebeveynli birleştirmelerle (depo başına en fazla 400 PR, tohum: 1) yapılan pilot ölçümde bu durum açıkça görülmüştür:

| Strateji | PR | Ana dalda çatışma | Senkron içeren PR | Çatışma yaşayan PR |
|---|---:|---:|---:|---:|
| GitFlow | 1.569 | 3 | 484 | 121 (%7,7) |
| GitHub Flow | 1.398 | 0 | 169 | 69 (%4,9) |
| TBD benzeri | 1.200 | 1 | 417 | 120 (%10,0) |

Pilot aşamasında GitFlow grubunda `RocketChat/Rocket.Chat` yerine `element-hq/element-android` yer almaktaydı. Rebase odaklı çalışan `kubernetes`, `cargo` ve `cockroach` depoları senkron birleştirme izi bırakmadığı için örnekleme alınmamıştır.

## Kapalı Formlu Model

- **Little Yasası:** $L = \lambda W$ (eşzamanlı açık PR sayısı = günlük birleşme hızı $\times$ ortalama PR ömrü)
- **Doğrusal Poisson modeli:** $P(\text{çatışma}) = 1 - e^{-\kappa L T}$
- **Üslü Poisson modeli:** $P(\text{çatışma}) = 1 - e^{-\kappa L^a T^b S^c}$ ($S$: değişen satır sayısı, $\kappa$: depoya özgü taban hız)
- **Değişiklik başarısızlık oranı:** $\text{CFR} = \text{başarısız sürüm sayısı} / \text{toplam sürüm sayısı}$

## İstatistiksel Analiz Akışı

1. **Ana model:** Depo için rastgele kesişimli lojistik regresyon; $\ln(1 + \text{dal\_omru})$, strateji ve kontrol değişkenleri.
2. **Parçalı regresyon:** 2. günde sabit kırılma; 1, 3 ve 5 gün ile duyarlılık kontrolü.
3. **Depo içi korelasyon:** Her depo için dal ömrü ile çatışma arasında Spearman korelasyonu.
4. **Genelleme (LOOCV):** Her turda bir depo dışarıda bırakılarak AUC ve Brier skoru hesabı.
5. **Duyarlılık (Tornado):** Kapalı formlu model girdilerinde $\pm\%25$ değişimin etkisi.
6. **Olgunluk eşik haritası:** Dal ömrü $\times$ eşzamanlı PR ve dal ömrü $\times$ PR boyutu düzlemlerinde %5, %10 ve %20 çatışma olasılığı bantları (2 gün çizgisi yalnızca referans).
7. **Ek analiz:** Çatışan dosya sayısı için negatif binom regresyon.

Tüm güven aralıkları %95 düzeyindedir; ikili strateji karşılaştırmaları Holm yöntemiyle düzeltilmiştir.

## Bilinen Sınırlılıklar

- Yerelde rebase ile çözülen çatışmalar git geçmişinde iz bırakmadığı için ölçülen çatışma oranları alt sınırdır.
- Dal ucu GitHub'dan silinmiş veya geçmişi yeniden yazılmış PR'lar ölçülemez (toplam 5 PR).
- `microsoft/vscode` deposunda ana dala PR'sız doğrudan commit'ler bulunabilir; bunlar örneklem dışındadır.
- Çatışma çözme süreci dal ömrünü uzatabileceğinden duyarlılık analizinde süre ilk senkron birleştirmeye kadar da ölçülmüştür.
- 11 depo, strateji düzeyinde görece küçük bir kümedir ve TBD benzeri üç depodan ikisi aynı kuruluşa aittir.
- CFR vekil bir ölçüdür; üretimdeki gerçek arızaları doğrudan yansıtmaz. `axom`, `bat` ve `sympy` üç yılda yalnızca 5–8 sürüm çıkardığından %0 değerleri tek başına yorumlanmamalıdır.
- Henüz sürüme girmemiş PR'ların teslim süresi sansürlüdür (`sympy` için 257 PR); medyanlar Kaplan-Meier yöntemiyle raporlanmıştır.

## Metodolojik Revizyon Günlüğü

| Konu | Yapılan Değişiklik | Gerekçe |
|---|---|---|
| Squash ve rebase PR'lar | `refs/pull/N/head` ile örnekleme dahil edildi | İki ebeveynli birleştirmeler bazı depolarda PR'ların küçük bir kısmını oluşturduğu için dışarıda bırakmak yanlılık yaratıyordu. |
| Senkron tanımı | Yalnızca ana dalı içeri alan birleştirmelerle daraltıldı | PR dalının kendi alt dallarını birleştirmesi ana dalla senkron sayılmaz. |
| Ana dal geçişi | `repos.csv` içine `eski_dal` sütunu eklendi | `Homebrew/brew` 24 Haziran 2025'te `master` dalından `main` dalına geçtiği için önceki 4.179 birleştirme eksik kalıyordu. |
| Depo değişimi | `element-android` yerine `Rocket.Chat` alındı | `element-android` için 248 PR ve 7 çatışma kaldığından oran güvenilir değildi; `element-x-android` ile aynı kuruluşa aitti. `element-android` ile duyarlılık analizi ayrıca raporlandı. |
| `.gitattributes` desteği | Birleştirme anındaki kurallar `--attr-source` ile okundu (Git $\ge$ 2.41) | `merge=union` kuralı uygulandığında `woocommerce-ios` %20,6'dan %12,5'e, `pocket-casts-ios` %18,3'ten %14,3'e indi. |
| CFR yama eşiği | En fazla 10 commit'lik sonraki sürüm hotfix sayıldı | Planlı haftalık yamaların etkisini sınırlamak için; 5 ve 20 commit ile duyarlılık kontrolü yapıldı. |
| Klon boyutu | Yeni klonlarda yalnızca ana dal ve etiketler indirildi | `Rocket.Chat` boyutu 2,26 GB yerine 894 MB'a düşürüldü. |
| Alternatif dal ömrü | Parçalı regresyon ilk senkrona kadar da çalıştırıldı | Çatışma çözme süresinin dal ömrüne karışıp karışmadığını test etmek için. |
| Permütasyon testi | Strateji farkı için tam permütasyon testi eklendi | 11 depoluk örneklemde olabilirlik oranı testinin iyimserliğini dengelemek için. |
| Sade LOOCV ve üslü model | Keşifsel olarak rapora eklendi | Ana modelin `vscode` genellemesinde sapması ve doğrusal Poisson biçiminin veriye uymaması üzerine eklendi; bildiride keşifsel olarak belirtildi. |
| H2, H3 ve eşik haritası | Desteklenmeyen hipotezler olduğu gibi raporlandı; sınırlar %5/%10/%20 olarak çizildi | 2 günlük sabit eşik veride desteklenmediği için olasılık tabanlı eşikler tercih edildi. |