"""Fetch OFL-1.1 Noto CJK SC variable fonts from the official google/fonts repo,
verify SHA-256, and instantiate the static weights used by the poster/report renderers.
Fonts are not committed (size); this script is idempotent and run by scripts/init.sh."""
import hashlib, sys, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "backend" / "assets" / "fonts"
SRC = ROOT / "_src"
FILES = {
    "NotoSerifSC-VF.ttf": ("https://github.com/google/fonts/raw/main/ofl/notoserifsc/NotoSerifSC%5Bwght%5D.ttf",
                           "050080d9255a86808f2945bffac582b31ef32bc36411ce29563b4961670c66f9"),
    "NotoSansSC-VF.ttf": ("https://github.com/google/fonts/raw/main/ofl/notosanssc/NotoSansSC%5Bwght%5D.ttf",
                          "a3041811a78c361b1de50f953c805e0244951c21c5bd412f7232ef0d899af0da"),
    "OFL.txt": ("https://github.com/google/fonts/raw/main/ofl/notoserifsc/OFL.txt",
                "5e0da210fb04058a8c0087985d2d456b931c2579811a49655721d3cf0c36b6d6"),
}
INSTANCES = {  # output name -> (source, wght, family, style)
    "NotoSerifSC-Black.ttf": ("NotoSerifSC-VF.ttf", 900, "Noto Serif SC", "Black"),
    "NotoSerifSC-SemiBold.ttf": ("NotoSerifSC-VF.ttf", 600, "Noto Serif SC", "SemiBold"),
    "NotoSansSC-Regular.ttf": ("NotoSansSC-VF.ttf", 400, "Noto Sans SC", "Regular"),
    "NotoSansSC-Bold.ttf": ("NotoSansSC-VF.ttf", 700, "Noto Sans SC", "Bold"),
}


def postscript_name(family: str, style: str) -> str:
    return family.replace(" ", "") + "-" + style


def set_names(font, family: str, style: str) -> None:
    """Give every static instance its own family/full/PostScript name. Without this all
    weights keep the variable font's default-instance name (e.g. NotoSansSC-Thin) and PDF
    writers that key embedded fonts by name merge them, producing wrong glyph widths."""
    ps = postscript_name(family, style)
    ribbi = style in ("Regular", "Bold")
    values = {
        1: family if ribbi else f"{family} {style}",
        2: style if ribbi else "Regular",
        3: f"{ps};saig24-static",
        4: f"{family} {style}",
        6: ps,
        16: family,
        17: style,
    }
    name = font["name"]
    for nid in values:
        name.removeNames(nameID=nid)
    for nid, val in values.items():
        name.setName(val, nid, 3, 1, 0x409)
        name.setName(val, nid, 1, 0, 0)


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> int:
    SRC.mkdir(parents=True, exist_ok=True)
    for name, (url, digest) in FILES.items():
        p = SRC / name
        if not p.exists() or sha(p) != digest:
            print(f"download {name} <- {url}")
            urllib.request.urlretrieve(url, p)
        if sha(p) != digest:
            print(f"SHA-256 mismatch for {name}", file=sys.stderr)
            return 1
    from fontTools.ttLib import TTFont
    from fontTools.varLib import instancer
    for out, (src, w, family, style) in INSTANCES.items():
        target = ROOT / out
        if target.exists() and target.stat().st_size > 1_000_000:
            existing = TTFont(target, lazy=True)
            ok = existing["name"].getDebugName(6) == postscript_name(family, style) and existing["OS/2"].usWeightClass == w
            existing.close()
            if ok:
                continue
        print(f"instantiate {out} (wght={w}, {postscript_name(family, style)})")
        font = TTFont(SRC / src)
        static = instancer.instantiateVariableFont(font, {"wght": w}, updateFontNames=False)
        set_names(static, family, style)
        static["OS/2"].usWeightClass = w
        static.save(target)
    (ROOT / "OFL.txt").write_bytes((SRC / "OFL.txt").read_bytes())
    print("fonts ready:", ", ".join(sorted(INSTANCES)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
