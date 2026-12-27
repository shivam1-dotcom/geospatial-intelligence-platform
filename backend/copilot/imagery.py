"""Native cell totals and spectral comparisons, with reprojected layers for display only."""

from backend.copilot.base import PROJECT, Analysis, measure
from geomind.copilot.contracts import Bar, Chart, Decline, Layer, Result, Tool
from geomind.satellite.zonal import KM2, aggregate

SENTINEL = "https://earth-search.aws.element84.com/v1/collections/sentinel-2-c1-l2a"
REFERENCE = "https://planetarycomputer.microsoft.com/dataset/io-lulc-annual-v02"


def imagery(a: Analysis) -> Result:
    ctx = a.ctx
    meta = a.svc.atlas.meta
    release = a.svc.zonal
    support = release["meta"]
    ndvi = ctx.theme == "ndvi"
    selected = ctx.regional is False
    ids = set(a.ids)
    if not selected:
        a.scope = "Full Sentinel-2 study footprint · parts of NYC and New Jersey"
    elif not ctx.area.ids and not ctx.area.boroughs:
        a.scope = "Observed NYC taxi-zone portions within the scene"
        ids = {k for k in ids if a.svc.geo.index[k]["borough"] != "EWR"}
    rows = [r for r in release["rows"] if not selected or r["zone_id"] in ids]
    summary = aggregate(rows)
    key = "ndvi_cells" if ndvi else "common_cells"
    count = summary[key]
    if not count:
        raise Decline(
            "This selection has no comparable pixels across both years. Try a different area inside the published scene."
        )
    mapped = sum(row[key] > 0 for row in rows)
    a.period = "August 2018 and August 2023"
    area = "Sentinel-2 tile T18TWL · study crop"
    a.cite(support["attribution"][0], SENTINEL, a.period, area, meta["study"])
    if not ndvi:
        a.cite(
            support["attribution"][1],
            REFERENCE,
            "Annual labels, 2018 and 2023",
            area,
            meta["study"],
        )
    if selected:
        a.geography()
    a.cite(
        "GeoMind paired area release", PROJECT + "docs/IMAGERY.md", a.period, a.scope, support["id"]
    )
    a.audit(
        Tool.IMAGERY,
        {
            "zone_ids": sorted(ids) if selected else [],
            "regional": ctx.regional,
            "theme": ctx.theme,
            "release": support["id"],
            "grid": "EPSG:32618",
            "cell_metres": 20,
        },
        f"{count:,} matched cells",
    )
    limits = [
        "Aligned 20 m cells. Numbers come from the native UTM grid. Map layers are resampled for display.",
        "The two composites use August 16 and 24 in 2018 and August 20 and 23 in 2023. These two periods cannot establish a trend.",
    ]
    area_km2 = count * KM2
    if selected:
        limits.append(
            f"Matched cells cover {area_km2:,.4f} km² across {mapped} of {len(ids)} chosen zones. The complete selected polygons cover {summary['zone_km2']:,.4f} km². No extrapolation to missing areas."
        )
    if ndvi:
        before, after = summary["ndvi"]
        title = "Change in mean NDVI"
        message = f"Average NDVI moved from {before:.4f} to {after:.4f} ({after - before:+.4f}) across {area_km2:,.4f} km² of paired observations."
        metrics = [
            measure("2018", before, "NDVI", 4),
            measure("2023", after, "NDVI", 4),
            measure("Difference", after - before, "NDVI", 4),
        ]
        chart = Chart(
            title="Paired cell means",
            primary="Mean NDVI",
            unit="NDVI",
            bars=[
                Bar(label=str(year), value=v)
                for year, v in zip((2018, 2023), (before, after), strict=True)
            ],
        )
        limits.append(
            "NDVI uses valid red and near-infrared observations in both years, including water. Each cell has equal weight."
        )
        uncertainty = "A greenness index is sensitive to phenology, shadows, surface moisture and acquisition dates. It cannot establish a change in vegetation area."
        version = f"Sentinel-2 NDVI · {support['id']}"
        unit = "NDVI change"
    else:
        idx = 2 if ctx.theme == "built" else 1
        topic = summary["classes"][idx]
        model = summary["model"]
        reference = summary["reference"]
        before, after = model["before_km2"][idx], model["after_km2"][idx]
        net, alt = model["net_km2"][idx], reference["net_km2"][idx]
        title = "Paired land-cover change" if ctx.theme == "cover" else f"Estimated {topic} area"
        message = f"The model mapped {before:,.4f} km² of {topic} cover in 2018 and {after:,.4f} km² in 2023 ({net:+,.4f} km²). Annual reference maps give {alt:+,.4f} km² on the same {area_km2:,.4f} km²."
        if ctx.theme == "cover":
            message += f" The model's net built-area estimate is {model['net_km2'][2]:+,.4f} km². The reference gives {reference['net_km2'][2]:+,.4f} km²."
        if net * alt < 0 or (
            ctx.theme == "cover" and model["net_km2"][2] * reference["net_km2"][2] < 0
        ):
            message += " The products disagree on direction. Physical change remains unresolved."
        metrics = [
            measure("2018 · " + topic, before, "km²", 4),
            measure("2023 · " + topic, after, "km²", 4),
            measure("Model change", net, "km²", 4),
            measure("Reference change", alt, "km²", 4),
        ]
        chart = Chart(
            title="Net change by class",
            primary=meta["selected"].title(),
            secondary="Reference",
            unit="km²",
            bars=[
                Bar(
                    label=label.title(),
                    value=model["net_km2"][k],
                    secondary=reference["net_km2"][k],
                )
                for k, label in enumerate(summary["classes"])
            ],
        )
        limits.append(
            "Water, vegetation and built are broad classes. Keep a cell only if all four maps have a label. The annual reference is model-derived and also uses Sentinel imagery."
        )
        uncertainty = meta["disclaimer"]
        version = f"{meta['selected']} · {meta['study']}"
        unit = topic + " change · km²"
    marks = []
    if selected:
        for row in rows:
            if not row[key]:
                continue
            z = aggregate([row])
            value = z["ndvi"][1] - z["ndvi"][0] if ndvi else z["model"]["net_km2"][idx]
            marks.append(a.mark(row["zone_id"], value, f"{row[key]:,} matched cells"))
    layer = Layer(
        title=title,
        unit=unit,
        marks=marks,
        imagery=None if selected else ("delta.png" if ndvi else "classification-2018.png"),
        imagery_next="classification-2023.png" if not selected and not ndvi else None,
        bounds=None if selected else tuple(meta["bounds"]),
        credit=" · ".join(support["attribution"][: 1 if ndvi else 2]),
    )
    return a.answer(
        title,
        message,
        "analysis",
        uncertainty,
        assumptions=tuple(limits),
        metrics=metrics,
        chart=chart,
        layer=layer,
        model=version,
        detail={
            "summary": summary,
            "supported_zones": mapped if selected else None,
            "dates": {k: v["dates"] for k, v in meta["optical"].items()},
        },
    )
