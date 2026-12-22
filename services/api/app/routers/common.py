import json

from fastapi import Depends

from ..auth import Identity, identity
from ..db import tenant_tx

Ident = Depends(identity)


def feature_collection(rows, geom_key="geom", id_key="id"):
    feats = []
    for r in rows:
        r = dict(r)
        g = r.pop(geom_key)
        feats.append({"type": "Feature", "id": r.get(id_key), "geometry": json.loads(g) if isinstance(g, str) else g,
                      "properties": r})
    return {"type": "FeatureCollection", "features": feats}


__all__ = ["Identity", "Ident", "tenant_tx", "feature_collection"]
