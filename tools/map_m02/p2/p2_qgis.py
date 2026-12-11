"""Generate a local QGIS workbench and independently reopen every referenced layer."""
import argparse
from pathlib import Path
import xml.etree.ElementTree as E

import pyogrio
import rasterio
from pyproj import CRS
from p2_raster import write

LAYERS={
 "dem_30m":"标准化高程 · EGM2008",
 "native_dsm":"原格网裁片 · EGM2008",
 "slope":"坡度（度）", "aspect":"坡向（度）", "relief":"990 m 局部起伏度（米）",
 "landforms":"地形候选（位掩码）", "hillshade":"阴影地形", "cost":"自然地形成本（无量纲）",
}
VECTORS={"rivers":"模型中心线","p1_water":"P1 水面","p1_nodes":"P1 节点",
         "review_locations":"异常复核点","test_polygons":"工程试验区域","study_boundary":"研究范围"}


def tag(parent,element,text=None,**attrs):
    child=E.SubElement(parent,element,attrs)
    if text is not None:
        child.text=str(text)
    return child


def srs(parent,code):
    q=CRS.from_epsg(code)
    item=tag(parent,"spatialrefsys",nativeFormat="Wkt")
    tag(item,"wkt",q.to_wkt())
    tag(item,"proj4","")
    tag(item,"srsid","0")
    tag(item,"srid",code)
    tag(item,"authid",f"EPSG:{code}")
    tag(item,"description",q.name)
    tag(item,"geographicflag","true" if q.is_geographic else "false")


def main(out):
    project=E.Element("qgis",{"version":"3.34.15","projectname":"M0.2-P2"})
    tag(project,"homePath",path="")
    tag(project,"title","荆楚—洞庭湖与汉中—秦岭")
    tag(project,"autotransaction",active="0")
    srs(tag(project,"projectCrs"),4326)
    tree=tag(project,"layer-tree-group",name="",checked="Qt::PartiallyChecked",expanded="1")
    canvas=tag(project,"mapcanvas",name="theMapCanvas")
    tag(canvas,"units","degrees")
    ext=tag(canvas,"extent")
    for key,v in zip(("xmin","ymin","xmax","ymax"),(106.4,28.3,113.9,34.4)):
        tag(ext,key,v)
    srs(tag(canvas,"destinationsrs"),4326)
    projectlayers=tag(project,"projectlayers")
    for zone,label in (("A","A区 · 荆楚—洞庭湖"),("B","B区 · 汉中—秦岭")):
        group=tag(tree,"layer-tree-group",name=label,checked="Qt::PartiallyChecked",expanded="1")
        gpkg=out/zone/"workbench.gpkg"
        vectors={n:gg for n,gg in pyogrio.list_layers(gpkg)}
        for key,name in VECTORS.items():
            if key not in vectors:
                continue
            path=f"./{zone}/workbench.gpkg|layername={key}"
            ident=f"{zone}_{key}"
            tag(group,"layer-tree-layer",id=ident,name=name,source=path,providerKey="ogr",
                checked="Qt::Checked" if key in ("rivers","review_locations") else "Qt::Unchecked",expanded="0")
            geom=vectors[key]
            typ="Point" if geom=="Point" else "Line" if "Line" in geom else "Polygon"
            v=tag(projectlayers,"maplayer",type="vector",geometry=typ)
            tag(v,"id",ident); tag(v,"datasource",path); tag(v,"layername",name); srs(tag(v,"srs"),4326)
            tag(v,"provider","ogr",encoding="UTF-8")
            rv=tag(v,"renderer-v2",type="singleSymbol",symbollevels="0",forceraster="0")
            sym=tag(tag(rv,"symbols"),"symbol",name="0",type={"Point":"marker","Line":"line","Polygon":"fill"}[typ],alpha="1")
            kind={"Point":"SimpleMarker","Line":"SimpleLine","Polygon":"SimpleFill"}[typ]
            props={"Point":{"color":"189,64,70,255","size":"2.2"},
                   "Line":{"line_color":"30,103,146,255","line_width":"0.25"},
                   "Polygon":{"color":"74,155,180,70","outline_color":"50,125,140,255"}}[typ]
            lay=tag(sym,"layer",**{"class":kind,"enabled":"1","pass":"0","locked":"0"})
            for k,value in props.items():
                tag(lay,"prop",k=k,v=value)
        for key,name in LAYERS.items():
            path=f"./{zone}/{key}.tif"
            ident=f"{zone}_{key}"
            tag(group,"layer-tree-layer",id=ident,name=name,source=path,providerKey="gdal",
                checked="Qt::Checked" if key=="dem_30m" else "Qt::Unchecked",expanded="0")
            v=tag(projectlayers,"maplayer",type="raster")
            tag(v,"id",ident); tag(v,"datasource",path); tag(v,"layername",name)
            with rasterio.open(out/zone/(key+".tif")) as ds:
                srs(tag(v,"srs"),ds.crs.to_epsg())
            tag(v,"provider","gdal")
            renderer=tag(tag(v,"pipe"),"rasterrenderer",type="singlebandgray",grayBand="1",opacity="1",alphaBand="-1",
                         gradient="BlackToWhite")
            low,high={"dem_30m":(0,740) if zone=="A" else (400,3800),
                      "native_dsm":(0,740) if zone=="A" else (400,3800),"slope":(0,45),
                      "aspect":(0,360),"relief":(0,500),"hillshade":(0,254),"cost":(1,7),"landforms":(0,15)}[key]
            contrast=tag(renderer,"contrastEnhancement")
            tag(contrast,"minValue",low); tag(contrast,"maxValue",high)
            tag(contrast,"algorithm","StretchToMinimumMaximum")
    tag(tree,"custom-order",enabled="0")
    path=out/"P2工作台.qgs"
    E.indent(project)
    path.write_text('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE qgis PUBLIC "http://mrcc.com/qgis.dtd" "SYSTEM">\n'
                    +E.tostring(project,encoding="unicode")+"\n",encoding="utf-8")
    reopened=[]
    for row in E.parse(path).findall("./projectlayers/maplayer"):
        text=row.findtext("datasource")
        location,sep,layer=text.partition("|layername=")
        candidate=(path.parent/location).resolve()
        if sep:
            i=pyogrio.read_info(candidate,layer=layer)
            reopened.append({"data":text,"features":i["features"],"crs":i["crs"]})
        else:
            with rasterio.open(candidate) as ds:
                ds.read(1,window=rasterio.windows.Window(0,0,1,1))
                reopened.append({"data":text,"shape":ds.shape,"crs":str(ds.crs)})
    write(out/"qgis-reopen.json",{"xml_and_gdal_reopen":True,"qgis_application_run":False,"layers":reopened})
    print("QGIS XML and local sources reopened:",len(reopened),flush=True)


if __name__=="__main__":
    import sys
    main(Path(sys.argv[1]))
