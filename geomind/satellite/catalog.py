"""Study definition with explicit source licenses, timestamps and native band contracts."""

from dataclasses import dataclass, replace
from urllib.parse import urlsplit

from geomind.ingestion.registry import Source

EPSG = 32618
SIDE = 30720
WEST = 571660
NORTH = 4528340
BBOX = (WEST, NORTH - SIDE, WEST + SIDE, NORTH)
OPTICAL = "sentinel-2-c1-l2a"
LABEL = "io-lulc-annual-v02"
THERMAL = "landsat-c2-l2"
EARTH = "https://earth-search.aws.element84.com/v1/"
PC = "https://planetarycomputer.microsoft.com/api/stac/v1/"
SAS = "https://planetarycomputer.microsoft.com/api/sas/v1/sign"
HOSTS = {
    OPTICAL: "e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com",
    LABEL: "ai4edataeuwest.blob.core.windows.net",
    THERMAL: "landsateuwest.blob.core.windows.net",
}
NOTICE = "Contains modified Copernicus Sentinel data 2018, 2023"
LANDSAT = "Landsat imagery courtesy of the U.S. Geological Survey"
IO = "Land cover from Impact Observatory, Microsoft and Esri, CC BY 4.0 (2018 and 2023)"
S2_TERMS = "Copernicus Sentinel legal notice https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice"
USGS_TERMS = "USGS public domain https://www.usgs.gov/faqs/are-there-any-restrictions-use-or-redistribution-landsat-data"
IO_TERMS = "Creative Commons Attribution 4.0 https://creativecommons.org/licenses/by/4.0/"
IO_CLASSES = {
    0: "No Data",
    1: "Water",
    2: "Trees",
    4: "Flooded vegetation",
    5: "Crops",
    7: "Built area",
    8: "Bare ground",
    9: "Snow/ice",
    10: "Clouds",
    11: "Rangeland",
}


@dataclass(frozen=True)
class Band:
    resolution: int
    dtype: str = "uint16"
    scale: float = 1.0
    offset: float = 0.0
    nodata: int | None = 0


BANDS = {
    OPTICAL: {
        "scl": Band(20, "uint8"),
        **{
            k: Band(10 if k not in ("swir16", "swir22") else 20, scale=1e-4, offset=-0.1)
            for k in ("blue", "green", "red", "nir", "swir16", "swir22")
        },
    },
    LABEL: {"data": Band(10, "uint8")},
    THERMAL: {
        "lwir11": Band(30, scale=0.00341802, offset=149),
        "qa_pixel": Band(30, nodata=1),
        "qa_radsat": Band(30, nodata=None),
        "qa": Band(30, "int16", 0.01, 0, -9999),
    },
}


@dataclass(frozen=True)
class Scene:
    group: str
    item: str
    date: str

    @property
    def bands(self) -> dict[str, Band]:
        return BANDS[self.group]

    def source(self) -> Source:
        catalog = EARTH if self.group == OPTICAL else PC
        if self.group == OPTICAL:
            fields = (
                "ESA / Copernicus via Element 84 Earth Search",
                S2_TERMS,
                NOTICE,
                "10 or 20 m",
                "overpass",
                "nominal five-day constellation revisit",
            )
        elif self.group == LABEL:
            fields = (
                "Impact Observatory via Microsoft Planetary Computer",
                IO_TERMS,
                IO,
                "10 m",
                "annual composite",
                "annual series",
            )
        else:
            fields = (
                "USGS via Microsoft Planetary Computer",
                USGS_TERMS,
                LANDSAT,
                "30 m grid, thermal acquired at 100 m",
                "overpass",
                "Landsat 8 16-day repeat",
            )
        provider, terms, credit, scale, temporal, refresh = fields
        return Source(
            self.item + ".json",
            catalog + "collections/" + self.group + "/items/" + self.item,
            provider,
            terms,
            credit,
            self.date,
            scale,
            temporal,
            refresh,
            self.group + "-stac-v1",
        )

    def asset(self, stac: dict, key: str) -> Source:
        return replace(
            self.source(),
            name=self.item + "_" + key + ".tif",
            url=public_url(stac, self, key),
            spatial_resolution=f"{self.bands[key].resolution} m grid",
            schema_version=self.group + "-utm18-window-v1",
        )


SCENES = (
    Scene(OPTICAL, "S2A_T18TWL_20180816T154006_L2A", "2018-08-16"),
    Scene(OPTICAL, "S2A_T18TWL_20230820T154817_L2A", "2023-08-20"),
    Scene(LABEL, "18T-2018", "2018"),
    Scene(LABEL, "18T-2023", "2023"),
    Scene(THERMAL, "LC08_L2SP_014032_20180903_02_T1", "2018-09-03"),
    Scene(THERMAL, "LC08_L2SP_014032_20230901_02_T1", "2023-09-01"),
    Scene(THERMAL, "LC08_L2SP_014032_20240903_02_T1", "2024-09-03"),
    Scene(OPTICAL, "S2B_T18TWL_20180824T155324_L2A", "2018-08-24"),
    Scene(OPTICAL, "S2A_T18TWL_20230823T155606_L2A", "2023-08-23"),
)


def public_url(data: dict, scene: Scene, key: str) -> str:
    href = data["assets"][key]["href"]
    url = urlsplit(href)
    if (
        url.scheme != "https"
        or url.netloc != HOSTS[scene.group]
        or url.query
        or url.fragment
        or not url.path.lower().endswith(".tif")
        or ".." in url.path.split("/")
    ):
        raise ValueError("Unexpected raster URL or temporary credentials in catalog")
    return href


def validate(data: dict, scene: Scene) -> dict:
    props = data["properties"]
    date = props.get("start_datetime") or props.get("datetime")
    if (
        data["id"] != scene.item
        or data["collection"] != scene.group
        or props["proj:epsg"] != EPSG
        or not date.startswith(scene.date)
    ):
        raise ValueError("Unexpected scene, date or CRS")
    for key, band in scene.bands.items():
        public_url(data, scene, key)
        node = data["assets"][key]
        (spec,) = node["raster:bands"]
        if (
            spec.get("data_type", band.dtype) != band.dtype
            or spec.get("nodata") != band.nodata
            or spec["spatial_resolution"] != band.resolution
            or spec.get("scale", 1) != band.scale
            or spec.get("offset", 0) != band.offset
        ):
            raise ValueError("Changed band metadata for " + scene.item + " " + key)
        if (
            scene.group == LABEL
            and {v["values"][0]: v["summary"] for v in node["file:values"]} != IO_CLASSES
        ):
            raise ValueError("Changed land-cover label dictionary")
    return {
        "item": scene.item,
        "collection": scene.group,
        "when": date,
        "bbox": data["bbox"],
        "epsg": EPSG,
        "tile_cloud_pct": props.get("eo:cloud_cover"),
        "bands": list(scene.bands),
    }
