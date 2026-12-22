from app.media import nlp
from app.routers.complaints import CATEGORIES, METRO_UNITS


def test_match_tenants():
    kws, tenants = nlp.match("Battalgazi Belediyesi çarşıda çalışma başlattı")
    assert "battalgazi" in tenants
    _, tenants = nlp.match("MASKİ Yeşilyurt'ta şebekeyi yeniliyor")
    assert set(tenants) >= {"malatya-bb", "yesilyurt"}
    assert nlp.match("İstanbul'da trafik yoğun")[1] == []


def test_turkish_normalisation():
    assert nlp.norm("İÇME SUYU") == "içme suyu"
    assert nlp.topic("Mahallede İÇME SUYU kesintisi") == "su"


def test_sentiment_and_mayor():
    assert nlp.sentiment("Ekiplere teşekkürler, harika iş") > 0
    assert nlp.sentiment("Rezalet, iki gündür su kesintisi var") < 0
    assert nlp.sentiment("Toplantı yapıldı") == 0
    assert nlp.mentions_mayor("Büyükşehir Belediye Başkanı inceleme yaptı")


def test_complaint_categories_have_sla_and_unit():
    for code, (name, unit, sla_h) in CATEGORIES.items():
        assert name and unit and sla_h > 0
    assert "su" in METRO_UNITS  # su arızası 5216 gereği Büyükşehir'in


def test_mayor_names_map_to_tenants():
    kws, tenants = nlp.match("Prof. Dr. İlhan Geçit yeni parkı açtı")
    assert "yesilyurt" in tenants and nlp.mentions_mayor("Prof. Dr. İlhan Geçit yeni parkı açtı")
    assert "battalgazi" in nlp.match("Bayram Taşkın çarşıyı gezdi")[1]
    assert "malatya-bb" in nlp.match("Başkan Sami Er açıklama yaptı")[1]
    assert nlp.match("Kasım Erdem toplantıda")[1] == []  # "sami er" kelime sınırıyla eşlenir
