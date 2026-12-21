"""Advisory screening of a trace against the independently measured resolution floor."""
import math

from .trace import validate

# Reproduced by tools.resolution.derive() and checked against all four studies.
K = 1.8821480011896647


def assess(loops: list[dict], pitch: float, request: float, plane: dict | None,
           budget: dict | None = None, edited: bool = False,
           confidence_limit: float = .5, profiles: dict | None = None) -> dict:
    """Fail closed on absent calibration, unsafe geometry or unresolved feature evidence."""
    reasons = []
    source = max([pitch,*(plane["axis_pitch"] if plane else [])])
    floor = K*source
    dpi = math.ceil(25.4*K/request)
    if request<floor:
        reasons.append(f"Below estimated floor {floor:.5f} mm at {source:.6f} mm/px. "
                       f"For flatbed capture use at least {dpi} DPI.")
    if not (plane and plane.get("path")=="ChArUco" and plane.get("check_count",0)>=6
            and plane.get("check_rms_mm",math.inf)<=plane.get("limit_mm",0)
            and plane.get("grid_mm_per_px")==pitch):
        reasons.append("No independent fiducial verification.")
    try:
        validate(loops)
    except ValueError:
        reasons.append("Invalid topology.")
    if not loops or any(not s["metrics"]["passed"] for l in loops for s in l.get("segments",())):
        reasons.append("Missing geometry or failed fit.")
    if edited:
        reasons.append("Manual edits need review.")
    weak = sum(sum(float(x)<confidence_limit for x in l.get("strength",l["confidence"])) for l in loops)
    tips = sum(t["low_confidence"] for l in loops for t in l.get("tips",()))
    if weak or tips:
        reasons.append(f"Review {weak} weak samples and {tips} uncertain tips.")
    if profiles and profiles["unresolved"]:
        reasons.append("Unresolved glare or thin profiles.")
    if budget is None or not budget["allocated"]:
        reasons.append("No complete end-to-end allocation.")
    return dict(status="Verified" if not reasons else "Needs review",reasons=reasons,
                reference="Trace checks only. Physical error unavailable.",
                source_mm_per_px=source,grid_mm_per_px=pitch,k=K,floor_mm=floor,
                comparison_mm=request,comparison="end-to-end request" if budget else "fit setting only",
                recommended_scan_dpi=dpi,confidence_limit=confidence_limit,weak_samples=weak,
                unresolved_tips=tips,physical_error_mm=None)


def label(data: dict) -> str:
    """Present the exact evidence used to decide the review status."""
    details = " ".join(data["reasons"])
    return (f"{data['status']} · trace checks only. Physical error unknown.\n"
            f"Estimated floor {data['floor_mm']:.5f} mm at {data['source_mm_per_px']:.6f} mm/px. "
            +details)
