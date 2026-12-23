# AIE 501 — Dallanma Stratejileri ve Entegrasyon Riski

Bu depo, Ankara Bilim Üniversitesi **AIE 501 Yazılım Proje Yönetimi** dersi kapsamında hazırlanan IEEE bildirisine ait veri toplama, ölçüm, istatistiksel analiz ve görselleştirme betiklerini içerir.

Çalışmada GitFlow, GitHub Flow ve gövde tabanlı geliştirme (TBD) benzeri iş akışlarını kullanan **11 açık kaynak GitHub deposunda** (2023–2025) birleştirilen **19.382 çekme isteği (PR)** ve **962 kararlı sürüm** incelenmiştir.

## Temel Bulgular

- **H1 (Dal ömrü ve çatışma):** Dal ömrü uzadıkça çatışma olasılığı artmaktadır (odds oranı 1,98; %95 GA 1,89–2,07). İlişkinin yönü 11 deponun tamamında aynıdır.
- **H2 (2 günlük eşik):** Desteklenmemiştir. Dal ömrü ilk senkron birleştirmeye kadar ölçüldüğünde 2. günde eğim kırılması kaybolmaktadır ($p = 0{,}91$).
- **H3 (Strateji farkı):** Desteklenmemiştir. Kontrol değişkenleri eklendiğinde strateji farkı küçülmemiş, 11 depoluk örneklemde permütasyon testiyle rastlantıdan ayrılamamıştır ($p = 0{,}14$).
- **Kapalı formlu model:** Doğrusal Poisson biçimi veriye uymamış; çatışma yoğunluğunun dal ömrünün yaklaşık $0{,}42$ üssüyle arttığı biçim gözlenen oranları yakından izlemiştir.

## Kurulum ve Çalıştırma

Gereksinimler: **Python 3.10+**, **Git 2.41+** (`merge-tree --write-tree` ve `--attr-source` desteği için) ve LaTeX (`latexmk`) derleyicisi.

```bash
# Sanal ortam oluşturma ve bağımlılıkları yükleme
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 1. Veri toplama ve ölçüm
.venv/bin/python src/collect_prs.py
.venv/bin/python src/measure_conflicts.py
.venv/bin/python src/measure_releases.py

# 2. İstatistiksel modeller ve kapalı formlu model
.venv/bin/python analysis/run_models.py
.venv/bin/python sim/closed_form.py

# 3. Şekiller ve LaTeX tabloları
.venv/bin/python figures/make_figures.py
.venv/bin/python paper/build_tables.py

# 4. Bildiriyi derleme
cd paper && latexmk -pdf main.tex
```

## Dizin Yapısı

```text
├── src/                # GitHub PR toplama, çatışma (merge-tree) ve sürüm/CFR ölçüm betikleri
├── analysis/           # Karma etkili regresyon, parçalı regresyon, LOOCV ve duyarlılık analizleri
├── sim/                # Little Yasası ve Poisson tabanlı kapalı formlu model
├── figures/            # Türkçe PDF grafik üretim betikleri
├── paper/              # IEEE formatında 6 sayfalık bildiri (main.tex, refs.bib, tablolar ve PDF)
├── data/               # İşlenmiş ölçüm ve model çıktıları (ham veriler .gitignore kapsamındadır)
├── analysis_plan.md    # Örneklem ölçütleri, değişken tanımları ve metodolojik revizyon notları
├── repos.csv           # İncelenen 11 deponun strateji ve dal bilgileri
├── Makefile            # Otomasyon hedefleri
└── requirements.txt    # Python paket bağımlılıkları
```

## Bildiri ve Yeniden Üretilebilirlik Notları

- Derlenmiş bildiri dosyası `paper/AIE501_DönemBildirisi_265013007_MetinYurduseven.pdf` konumundadır.
- Büyük boyutlu yerel git klonları (`repos/`), ham API çıktıları (`data/raw/`) ve geçici derleme/çıktı klasörleri `.gitignore` ile depo dışında tutulmaktadır.
- Pilot çalışmadan sonraki metodolojik değişiklikler ve bilinen sınırlılıklar için `analysis_plan.md` dosyasına bakabilirsiniz.

## Yazar

- **Metin Yurduseven** — Bilgisayar Mühendisliği Bölümü, Ankara Bilim Üniversitesi  
- Öğrenci No: `265013007` · `metin.yurduseven@ankarabilim.edu.tr`