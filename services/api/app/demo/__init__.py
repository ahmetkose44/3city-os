"""TEMSİLİ gösterim verisi, şehir başına bir modül.

Modüllerdeki sabitler (ekipler, olaylar, ihbar metinleri, bütçe...) Malatya'ya göre yazılmıştır. Başka bir şehir
app/demo/<demo_seed>.py dosyasında aynı adlı sabitleri verir: OVERRIDES = {"seed": {...}, "routers.mgmt": {...}}.
Her modül sabitlerinin ardından demo.apply("modül", globals()) çağırır; Malatya'da hiçbir şey değişmez.
"""
from importlib import import_module

from .. import city

_PACK = import_module(f"{__name__}.{city.DEMO}") if city.DEMO and city.DEMO != "malatya" else None


def apply(module: str, namespace: dict) -> None:
    values = _PACK.OVERRIDES.get(module, {}) if _PACK else {}
    unknown = set(values) - set(namespace)
    if unknown:
        raise RuntimeError(f"demo verisi {module} içinde olmayan sabitleri veriyor: {sorted(unknown)}")
    namespace.update(values)
