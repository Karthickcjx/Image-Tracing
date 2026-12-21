"""Scale provenance shared by outline and part exports."""
from pathlib import Path
import math

NOTE = "UNSCALED - arbitrary units - do not manufacture"


def reference(points,length,note=""):
    separation = math.dist(*points)
    if not (math.isfinite(separation) and separation>=1 and 0<length<math.inf):
        raise ValueError("Choose distinct points and a positive known length.")
    return dict(method="Two points",points_px=[list(p) for p in points],length_mm=length,
                mm_per_px=length/separation,note=note,uncertainty_mm_per_px=None)


def crosscheck(source,points,length):
    check = reference(points,length)
    measured = math.dist(*points)*source["mm_per_px"]
    error = 100*(measured/length-1)
    check.update(measured_mm=measured,disagreement_pct=error,warning=abs(error)>.5+1e-10)
    return dict(source,crosscheck=check)


def describe(source):
    if not source or source["method"]=="Unscaled":
        return "Unscaled preview · uncertainty unknown · confirm scale before export"
    u = source.get("uncertainty_mm_per_px")
    info = "uncertainty unknown" if u is None else f"uncertainty ±{u:.6g} mm/px"
    text = f"{source['method']} · {source['mm_per_px']:.6g} mm/px · {info}"
    if "crosscheck" in source:
        c = source["crosscheck"]
        text += f" · second dimension {c['disagreement_pct']:+.3f}%"
        if c["warning"]:
            text += " · WARNING above 0.5%"
    return text


def authorize(path,source,pitch=None):
    path = Path(path)
    if source and source.get("method")=="Unscaled" and source.get("acknowledged") is True:
        if not path.stem.endswith("_UNSCALED"):
            path = path.with_name(path.stem+"_UNSCALED"+path.suffix)
        return path,dict(source,units="unitless",units_note=NOTE,mm_per_px=None)
    if not source or source.get("method") not in (
            "Two points","ChArUco","Four corners","Confirmed DPI","Synthetic"):
        raise ValueError("Scale required. Choose two points or explicitly acknowledge unscaled export.")
    value = source.get("mm_per_px")
    if value is None or not 0<value<math.inf or (pitch is not None and not math.isclose(value,pitch)):
        raise ValueError("Scale does not match the working geometry.")
    if source["method"]=="Confirmed DPI" and not math.isclose(source.get("dpi",0)*value,25.4):
        raise ValueError("Confirm the scanner DPI.")
    if source["method"]=="Four corners" and (len(source.get("points_px",[]))!=4 or
            not all(0<source.get(k,0)<math.inf for k in ("width_mm","height_mm"))):
        raise ValueError("Provide rectangle dimensions.")
    if source["method"]=="ChArUco" and not 0<=source.get("uncertainty_mm_per_px",-1)<math.inf:
        raise ValueError("Missing target verification.")
    if source["method"]=="Two points":
        if not math.isclose(value,reference(source.get("points_px",[[0,0],[0,0]]),
                                         source.get("length_mm",0))["mm_per_px"]):
            raise ValueError("Inconsistent dimension record.")
    return path,dict(source,units="mm",units_note=describe(source))


def mark_dxf(doc):
    from ezdxf.bbox import extents
    bounds = extents(doc.modelspace())
    size = max(.1,bounds.size.y*.04)
    doc.units = 0
    doc.header["$MEASUREMENT"] = 0
    doc.layers.add("SCALE_WARNING")
    obj = doc.modelspace().add_text(NOTE,height=size,dxfattribs={"layer":"SCALE_WARNING"})
    obj.set_placement((bounds.extmin.x,bounds.extmax.y+2*size))
    doc.appids.add("SCALE_NOTE")
    obj.set_xdata("SCALE_NOTE",[(1000,NOTE)])


def read_dxf(doc,unscaled):
    entities = list(doc.modelspace())
    if unscaled:
        label = entities.pop()
        if (doc.units!=0 or label.dxftype()!="TEXT" or label.dxf.text!=NOTE or
                label.get_xdata("SCALE_NOTE")[0].value!=NOTE):
            raise ValueError("Missing unscaled DXF warning.")
    elif doc.units!=4:
        raise ValueError("Export round-trip failed: DXF units.")
    return entities


def mark_rhino(doc):
    import rhino3dm as r
    b = doc.Objects.GetBoundingBox()
    size = max(.1,(b.Max.Y-b.Min.Y)*.04)
    doc.Settings.ModelUnitSystem = getattr(r.UnitSystem,"None")
    doc.Strings.SetString("Filigree.Scale",NOTE)
    plane = r.Plane(r.Point3d(b.Min.X,b.Max.Y+2*size,0),r.Vector3d(0,0,1))
    att = r.ObjectAttributes()
    att.LayerIndex = doc.Layers.AddLayer("SCALE_WARNING",(210,40,20,255))
    doc.Objects.AddText(NOTE,plane,size,"Arial",False,False,r.TextJustification.BottomLeft,att)


def read_rhino(doc,unscaled):
    import rhino3dm as r
    items = list(doc.Objects)
    if unscaled:
        label = items.pop().Geometry
        if (doc.Settings.ModelUnitSystem!=getattr(r.UnitSystem,"None") or
                doc.Strings.GetValue("Filigree.Scale")!=NOTE or getattr(label,"PlainText","")!=NOTE):
            raise ValueError("Missing unscaled Rhino warning.")
    elif doc.Settings.ModelUnitSystem!=r.UnitSystem.Millimeters:
        raise ValueError("Export round-trip failed: Rhino units.")
    return items


def mark_svg(root):
    root.set("data-units",NOTE)
    for k in ("height","width"):
        root.set(k,root.get(k).removesuffix("mm"))

